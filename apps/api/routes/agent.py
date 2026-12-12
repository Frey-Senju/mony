"""Agent API (Fase 1) — propose-only finance access for an external agent (Frey).

Design, mirroring the Licitações Intel agent API:
- Granular scopes on Personal API Keys: ``finance:read``, ``digest:read``,
  ``transactions:propose``, ``imports:propose``. Legacy scopes keep working:
  ``read`` implies the two read scopes, ``write`` implies the two propose
  scopes (never a direct write). There is deliberately NO scope for paying,
  transferring, or bulk-deleting; those routes stay JWT-only.
- Writes are propose-only: ``POST /agent/v1/transactions/propose`` stores an
  ``agent_proposals`` row awaiting explicit user approval. It never creates
  a Transaction and never moves money.
- Idempotency: writes require an ``Idempotency-Key`` header. A replay with
  the same payload returns the stored result; the same key with a different
  payload is a 409.
- Every agent write is recorded in ``audit_log`` with ``actor_type='agent'``,
  the API key id and the idempotency key.
- The spreadsheet ("Economias & Organizações") remains the source of truth
  for now; Mony is the mirror/diff surface exposed here.

Schema note: production (Vercel serverless) has no automatic Alembic step,
so the first authenticated agent request idempotently ensures the agent
tables/columns exist (``CREATE TABLE IF NOT EXISTS`` semantics). The Alembic
migration ``20261212_0013`` is the canonical path and is a no-op afterwards.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import logging
import re
import time
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, inspect as sa_inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.base import get_db
from database.models import (
    Account,
    AgentOperation,
    AgentProposal,
    AISuggestion,
    ApiKey,
    AuditLog,
    Budget,
    Category,
    CreditCard,
    Debt,
    Goal,
    OFPendingTransaction,
    RecurringRule,
    SpendingLimit,
    Transaction,
    TransactionCategory,
    TransactionType,
)
from utils.auth import verify_token
from utils.uuid_utils import parse_uuid

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent/v1", tags=["agent"])

AGENT_SCOPES = {"finance:read", "digest:read", "transactions:propose", "imports:propose"}
LEGACY_SCOPE_EXPANSION = {
    "read": {"finance:read", "digest:read"},
    "write": {"transactions:propose", "imports:propose"},
}
# Scopes that must never exist for an agent key; rejected at key creation.
FORBIDDEN_SCOPES = {"pay", "payments:write", "transfer", "transfers:write", "delete", "bulk_delete"}
KNOWN_SCOPES = AGENT_SCOPES | {"read", "write", "mcp", "calendar_ics"}


def expand_scopes(scopes: list[str] | None) -> set[str]:
    expanded: set[str] = set()
    for scope in scopes or []:
        expanded.add(scope)
        expanded |= LEGACY_SCOPE_EXPANSION.get(scope, set())
    return expanded


@dataclass
class AgentActor:
    user_id: UUID
    scopes: set[str]
    api_key_id: Optional[UUID]
    actor_type: str  # "agent" (API key) | "user" (JWT owner)


# Per-key rate limit (in-process sliding window; serverless instances each
# enforce it, on top of the global slowapi IP limit in main.py).
_RATE_LIMIT_PER_MINUTE = 120
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


def _check_rate_limit(bucket_key: str) -> None:
    now = time.monotonic()
    bucket = _rate_buckets[bucket_key]
    while bucket and bucket[0] <= now - 60:
        bucket.popleft()
    if len(bucket) >= _RATE_LIMIT_PER_MINUTE:
        raise HTTPException(status_code=429, detail="Rate limit da chave do agente excedido.")
    bucket.append(now)


def _hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def get_agent_actor(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
) -> AgentActor:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Token ou API Key ausente.")
    candidate = authorization[7:].strip()
    if candidate.startswith("mony_live_"):
        key_row = (
            db.query(ApiKey)
            .filter(ApiKey.key_hash == _hash_key(candidate), ApiKey.is_active.is_(True))
            .first()
        )
        if not key_row:
            raise HTTPException(status_code=401, detail="API Key inválida ou revogada.")
        _check_rate_limit(f"key:{key_row.id}")
        key_row.last_used_at = datetime.utcnow()
        db.commit()
        return AgentActor(
            user_id=key_row.user_id,
            scopes=expand_scopes(list(key_row.scopes or [])),
            api_key_id=key_row.id,
            actor_type="agent",
        )
    # Owner JWT: full agent scopes (the user approving/reading their own queue).
    uid_str = verify_token(candidate, token_type="access")
    uid = parse_uuid(uid_str, "user_id")
    _check_rate_limit(f"user:{uid}")
    return AgentActor(user_id=uid, scopes=set(AGENT_SCOPES), api_key_id=None, actor_type="user")


def require_scope(actor: AgentActor, scope: str) -> None:
    if scope not in actor.scopes:
        raise HTTPException(status_code=403, detail=f"Escopo insuficiente: requer '{scope}'.")


# ---------------------------------------------------------------------------
# Idempotent schema ensure (no automatic Alembic step on Vercel serverless)
# ---------------------------------------------------------------------------

_schema_ensured_for: set[int] = set()


def ensure_agent_schema(db: Session) -> None:
    bind = db.get_bind()
    marker = id(bind)
    if marker in _schema_ensured_for:
        return
    inspector = sa_inspect(bind)
    tables = set(inspector.get_table_names())
    for model in (AgentOperation, AgentProposal):
        if model.__tablename__ not in tables:
            model.__table__.create(bind=bind, checkfirst=True)
    if "audit_log" in tables:
        columns = {c["name"] for c in inspector.get_columns("audit_log")}
        additions = {
            "actor_type": "VARCHAR(16) NOT NULL DEFAULT 'user'",
            "api_key_id": "UUID",
            "idempotency_key": "VARCHAR(200)",
        }
        for name, ddl in additions.items():
            if name not in columns:
                db.execute(text(f"ALTER TABLE audit_log ADD COLUMN {name} {ddl}"))
        db.commit()
    _schema_ensured_for.add(marker)


def _audit(
    db: Session,
    actor: AgentActor,
    *,
    entity_type: str,
    entity_id: Optional[UUID],
    action: str,
    new_values: Optional[dict[str, Any]] = None,
    idempotency_key: Optional[str] = None,
) -> None:
    db.add(
        AuditLog(
            id=uuid4(),
            user_id=actor.user_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor_type=actor.actor_type,
            api_key_id=actor.api_key_id,
            idempotency_key=idempotency_key,
            new_values=new_values,
        )
    )


def _payload_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _idempotent_replay(
    db: Session, actor: AgentActor, key: str, payload_hash: str
) -> Optional[dict[str, Any]]:
    existing = (
        db.query(AgentOperation)
        .filter(AgentOperation.user_id == actor.user_id, AgentOperation.idempotency_key == key)
        .first()
    )
    if existing is None:
        return None
    if existing.payload_hash != payload_hash:
        raise HTTPException(
            status_code=409,
            detail="Idempotency-Key já usada com um payload diferente.",
        )
    result = dict(existing.result or {})
    result["idempotent_replay"] = True
    return result


def _record_operation(
    db: Session,
    actor: AgentActor,
    *,
    key: str,
    operation: str,
    payload_hash: str,
    result: dict[str, Any],
) -> None:
    db.add(
        AgentOperation(
            id=uuid4(),
            user_id=actor.user_id,
            api_key_id=actor.api_key_id,
            idempotency_key=key,
            operation=operation,
            payload_hash=payload_hash,
            status="completed",
            result=result,
        )
    )


def _normalize_text(value: str) -> str:
    lowered = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", lowered.lower()).strip()


def _dedup_hash(user_id: UUID, tx_date: date, amount: Decimal, description: str) -> str:
    raw = f"{user_id}|{tx_date.isoformat()}|{amount:.2f}|{_normalize_text(description)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _money(value: Any) -> float:
    return round(float(value or 0), 2)


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------


def _serialize_of_pending(p: OFPendingTransaction, acct_map: dict[UUID, str]) -> dict[str, Any]:
    meta = p.origin_metadata or {}
    return {
        "kind": "open_finance_pending",
        "id": str(p.id),
        "description": p.description,
        "merchant_name": p.merchant_name,
        "amount": _money(p.amount),
        "currency": p.currency or "BRL",
        "type": p.type.value if hasattr(p.type, "value") else str(p.type),
        "transaction_date": p.transaction_date.isoformat() if p.transaction_date else None,
        "statement_month": p.statement_month,
        "payment_method": p.payment_method,
        "installment_number": p.installment_number,
        "installment_total": p.installment_total,
        "suggested_account_id": str(p.mony_account_id),
        "suggested_account_name": acct_map.get(p.mony_account_id),
        "suggested_category_name": p.suggested_category_name or "Outros",
        # Heuristic confidence recorded at sync time; null for legacy rows.
        "category_confidence": meta.get("category_confidence"),
        "category_source": meta.get("category_source"),
        "status": p.status,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "approval": "approve_or_reject_in_app",
    }


def _serialize_proposal(p: AgentProposal) -> dict[str, Any]:
    return {
        "kind": "agent_proposal",
        "id": str(p.id),
        "status": p.status,
        "source": p.source,
        "confidence": float(p.confidence) if p.confidence is not None else None,
        "payload": p.payload,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "approval": "approve_or_reject_in_app",
    }


def _pending_items(
    db: Session, uid: UUID, since: Optional[datetime] = None, limit: int = 100
) -> dict[str, Any]:
    accts = db.query(Account).filter(Account.user_id == uid, Account.deleted_at.is_(None)).all()
    acct_map = {a.id: a.name for a in accts}

    of_q = db.query(OFPendingTransaction).filter(
        OFPendingTransaction.user_id == uid, OFPendingTransaction.status == "pending"
    )
    if since is not None:
        of_q = of_q.filter(OFPendingTransaction.created_at >= since)
    of_rows = of_q.order_by(OFPendingTransaction.created_at.desc()).limit(limit).all()

    prop_q = db.query(AgentProposal).filter(
        AgentProposal.user_id == uid, AgentProposal.status == "pending"
    )
    if since is not None:
        prop_q = prop_q.filter(AgentProposal.created_at >= since)
    prop_rows = prop_q.order_by(AgentProposal.created_at.desc()).limit(limit).all()

    ai_rows = (
        db.query(AISuggestion)
        .filter(AISuggestion.user_id == uid, AISuggestion.status == "pending")
        .order_by(AISuggestion.created_at.desc())
        .limit(limit)
        .all()
    )

    return {
        "open_finance_pending": [_serialize_of_pending(p, acct_map) for p in of_rows],
        "agent_proposals": [_serialize_proposal(p) for p in prop_rows],
        "ai_suggestions": [
            {
                "kind": "ai_suggestion",
                "id": str(s.id),
                "suggestion_type": s.suggestion_type,
                "module": s.module,
                "title": s.title,
                "reason": s.reason,
                "confidence": float(s.confidence) if s.confidence is not None else None,
                "proposed_patch": s.proposed_patch,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in ai_rows
        ],
        "counts": {
            "open_finance_pending": len(of_rows),
            "agent_proposals": len(prop_rows),
            "ai_suggestions": len(ai_rows),
        },
    }


# ---------------------------------------------------------------------------
# GET /agent/v1/pending — unified approval queue
# ---------------------------------------------------------------------------


@router.get("/pending")
async def agent_pending(
    since: Optional[datetime] = Query(default=None),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    require_scope(actor, "finance:read")
    ensure_agent_schema(db)
    return {"generated_at": datetime.utcnow().isoformat() + "Z", **_pending_items(db, actor.user_id, since)}


# ---------------------------------------------------------------------------
# GET /agent/v1/digest
# ---------------------------------------------------------------------------


def _next_due_date(day_of_month: int, today: date) -> date:
    def clamp(year: int, month: int) -> date:
        return date(year, month, min(day_of_month, calendar.monthrange(year, month)[1]))

    candidate = clamp(today.year, today.month)
    if candidate < today:
        year, month = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
        candidate = clamp(year, month)
    return candidate


@router.get("/digest")
async def agent_digest(
    since: Optional[datetime] = Query(default=None),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    require_scope(actor, "digest:read")
    ensure_agent_schema(db)
    uid = actor.user_id
    today = date.today()
    horizon = today + timedelta(days=7)
    month_start = date(today.year, today.month, 1)

    # --- Due in the next 7 days: recurring rules, debts, card due days ---
    due: list[dict[str, Any]] = []
    rules = (
        db.query(RecurringRule)
        .filter(
            RecurringRule.user_id == uid,
            RecurringRule.is_active.is_(True),
            RecurringRule.deleted_at.is_(None),
        )
        .all()
    )
    for rule in rules:
        nxt = _next_due_date(rule.day_of_month or 1, today)
        if nxt <= horizon:
            due.append(
                {
                    "kind": "recurring",
                    "description": rule.description,
                    "amount": _money(rule.amount),
                    "type": rule.type.value if hasattr(rule.type, "value") else str(rule.type),
                    "due_date": nxt.isoformat(),
                    "category_name": rule.category_name,
                    "auto_create": bool(rule.auto_create),
                }
            )
    for debt in (
        db.query(Debt)
        .filter(Debt.user_id == uid, Debt.is_active.is_(True), Debt.deleted_at.is_(None))
        .all()
    ):
        nxt = _next_due_date(debt.due_day or 1, today)
        if nxt <= horizon and float(debt.monthly_payment or 0) > 0:
            due.append(
                {
                    "kind": "debt",
                    "description": debt.name,
                    "amount": _money(debt.monthly_payment),
                    "due_date": nxt.isoformat(),
                }
            )
    for card in (
        db.query(CreditCard)
        .filter(
            CreditCard.user_id == uid,
            CreditCard.is_active.is_(True),
            CreditCard.deleted_at.is_(None),
        )
        .all()
    ):
        nxt = _next_due_date(card.due_day or 1, today)
        if nxt <= horizon:
            due.append(
                {
                    "kind": "credit_card_due",
                    "description": card.name,
                    "amount": _money(card.pluggy_balance) if card.pluggy_balance else None,
                    "due_date": nxt.isoformat(),
                }
            )
    due.sort(key=lambda item: item["due_date"])

    # --- Budgets/limits: current-month spent per category vs limit ---
    spent_rows = (
        db.query(Category.name, func.coalesce(func.sum(Transaction.amount), 0))
        .join(TransactionCategory, TransactionCategory.category_id == Category.id)
        .join(Transaction, Transaction.id == TransactionCategory.transaction_id)
        .filter(
            Transaction.user_id == uid,
            Transaction.type == TransactionType.EXPENSE,
            Transaction.transaction_date >= month_start,
            Transaction.deleted_at.is_(None),
        )
        .group_by(Category.name)
        .all()
    )
    spent_by_category = {str(name).lower(): Decimal(str(total or 0)) for name, total in spent_rows}
    budgets: list[dict[str, Any]] = []
    for budget in (
        db.query(Budget).filter(Budget.user_id == uid, Budget.is_active.is_(True)).all()
    ):
        spent = spent_by_category.get(budget.category.lower(), Decimal("0"))
        limit_amount = Decimal(str(budget.limit_amount or 0))
        budgets.append(
            {
                "category": budget.category,
                "limit_amount": _money(limit_amount),
                "spent_current_month": _money(spent),
                "percentage_used": round(float(spent / limit_amount * 100), 1) if limit_amount else None,
            }
        )
    for limit in (
        db.query(SpendingLimit)
        .filter(SpendingLimit.user_id == uid, SpendingLimit.is_active.is_(True))
        .all()
    ):
        budgets.append(
            {
                "category": limit.category.name if limit.category else str(limit.limit_type),
                "limit_amount": _money(limit.limit_amount),
                "spent_current_month": _money(limit.current_spent),
                "percentage_used": round(float(limit.percentage_used), 1),
                "period": limit.period.value if hasattr(limit.period, "value") else str(limit.period),
            }
        )

    # --- Goals / emergency reserve pace ---
    goals = []
    for goal in db.query(Goal).filter(Goal.user_id == uid, Goal.is_active.is_(True)).all():
        remaining = Decimal(str(goal.target_amount or 0)) - Decimal(str(goal.current_amount or 0))
        monthly_needed = None
        if goal.target_date and goal.target_date > today and remaining > 0:
            months = max(1, (goal.target_date - today).days / 30.44)
            monthly_needed = _money(remaining / Decimal(str(months)))
        goals.append(
            {
                "name": goal.name,
                "target_amount": _money(goal.target_amount),
                "current_amount": _money(goal.current_amount),
                "percentage_achieved": round(float(goal.percentage_achieved), 1),
                "target_date": goal.target_date.isoformat() if goal.target_date else None,
                "monthly_needed_to_hit_target": monthly_needed,
            }
        )

    # --- Recurring rules whose latest actual transaction diverged ---
    divergences = []
    for rule in rules:
        latest = (
            db.query(Transaction)
            .filter(
                Transaction.user_id == uid,
                Transaction.deleted_at.is_(None),
                func.lower(Transaction.description).contains(_normalize_text(rule.description)[:40]),
            )
            .order_by(Transaction.transaction_date.desc())
            .first()
        )
        if latest is not None and abs(Decimal(str(latest.amount)) - Decimal(str(rule.amount))) > Decimal("0.01"):
            divergences.append(
                {
                    "description": rule.description,
                    "expected_amount": _money(rule.amount),
                    "latest_amount": _money(latest.amount),
                    "latest_date": latest.transaction_date.isoformat(),
                }
            )

    # --- Uncategorized + duplicate candidates (last 60 days) ---
    recent = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == uid,
            Transaction.deleted_at.is_(None),
            Transaction.transaction_date >= today - timedelta(days=60),
        )
        .order_by(Transaction.transaction_date.desc())
        .limit(500)
        .all()
    )
    categorized_ids = {
        row[0]
        for row in db.query(TransactionCategory.transaction_id)
        .join(Transaction, Transaction.id == TransactionCategory.transaction_id)
        .filter(Transaction.user_id == uid)
        .all()
    }
    uncategorized = [
        {
            "id": str(tx.id),
            "description": tx.description,
            "amount": _money(tx.amount),
            "transaction_date": tx.transaction_date.isoformat(),
        }
        for tx in recent
        if tx.id not in categorized_ids
    ][:50]

    seen: dict[str, Transaction] = {}
    duplicate_candidates = []
    for tx in recent:
        key = _dedup_hash(uid, tx.transaction_date, Decimal(str(tx.amount)), tx.description)
        if key in seen:
            duplicate_candidates.append(
                {
                    "description": tx.description,
                    "amount": _money(tx.amount),
                    "transaction_date": tx.transaction_date.isoformat(),
                    "transaction_ids": [str(seen[key].id), str(tx.id)],
                }
            )
        else:
            seen[key] = tx

    pending = _pending_items(db, uid, since)
    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "source_of_truth_note": (
            "Planilha 'Economias & Organizações' continua a fonte oficial; "
            "Mony é espelho/diff nesta fase."
        ),
        "due_next_7_days": due,
        "budgets": budgets,
        "goals": goals,
        "recurring_divergences": divergences,
        "uncategorized_transactions": uncategorized,
        "duplicate_candidates": duplicate_candidates[:50],
        "pending_counts": pending["counts"],
        "open_finance_pending_new": pending["open_finance_pending"],
    }


# ---------------------------------------------------------------------------
# POST /agent/v1/transactions/propose — propose-only write
# ---------------------------------------------------------------------------


class TransactionProposalRequest(BaseModel):
    description: str = Field(min_length=1, max_length=255)
    amount: Decimal = Field(gt=0)
    type: str = Field(default="expense", pattern=r"^(expense|income|transfer)$")
    transaction_date: date
    account_id: Optional[str] = None
    account_name: Optional[str] = Field(default=None, max_length=100)
    category_name: Optional[str] = Field(default=None, max_length=100)
    merchant_name: Optional[str] = Field(default=None, max_length=255)
    payment_method: Optional[str] = Field(default=None, max_length=30)
    statement_month: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    installment_number: Optional[int] = Field(default=None, ge=1)
    installment_total: Optional[int] = Field(default=None, ge=1)
    notes: Optional[str] = Field(default=None, max_length=2000)
    source: Optional[str] = Field(default=None, max_length=60)
    confidence: Optional[Decimal] = Field(default=None, ge=0, le=1)


@router.post("/transactions/propose", status_code=status.HTTP_201_CREATED)
async def propose_transaction(
    payload: TransactionProposalRequest,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    require_scope(actor, "transactions:propose")
    if not idempotency_key or len(idempotency_key) > 200:
        raise HTTPException(status_code=400, detail="Header Idempotency-Key é obrigatório.")
    ensure_agent_schema(db)
    uid = actor.user_id
    payload_dict = payload.model_dump(mode="json")
    payload_hash = _payload_hash({"operation": "transactions.propose", "payload": payload_dict})
    replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
    if replay is not None:
        return replay

    if payload.account_id:
        account = (
            db.query(Account)
            .filter(
                Account.id == parse_uuid(payload.account_id, "account_id"),
                Account.user_id == uid,
                Account.deleted_at.is_(None),
            )
            .first()
        )
        if account is None:
            raise HTTPException(status_code=404, detail="Conta não encontrada para este usuário.")
        payload_dict["account_name"] = payload_dict.get("account_name") or account.name

    dedup = _dedup_hash(uid, payload.transaction_date, payload.amount, payload.description)
    duplicate_candidates = []
    existing_tx = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == uid,
            Transaction.deleted_at.is_(None),
            Transaction.transaction_date == payload.transaction_date,
        )
        .all()
    )
    for tx in existing_tx:
        if _dedup_hash(uid, tx.transaction_date, Decimal(str(tx.amount)), tx.description) == dedup:
            duplicate_candidates.append({"kind": "transaction", "id": str(tx.id)})
    for pending in (
        db.query(OFPendingTransaction)
        .filter(
            OFPendingTransaction.user_id == uid,
            OFPendingTransaction.status == "pending",
            OFPendingTransaction.transaction_date == payload.transaction_date,
        )
        .all()
    ):
        if _dedup_hash(uid, pending.transaction_date, Decimal(str(pending.amount)), pending.description) == dedup:
            duplicate_candidates.append({"kind": "open_finance_pending", "id": str(pending.id)})
    for proposal in (
        db.query(AgentProposal)
        .filter(AgentProposal.user_id == uid, AgentProposal.status == "pending", AgentProposal.dedup_hash == dedup)
        .all()
    ):
        duplicate_candidates.append({"kind": "agent_proposal", "id": str(proposal.id)})

    proposal = AgentProposal(
        id=uuid4(),
        user_id=uid,
        api_key_id=actor.api_key_id,
        kind="transaction",
        status="pending",
        payload=payload_dict,
        source=payload.source,
        confidence=payload.confidence,
        dedup_hash=dedup,
    )
    db.add(proposal)
    result = {
        "proposal_id": str(proposal.id),
        "status": "pending",
        "created_transaction": False,
        "possible_duplicate": bool(duplicate_candidates),
        "duplicate_candidates": duplicate_candidates,
        "message": "Proposta registrada; nenhum lançamento foi criado. Aguarda aprovação do usuário.",
    }
    _record_operation(
        db, actor, key=idempotency_key, operation="transactions.propose",
        payload_hash=payload_hash, result=result,
    )
    _audit(
        db, actor, entity_type="agent_proposal", entity_id=proposal.id,
        action="propose_transaction",
        new_values={"description": payload.description, "amount": str(payload.amount),
                    "possible_duplicate": bool(duplicate_candidates)},
        idempotency_key=idempotency_key,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
        if replay is not None:
            return replay
        raise
    return result


# ---------------------------------------------------------------------------
# POST /agent/v1/imports/preview — dedup preview, writes nothing
# ---------------------------------------------------------------------------


class ImportPreviewItem(BaseModel):
    description: str = Field(min_length=1, max_length=255)
    amount: Decimal = Field(gt=0)
    type: str = Field(default="expense", pattern=r"^(expense|income|transfer)$")
    transaction_date: date
    merchant_name: Optional[str] = Field(default=None, max_length=255)


class ImportPreviewRequest(BaseModel):
    source: str = Field(default="import", max_length=60)
    items: list[ImportPreviewItem] = Field(min_length=1, max_length=200)


@router.post("/imports/preview")
async def preview_import(
    payload: ImportPreviewRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    require_scope(actor, "imports:propose")
    ensure_agent_schema(db)
    uid = actor.user_id
    payload_dict = payload.model_dump(mode="json")
    payload_hash = _payload_hash({"operation": "imports.preview", "payload": payload_dict})
    if idempotency_key:
        replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
        if replay is not None:
            return replay

    batch_dates = [item.transaction_date for item in payload.items]
    existing_hashes = {
        _dedup_hash(uid, tx.transaction_date, Decimal(str(tx.amount)), tx.description)
        for tx in db.query(Transaction)
        .filter(
            Transaction.user_id == uid,
            Transaction.deleted_at.is_(None),
            Transaction.transaction_date >= min(batch_dates),
            Transaction.transaction_date <= max(batch_dates),
        )
        .all()
    }
    pending_hashes = {
        _dedup_hash(uid, p.transaction_date, Decimal(str(p.amount)), p.description)
        for p in db.query(OFPendingTransaction)
        .filter(
            OFPendingTransaction.user_id == uid,
            OFPendingTransaction.status == "pending",
            OFPendingTransaction.transaction_date >= min(batch_dates),
            OFPendingTransaction.transaction_date <= max(batch_dates),
        )
        .all()
    }
    proposal_hashes = {
        p.dedup_hash
        for p in db.query(AgentProposal)
        .filter(AgentProposal.user_id == uid, AgentProposal.status == "pending")
        .all()
        if p.dedup_hash
    }

    classified = []
    batch_seen: set[str] = set()
    for item in payload.items:
        dedup = _dedup_hash(uid, item.transaction_date, item.amount, item.description)
        if dedup in batch_seen:
            classification = "duplicate_in_batch"
        elif dedup in existing_hashes:
            classification = "duplicate_existing_transaction"
        elif dedup in pending_hashes:
            classification = "duplicate_open_finance_pending"
        elif dedup in proposal_hashes:
            classification = "duplicate_agent_proposal"
        else:
            classification = "new"
        batch_seen.add(dedup)
        classified.append({**item.model_dump(mode="json"), "classification": classification})

    result = {
        "source": payload.source,
        "total": len(classified),
        "new_count": sum(1 for i in classified if i["classification"] == "new"),
        "duplicate_count": sum(1 for i in classified if i["classification"] != "new"),
        "items": classified,
        "created_transaction": False,
        "message": "Preview apenas; nada foi importado. Use transactions/propose para enfileirar aprovação.",
    }
    if idempotency_key:
        _record_operation(
            db, actor, key=idempotency_key, operation="imports.preview",
            payload_hash=payload_hash, result=result,
        )
    _audit(
        db, actor, entity_type="agent_import_preview", entity_id=None,
        action="preview_import",
        new_values={"source": payload.source, "total": result["total"], "new_count": result["new_count"]},
        idempotency_key=idempotency_key,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if idempotency_key:
            replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
            if replay is not None:
                return replay
        raise
    return result


# ---------------------------------------------------------------------------
# GET /agent/v1/audit
# ---------------------------------------------------------------------------


@router.get("/audit")
async def agent_audit(
    actor_filter: Optional[str] = Query(default=None, alias="actor", pattern=r"^(agent|user)$"),
    limit: int = Query(default=100, ge=1, le=500),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    require_scope(actor, "finance:read")
    ensure_agent_schema(db)
    q = db.query(AuditLog).filter(AuditLog.user_id == actor.user_id)
    if actor_filter:
        q = q.filter(AuditLog.actor_type == actor_filter)
    rows = q.order_by(AuditLog.created_at.desc()).limit(limit).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "entity_type": row.entity_type,
                "entity_id": str(row.entity_id) if row.entity_id else None,
                "action": row.action,
                "actor_type": row.actor_type,
                "api_key_id": str(row.api_key_id) if row.api_key_id else None,
                "idempotency_key": row.idempotency_key,
                "new_values": row.new_values,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]
    }
