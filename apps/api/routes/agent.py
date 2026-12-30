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
import os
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
from sqlalchemy.orm import Session, joinedload

from database.base import get_db
from database.models import (
    Account,
    AccountType,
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
    InvestmentAsset,
    OFCardBill,
    OFConsent,
    OFInstitution,
    OFLinkedAccount,
    OFPendingTransaction,
    OFSyncJob,
    CategoryRule,
    RecurringRule,
    SpendingLimit,
    Transaction,
    LimitPeriod,
    LimitType,
    TransactionCategory,
    TransactionType,
)
from services.investments_sync import ensure_investment_principal_schema
from services.market_data import classify_b3_ticker, normalize_ticker
from services.pluggy_client import (
    fetch_pluggy_accounts,
    fetch_pluggy_investments,
    fetch_pluggy_item,
    is_pluggy_configured,
    normalize_pluggy_balance,
)
from utils.auth import verify_token
from utils.display_month import DisplayMonthResolver
from utils.uuid_utils import parse_uuid

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent/v1", tags=["agent"])

AGENT_SCOPES = {"finance:read", "digest:read", "transactions:propose", "imports:propose", "mirror:write"}
LEGACY_SCOPE_EXPANSION = {
    "read": {"finance:read", "digest:read"},
    "write": {"transactions:propose", "imports:propose", "mirror:write"},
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
    db: Session,
    uid: UUID,
    since: Optional[datetime] = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    accts = db.query(Account).filter(Account.user_id == uid, Account.deleted_at.is_(None)).all()
    acct_map = {a.id: a.name for a in accts}

    of_q = db.query(OFPendingTransaction).filter(
        OFPendingTransaction.user_id == uid, OFPendingTransaction.status == "pending"
    )
    if since is not None:
        of_q = of_q.filter(OFPendingTransaction.created_at >= since)
    of_total = of_q.count()
    of_rows = (
        of_q.order_by(
            OFPendingTransaction.created_at.desc(),
            OFPendingTransaction.transaction_date.desc(),
            OFPendingTransaction.id.desc(),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )

    prop_q = db.query(AgentProposal).filter(
        AgentProposal.user_id == uid, AgentProposal.status == "pending"
    )
    if since is not None:
        prop_q = prop_q.filter(AgentProposal.created_at >= since)
    prop_total = prop_q.count()
    prop_rows = (
        prop_q.order_by(AgentProposal.created_at.desc(), AgentProposal.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    ai_q = db.query(AISuggestion).filter(
        AISuggestion.user_id == uid, AISuggestion.status == "pending"
    )
    ai_total = ai_q.count()
    ai_rows = (
        ai_q.order_by(AISuggestion.created_at.desc(), AISuggestion.id.desc())
        .offset(offset)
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
        # counts are queue totals, not page sizes, so callers can paginate
        # until they have every item.
        "counts": {
            "open_finance_pending": of_total,
            "agent_proposals": prop_total,
            "ai_suggestions": ai_total,
        },
        "pagination": {"limit": limit, "offset": offset},
    }


# ---------------------------------------------------------------------------
# GET /agent/v1/pending — unified approval queue
# ---------------------------------------------------------------------------


@router.get("/pending")
async def agent_pending(
    since: Optional[datetime] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    require_scope(actor, "finance:read")
    ensure_agent_schema(db)
    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        **_pending_items(db, actor.user_id, since, limit=limit, offset=offset),
    }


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
    # Bucketed by DISPLAY month (utils.display_month): card charges count
    # in their invoice due month; everything else in its own month.
    resolver = DisplayMonthResolver.from_db(db, uid)
    current_ym = today.strftime("%Y-%m")
    spent_by_category: dict[str, Decimal] = {}
    expense_txs = (
        db.query(Transaction)
        .options(joinedload(Transaction.categories).joinedload(TransactionCategory.category))
        .filter(
            Transaction.user_id == uid,
            Transaction.type == TransactionType.EXPENSE,
            Transaction.deleted_at.is_(None),
        )
        .all()
    )
    for tx in expense_txs:
        if resolver.display_month(tx) != current_ym:
            continue
        for link in tx.categories or []:
            if link.category is not None and link.category.name:
                key = str(link.category.name).lower()
                spent_by_category[key] = spent_by_category.get(key, Decimal("0")) + Decimal(str(tx.amount or 0))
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


# ---------------------------------------------------------------------------
# GET /agent/v1/open-finance/status — read-only Open Finance diagnostics
# ---------------------------------------------------------------------------


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


@router.get("/open-finance/status")
async def agent_open_finance_status(
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    """Diagnose why Open Finance pendencies may stay at zero.

    Read-only and deliberately free of sensitive banking data: no balances,
    no full account numbers, no owner name, no transaction descriptions.
    Live Pluggy item status is fetched when credentials are configured so
    an expired/revoked consent or a stuck item is visible to the agent
    instead of failing silently in webhook/cron logs.
    """
    require_scope(actor, "finance:read")
    ensure_agent_schema(db)
    uid = actor.user_id
    now = datetime.utcnow()
    configured = is_pluggy_configured()
    backend_url = os.getenv("BACKEND_PUBLIC_URL", "https://mony-api-one.vercel.app").rstrip("/")

    linked_rows = (
        db.query(OFLinkedAccount)
        .filter(OFLinkedAccount.user_id == uid)
        .order_by(OFLinkedAccount.created_at.asc())
        .all()
    )
    institutions = {
        row.id: row
        for row in db.query(OFInstitution)
        .filter(OFInstitution.id.in_([r.institution_id for r in linked_rows] or [uuid4()]))
        .all()
    }
    consents = {
        row.id: row
        for row in db.query(OFConsent)
        .filter(OFConsent.id.in_([r.consent_id for r in linked_rows] or [uuid4()]))
        .all()
    }

    # Live item status, once per distinct Pluggy item.
    live_items: dict[str, dict[str, Any]] = {}
    for item_id in sorted({r.external_item_id for r in linked_rows if r.external_item_id}):
        if not configured or item_id.startswith("sandbox-"):
            live_items[item_id] = {"checked": False, "reason": "pluggy_not_configured_or_sandbox"}
            continue
        try:
            item = await fetch_pluggy_item(item_id)
            connector = item.get("connector") or {}
            error = item.get("error") or {}
            live_items[item_id] = {
                "checked": True,
                "status": item.get("status"),
                "execution_status": item.get("executionStatus"),
                "updated_at": item.get("updatedAt"),
                "last_updated_at": item.get("lastUpdatedAt"),
                "connector_name": connector.get("name"),
                "error_code": error.get("code") if isinstance(error, dict) else None,
                "error_message": (
                    str(error.get("message"))[:300]
                    if isinstance(error, dict) and error.get("message")
                    else None
                ),
            }
        except Exception as exc:  # noqa: BLE001 - diagnosis must not 500
            live_items[item_id] = {
                "checked": True,
                "error": f"{type(exc).__name__}: {str(exc)[:300]}",
            }

    accounts: list[dict[str, Any]] = []
    diagnosis: list[str] = []
    if not configured:
        diagnosis.append("pluggy_credentials_not_configured")
    if not linked_rows:
        diagnosis.append("no_linked_accounts")
    for row in linked_rows:
        consent = consents.get(row.consent_id)
        consent_status = (
            consent.status.value if consent is not None and hasattr(consent.status, "value")
            else (str(consent.status) if consent is not None else None)
        )
        item_id = row.external_item_id
        live = live_items.get(item_id or "", {"checked": False, "reason": "no_external_item_id"})
        stale = bool(
            row.is_active
            and (row.last_sync_at is None or row.last_sync_at < now - timedelta(hours=48))
        )
        accounts.append(
            {
                "linked_account_id": str(row.id),
                "provider": row.provider,
                "institution_name": institutions[row.institution_id].name
                if row.institution_id in institutions
                else None,
                "account_type": row.account_type,
                "account_number_last4": row.account_number_last4,
                "is_active": bool(row.is_active),
                "mony_account_linked": row.mony_account_id is not None,
                "external_item_id_suffix": item_id[-6:] if item_id else None,
                "sync_status": row.sync_status,
                "last_sync_at": _iso(row.last_sync_at),
                "last_sync_attempt_at": _iso(row.last_sync_attempt_at),
                "last_sync_error": str(row.last_sync_error)[:500] if row.last_sync_error else None,
                "stale_over_48h": stale,
                "consent_status": consent_status,
                "consent_expires_at": _iso(consent.expires_at) if consent is not None else None,
                "live_item": live,
            }
        )
        if not row.is_active:
            diagnosis.append("linked_account_inactive")
        if row.mony_account_id is None:
            diagnosis.append("linked_account_without_mony_account")
        if row.last_sync_at is None:
            diagnosis.append("never_synced")
        elif stale:
            diagnosis.append("sync_stale_over_48h")
        if row.last_sync_error:
            diagnosis.append("last_sync_error_present")
        if consent_status and consent_status != "AUTHORIZED":
            diagnosis.append("consent_not_authorized")
        if consent is not None and consent.expires_at and consent.expires_at < now:
            diagnosis.append("consent_expired")
        if live.get("checked") and live.get("error"):
            diagnosis.append("pluggy_item_lookup_failed")
        elif live.get("checked") and live.get("status") not in (None, "UPDATED"):
            diagnosis.append("pluggy_item_not_updated")

    pending_counts = {
        status_value: count
        for status_value, count in db.query(OFPendingTransaction.status, func.count())
        .filter(OFPendingTransaction.user_id == uid)
        .group_by(OFPendingTransaction.status)
        .all()
    }
    latest_pending = (
        db.query(func.max(OFPendingTransaction.created_at))
        .filter(OFPendingTransaction.user_id == uid)
        .scalar()
    )
    jobs = (
        db.query(OFSyncJob)
        .filter(OFSyncJob.user_id == uid)
        .order_by(OFSyncJob.created_at.desc())
        .limit(10)
        .all()
    )
    if linked_rows and not jobs:
        diagnosis.append("no_sync_jobs_recorded")
    if not os.getenv("PLUGGY_WEBHOOK_SECRET", "").strip():
        diagnosis.append("webhook_signing_secret_not_configured_warning_only")

    return {
        "generated_at": now.isoformat() + "Z",
        "pluggy_configured": configured,
        "mode": "live" if configured else "sandbox",
        "expected_webhook_url": f"{backend_url}/open-finance/pluggy/webhook",
        "webhook_signing_secret_configured": bool(
            os.getenv("PLUGGY_WEBHOOK_SECRET", "").strip()
        ),
        "linked_accounts": accounts,
        "pending_counts_by_status": pending_counts,
        "latest_pending_created_at": _iso(latest_pending),
        "recent_sync_jobs": [
            {
                "trigger": job.trigger,
                "status": job.status,
                "accounts_queued": job.accounts_queued,
                "accounts_processed": job.accounts_processed,
                "transactions_inserted": job.transactions_inserted,
                "transactions_skipped": job.transactions_skipped,
                "error_message": str(job.error_message)[:500] if job.error_message else None,
                "started_at": _iso(job.started_at),
                "finished_at": _iso(job.finished_at),
                "created_at": _iso(job.created_at),
            }
            for job in jobs
        ],
        "diagnosis": sorted(set(diagnosis)),
    }


@router.get("/open-finance/investments")
async def agent_open_finance_investments(
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    """Diagnose why Pluggy investment positions may not reach the tab.

    Read-only. For every linked Pluggy item, fetches the live positions the
    same way ``POST /investments/sync-pluggy`` does and replays that sync's
    store/skip rules in memory, so a position that Pluggy returns but the
    sync would silently drop is visible with the exact reason. Also returns
    what is actually stored in ``investment_assets`` (including soft-deleted
    rows) so "synced but not displayed" is distinguishable from "never
    returned by Pluggy". No credentials, no full item ids, no writes.
    """
    require_scope(actor, "finance:read")
    ensure_agent_schema(db)
    ensure_investment_principal_schema()
    uid = actor.user_id
    configured = is_pluggy_configured()

    linked_rows = (
        db.query(OFLinkedAccount)
        .filter(OFLinkedAccount.user_id == uid, OFLinkedAccount.provider == "pluggy")
        .order_by(OFLinkedAccount.created_at.asc())
        .all()
    )
    item_ids = sorted({r.external_item_id for r in linked_rows if r.external_item_id})
    institution_by_item = {}
    for row in linked_rows:
        if row.external_item_id and row.external_item_id not in institution_by_item:
            inst = (
                db.query(OFInstitution)
                .filter(OFInstitution.id == row.institution_id)
                .first()
            )
            institution_by_item[row.external_item_id] = {
                "institution_name": inst.name if inst else None,
                "account_types": [],
                "last4": [],
            }
        if row.external_item_id:
            entry = institution_by_item[row.external_item_id]
            entry["account_types"].append(row.account_type)
            entry["last4"].append(row.account_number_last4)

    items: list[dict[str, Any]] = []
    for item_id in item_ids:
        entry: dict[str, Any] = {
            "item_id_suffix": item_id[-6:],
            **institution_by_item.get(item_id, {}),
        }
        if not configured or item_id.startswith("sandbox-"):
            entry["checked"] = False
            entry["reason"] = "pluggy_not_configured_or_sandbox"
            items.append(entry)
            continue
        try:
            positions = await fetch_pluggy_investments(item_id)
        except Exception as exc:  # noqa: BLE001 - diagnosis must not 500
            entry["checked"] = True
            entry["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
            items.append(entry)
            continue
        summarized: list[dict[str, Any]] = []
        total_balance = Decimal("0")
        for pos in positions:
            # Replay sync_pluggy_investments' derivation/skip rules verbatim.
            raw_code = pos.get("code") or pos.get("isin") or pos.get("name") or "ATIVO"
            ticker = normalize_ticker(str(raw_code))
            p_type = str(pos.get("type") or "").upper()
            p_sub = str(pos.get("subtype") or "").upper()
            if p_type == "FIXED_INCOME" or p_sub in ("CDB", "LCI", "LCA", "TREASURY"):
                cls = "fixed_income"
            elif "REAL_ESTATE" in p_sub or "FII" in p_sub:
                cls = "fii"
            elif "ETF" in p_sub:
                cls = "etf"
            elif "BDR" in p_sub:
                cls = "bdr"
            else:
                cls = classify_b3_ticker(ticker)
            qty = Decimal(str(pos.get("quantity") or 1))
            unit_val = Decimal(str(pos.get("value") or 0))
            balance = Decimal(str(pos.get("balance") or 0))
            if balance <= 0 and unit_val > 0 and qty > 0:
                balance = unit_val * qty
            skip_reason = None
            if not ticker:
                skip_reason = "empty_ticker"
            elif qty <= 0 or balance <= 0:
                skip_reason = "non_positive_quantity_or_balance"
            total_balance += balance
            summarized.append(
                {
                    "pluggy_id_suffix": str(pos.get("id") or "")[-6:] or None,
                    "code": pos.get("code"),
                    "name": pos.get("name"),
                    "type": pos.get("type"),
                    "subtype": pos.get("subtype"),
                    "quantity": float(qty),
                    "value": float(unit_val),
                    "balance": float(balance),
                    "amount": pos.get("amount"),
                    "amount_original": pos.get("amountOriginal"),
                    "amount_profit": pos.get("amountProfit"),
                    "taxes": pos.get("taxes"),
                    "taxes2": pos.get("taxes2"),
                    "due_date": pos.get("dueDate"),
                    "rate": pos.get("rate"),
                    "rate_type": pos.get("rateType"),
                    "institution_name": (pos.get("institution") or {}).get("name"),
                    "derived_ticker": ticker,
                    "derived_asset_class": cls,
                    "sync_would_store": skip_reason is None,
                    "sync_skip_reason": skip_reason,
                }
            )
        entry["checked"] = True
        entry["positions_count"] = len(positions)
        entry["positions_total_balance"] = float(total_balance)
        entry["positions"] = summarized
        items.append(entry)

    stored_rows = (
        db.query(InvestmentAsset)
        .filter(InvestmentAsset.user_id == uid)
        .order_by(InvestmentAsset.broker.asc(), InvestmentAsset.ticker.asc())
        .all()
    )
    stored: list[dict[str, Any]] = []
    active_total = Decimal("0")
    for a in stored_rows:
        value = (a.quantity or Decimal("0")) * (a.average_price or Decimal("0"))
        if a.deleted_at is None:
            active_total += value
        stored.append(
            {
                "ticker": a.ticker,
                "name": a.name,
                "asset_class": a.asset_class,
                "broker": a.broker,
                "quantity": float(a.quantity or 0),
                "average_price": float(a.average_price or 0),
                "principal_amount": float(a.principal_amount) if a.principal_amount else None,
                "stored_value": float(value),
                "external_id_suffix": a.external_id[-6:] if a.external_id else None,
                "deleted": a.deleted_at is not None,
                "updated_at": _iso(a.updated_at),
            }
        )

    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "pluggy_configured": configured,
        "pluggy_items": items,
        "stored_assets": stored,
        "stored_active_count": sum(1 for a in stored_rows if a.deleted_at is None),
        "stored_active_total_value": float(active_total),
    }


# ---------------------------------------------------------------------------
# GET /agent/v1/open-finance/accounts — account balance diagnostics
#
# Read-only. For every account of the user: the stored balance, the live
# Pluggy balance (raw and normalized to Mony's sign convention) when the
# account is Pluggy-linked, and per-account transaction aggregates. This
# is what distinguishes "stored balance drifted/duplicated" from "the
# bank really reports this" when the accounts page looks wrong.
# ---------------------------------------------------------------------------


@router.get("/open-finance/accounts")
async def agent_open_finance_accounts(
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    require_scope(actor, "finance:read")
    ensure_agent_schema(db)
    uid = actor.user_id
    configured = is_pluggy_configured()

    linked_rows = (
        db.query(OFLinkedAccount)
        .filter(OFLinkedAccount.user_id == uid, OFLinkedAccount.provider == "pluggy")
        .all()
    )
    linked_by_account: dict[UUID, OFLinkedAccount] = {
        r.mony_account_id: r for r in linked_rows if r.mony_account_id
    }

    live_by_pluggy_id: dict[str, dict[str, Any]] = {}
    live_errors: dict[str, str] = {}
    for item_id in sorted({r.external_item_id for r in linked_rows if r.external_item_id}):
        if not configured or item_id.startswith("sandbox-"):
            continue
        try:
            for p_acct in await fetch_pluggy_accounts(item_id):
                live_by_pluggy_id[str(p_acct.get("id"))] = p_acct
        except Exception as exc:  # noqa: BLE001 - diagnosis must not 500
            live_errors[item_id[-6:]] = f"{type(exc).__name__}: {str(exc)[:200]}"

    accounts = (
        db.query(Account)
        .filter(Account.user_id == uid, Account.deleted_at.is_(None))
        .order_by(Account.created_at.asc())
        .all()
    )
    resolver = DisplayMonthResolver.from_db(db, uid)

    out: list[dict[str, Any]] = []
    stored_total = Decimal("0")
    anchored_total = Decimal("0")
    for acct in accounts:
        stored = Decimal(str(acct.balance or 0))
        stored_total += stored
        entry: dict[str, Any] = {
            "id": str(acct.id),
            "name": acct.name,
            "type": acct.type.value if hasattr(acct.type, "value") else str(acct.type),
            "stored_balance": _money(stored),
            "is_default": bool(acct.is_default),
            "user_edited": bool(getattr(acct, "user_edited", False)),
            "origin_provider": (acct.origin_metadata or {}).get("provider"),
        }
        linked = linked_by_account.get(acct.id)
        live_match: Optional[dict[str, Any]] = None
        if linked is not None:
            entry["linked"] = {
                "linked_account_id": str(linked.id),
                "account_type": linked.account_type,
                "last4": linked.account_number_last4,
                "is_active": bool(linked.is_active),
                "item_id_suffix": (linked.external_item_id or "")[-6:] or None,
            }
            live_match = live_by_pluggy_id.get(str(linked.external_account_id))
        if live_match is not None:
            normalized = normalize_pluggy_balance(acct.type, live_match.get("balance"))
            credit_data = live_match.get("creditData") or {}
            entry["pluggy_live"] = {
                "raw_balance": _money(live_match.get("balance") or 0),
                "normalized_balance": _money(normalized),
                "credit_limit": _money(credit_data.get("creditLimit") or 0) or None,
                "available_credit_limit": _money(credit_data.get("availableCreditLimit") or 0) or None,
                "minimum_payment": _money(credit_data.get("minimumPayment") or 0) or None,
                "balance_close_date": credit_data.get("balanceCloseDate"),
                "balance_due_date": credit_data.get("balanceDueDate"),
            }
            anchored_total += normalized
        else:
            entry["pluggy_live"] = None
            anchored_total += stored

        agg_rows = (
            db.query(Transaction.type, func.count(Transaction.id), func.coalesce(func.sum(Transaction.amount), 0))
            .filter(
                Transaction.user_id == uid,
                Transaction.account_id == acct.id,
                Transaction.deleted_at.is_(None),
            )
            .group_by(Transaction.type)
            .all()
        )
        # Monthly buckets use the DISPLAY month (utils.display_month):
        # card charges count in their invoice due month; Pix, boleto,
        # transfers, debit and income count in their own month. There is
        # no longer a "sem_mes" bucket — every transaction has a month.
        acct_txs = (
            db.query(Transaction)
            .filter(
                Transaction.user_id == uid,
                Transaction.account_id == acct.id,
                Transaction.deleted_at.is_(None),
            )
            .all()
        )
        by_month: dict[str, dict[str, Any]] = {}
        for tx in acct_txs:
            key = resolver.display_month(tx)
            bucket = by_month.setdefault(key, {})
            tname = tx.type.value if hasattr(tx.type, "value") else str(tx.type)
            cell = bucket.setdefault(tname, {"count": 0, "total": 0.0})
            cell["count"] += 1
            cell["total"] = round(cell["total"] + float(tx.amount or 0), 2)
        entry["transactions_by_month"] = by_month
        entry["transactions"] = {
            (t.value if hasattr(t, "value") else str(t)): {"count": int(c), "total": _money(s)}
            for t, c, s in agg_rows
        }
        entry["transactions_total_count"] = sum(int(c) for _, c, _ in agg_rows)
        pend_rows = (
            db.query(OFPendingTransaction.status, func.count(OFPendingTransaction.id))
            .filter(
                OFPendingTransaction.user_id == uid,
                OFPendingTransaction.mony_account_id == acct.id,
            )
            .group_by(OFPendingTransaction.status)
            .all()
        )
        entry["pendings_by_status"] = {str(s): int(c) for s, c in pend_rows}
        out.append(entry)

    linked_out: list[dict[str, Any]] = []
    for row in linked_rows:
        live = live_by_pluggy_id.get(str(row.external_account_id))
        pend_count = (
            db.query(func.count(OFPendingTransaction.id))
            .filter(OFPendingTransaction.linked_account_id == row.id)
            .scalar()
        )
        linked_out.append({
            "linked_account_id": str(row.id),
            "account_type": row.account_type,
            "last4": row.account_number_last4,
            "is_active": bool(row.is_active),
            "mony_account_id": str(row.mony_account_id) if row.mony_account_id else None,
            "external_account_id_suffix": str(row.external_account_id)[-6:],
            "item_id_suffix": (row.external_item_id or "")[-6:] or None,
            "pendings_total": int(pend_count or 0),
            "pluggy_live_raw_balance": _money(live.get("balance") or 0) if live else None,
            "pluggy_live_normalized_balance": (
                _money(normalize_pluggy_balance(row.account_type, live.get("balance")))
                if live else None
            ),
        })

    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "pluggy_configured": configured,
        "live_fetch_errors": live_errors,
        "accounts": out,
        "linked_accounts": linked_out,
        "stored_total": _money(stored_total),
        "anchored_total": _money(anchored_total),
    }


# ---------------------------------------------------------------------------
# POST /agent/v1/accounts/merge — unify a duplicated account into another
# POST /agent/v1/accounts/adjust-balance — set an account's absolute balance
#
# Calibration writes for the agent (mirror:write), audited and idempotent,
# in the same bounded style as the sheet mirror. Merge moves every
# reference (transactions, approval-queue rows, recurring rules, credit
# card profiles, OF links) from the source account to the target and
# soft-deletes the emptied source — no transaction is ever deleted.
# Adjust-balance exists because manual accounts have no bank anchor: it
# records the audited correction of a drifted stored balance.
# ---------------------------------------------------------------------------


class AccountMergeRequest(BaseModel):
    source_account_id: str
    target_account_id: str
    target_balance: Optional[Decimal] = None
    transfer_default: bool = True


class AccountAdjustBalanceRequest(BaseModel):
    account_id: str
    new_balance: Decimal
    reason: str = Field(default="agent_calibration", max_length=120)


@router.post("/accounts/merge")
async def agent_merge_accounts(
    payload: AccountMergeRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    _require_mirror_scope(actor)
    ensure_agent_schema(db)
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key é obrigatório.")
    uid = actor.user_id
    payload_dict = payload.model_dump(mode="json")
    payload_hash = _payload_hash(payload_dict)
    replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
    if replay is not None:
        return replay

    source_id = parse_uuid(payload.source_account_id, "source_account_id")
    target_id = parse_uuid(payload.target_account_id, "target_account_id")
    if source_id == target_id:
        raise HTTPException(status_code=400, detail="Conta de origem e destino são a mesma.")
    source = (
        db.query(Account)
        .filter(Account.id == source_id, Account.user_id == uid, Account.deleted_at.is_(None))
        .first()
    )
    target = (
        db.query(Account)
        .filter(Account.id == target_id, Account.user_id == uid, Account.deleted_at.is_(None))
        .first()
    )
    if source is None or target is None:
        raise HTTPException(status_code=404, detail="Conta de origem ou destino não encontrada.")

    report: dict[str, Any] = {
        "source_account": {"id": str(source.id), "name": source.name,
                           "balance_before": _money(source.balance)},
        "target_account": {"id": str(target.id), "name": target.name,
                           "balance_before": _money(target.balance)},
    }
    moved = {}
    moved["transactions"] = (
        db.query(Transaction)
        .filter(Transaction.user_id == uid, Transaction.account_id == source.id)
        .update({Transaction.account_id: target.id}, synchronize_session=False)
    )
    moved["pendings"] = (
        db.query(OFPendingTransaction)
        .filter(OFPendingTransaction.user_id == uid,
                OFPendingTransaction.mony_account_id == source.id)
        .update({OFPendingTransaction.mony_account_id: target.id}, synchronize_session=False)
    )
    moved["recurring_rules"] = (
        db.query(RecurringRule)
        .filter(RecurringRule.user_id == uid, RecurringRule.account_id == source.id)
        .update({RecurringRule.account_id: target.id}, synchronize_session=False)
    )
    moved["credit_cards"] = (
        db.query(CreditCard)
        .filter(CreditCard.user_id == uid, CreditCard.account_id == source.id)
        .update({CreditCard.account_id: target.id}, synchronize_session=False)
    )
    moved["linked_accounts"] = (
        db.query(OFLinkedAccount)
        .filter(OFLinkedAccount.user_id == uid, OFLinkedAccount.mony_account_id == source.id)
        .update({OFLinkedAccount.mony_account_id: target.id}, synchronize_session=False)
    )
    report["moved"] = moved

    if payload.target_balance is not None:
        target.balance = payload.target_balance
    report["target_account"]["balance_after"] = _money(target.balance)

    if source.is_default and payload.transfer_default:
        target.is_default = True
    source.is_default = False
    source.deleted_at = datetime.utcnow()
    report["source_soft_deleted"] = True

    _audit(db, actor, entity_type="account", entity_id=target.id,
           action="account_merge", new_values=report, idempotency_key=idempotency_key)
    _record_operation(db, actor, key=idempotency_key, operation="account_merge",
                      payload_hash=payload_hash, result=report)
    db.commit()
    return report


@router.post("/accounts/adjust-balance")
async def agent_adjust_account_balance(
    payload: AccountAdjustBalanceRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    _require_mirror_scope(actor)
    ensure_agent_schema(db)
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key é obrigatório.")
    uid = actor.user_id
    payload_dict = payload.model_dump(mode="json")
    payload_hash = _payload_hash(payload_dict)
    replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
    if replay is not None:
        return replay

    account_id = parse_uuid(payload.account_id, "account_id")
    acct = (
        db.query(Account)
        .filter(Account.id == account_id, Account.user_id == uid, Account.deleted_at.is_(None))
        .first()
    )
    if acct is None:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")

    report = {
        "account": {"id": str(acct.id), "name": acct.name, "type": str(acct.type)},
        "balance_before": _money(acct.balance),
        "balance_after": _money(payload.new_balance),
        "reason": payload.reason,
    }
    acct.balance = payload.new_balance
    _audit(db, actor, entity_type="account", entity_id=acct.id,
           action="account_adjust_balance", new_values=report,
           idempotency_key=idempotency_key)
    _record_operation(db, actor, key=idempotency_key, operation="account_adjust_balance",
                      payload_hash=payload_hash, result=report)
    db.commit()
    return report


class AccountRelinkRequest(BaseModel):
    linked_account_id: str
    target_account_id: Optional[str] = None
    new_account_name: Optional[str] = Field(default=None, max_length=100)


@router.post("/accounts/relink-linked")
async def agent_relink_linked_account(
    payload: AccountRelinkRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    """Point an OF linked account at a different Mony account.

    Repairs connect-time collisions where two Pluggy accounts of one item
    (e.g. Bradesco checking + savings, same display name and last4) were
    merged into a single Mony account and kept overwriting each other's
    anchored balance. Creates a fresh account when no target is given.
    Transactions are NOT moved — they stay on the account they were
    posted to; only the link (and therefore future syncs/anchors) moves.
    """
    _require_mirror_scope(actor)
    ensure_agent_schema(db)
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key é obrigatório.")
    uid = actor.user_id
    payload_dict = payload.model_dump(mode="json")
    payload_hash = _payload_hash(payload_dict)
    replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
    if replay is not None:
        return replay

    linked_id = parse_uuid(payload.linked_account_id, "linked_account_id")
    linked = (
        db.query(OFLinkedAccount)
        .filter(OFLinkedAccount.id == linked_id, OFLinkedAccount.user_id == uid)
        .first()
    )
    if linked is None:
        raise HTTPException(status_code=404, detail="Conta vinculada não encontrada.")

    previous_account_id = linked.mony_account_id
    if payload.target_account_id:
        target = (
            db.query(Account)
            .filter(Account.id == parse_uuid(payload.target_account_id, "target_account_id"),
                    Account.user_id == uid, Account.deleted_at.is_(None))
            .first()
        )
        if target is None:
            raise HTTPException(status_code=404, detail="Conta de destino não encontrada.")
    else:
        type_map = {
            "checking": AccountType.CHECKING,
            "savings": AccountType.SAVINGS,
            "credit_card": AccountType.CREDIT_CARD,
            "investment": AccountType.INVESTMENT,
        }
        acct_type = type_map.get((linked.account_type or "").lower(), AccountType.CHECKING)
        inst = db.query(OFInstitution).filter(OFInstitution.id == linked.institution_id).first()
        inst_name = inst.name if inst else "Open Finance"
        label = {"checking": "Conta Corrente", "savings": "Poupança",
                 "credit_card": "Cartão", "investment": "Investimentos"}.get(
            (linked.account_type or "").lower(), "Conta")
        name = payload.new_account_name or (
            f"{inst_name} · {label} ({linked.account_number_last4})"
            if linked.account_number_last4 else f"{inst_name} · {label}"
        )
        target = Account(
            user_id=uid, name=name[:100], type=acct_type, balance=Decimal("0"),
            currency=linked.currency or "BRL", user_edited=False,
            origin_metadata={"provider": "pluggy", "relinked_by": "agent",
                             "linked_account_id": str(linked.id)},
        )
        db.add(target)
        db.flush()

    linked.mony_account_id = target.id
    report = {
        "linked_account_id": str(linked.id),
        "account_type": linked.account_type,
        "last4": linked.account_number_last4,
        "previous_mony_account_id": str(previous_account_id) if previous_account_id else None,
        "target_account": {"id": str(target.id), "name": target.name,
                           "type": target.type.value if hasattr(target.type, "value") else str(target.type)},
    }
    _audit(db, actor, entity_type="account", entity_id=target.id,
           action="account_relink_linked", new_values=report,
           idempotency_key=idempotency_key)
    _record_operation(db, actor, key=idempotency_key, operation="account_relink_linked",
                      payload_hash=payload_hash, result=report)
    db.commit()
    return report


# ---------------------------------------------------------------------------
# GET /agent/v1/state — full read-only snapshot for audit/backup
# POST /agent/v1/sync/sheet-mirror — idempotent sheet calibration mirror
#
# The spreadsheet is the current correct base used to calibrate Mony once;
# the destination regime is Mony automated via Open Finance with the agent
# categorizing and maintaining limits/goals/recurrences. The mirror write is
# bounded: budgets, goal, recurrences, category rules and transactions
# upserted by external_id, soft-delete only for explicitly listed duplicate
# ids, every run audited and idempotent. It never pays or moves money.
# Authorization: explicit ``mirror:write`` scope, or a full Fase 1 agent
# preset key (all four original scopes together).
# ---------------------------------------------------------------------------

_FULL_PRESET_SCOPES = {"finance:read", "digest:read", "transactions:propose", "imports:propose"}


def _require_mirror_scope(actor: AgentActor) -> None:
    if "mirror:write" in actor.scopes or _FULL_PRESET_SCOPES.issubset(actor.scopes):
        return
    raise HTTPException(
        status_code=403,
        detail="Escopo insuficiente: requer 'mirror:write' ou o preset completo do agente.",
    )


@router.get("/state")
async def agent_state(
    month: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    require_scope(actor, "finance:read")
    ensure_agent_schema(db)
    uid = actor.user_id
    target_month = month or date.today().strftime("%Y-%m")
    accounts = db.query(Account).filter(Account.user_id == uid, Account.deleted_at.is_(None)).all()
    acct_map = {a.id: a.name for a in accounts}
    categories = db.query(Category).filter(Category.user_id == uid, Category.deleted_at.is_(None)).all()
    cat_map = {c.id: c.name for c in categories}
    tx_categories: dict[UUID, list[str]] = defaultdict(list)
    for link in (
        db.query(TransactionCategory)
        .join(Transaction, Transaction.id == TransactionCategory.transaction_id)
        .filter(Transaction.user_id == uid)
        .all()
    ):
        if link.category_id in cat_map:
            tx_categories[link.transaction_id].append(cat_map[link.category_id])

    # Month membership and monthly totals use the DISPLAY month
    # (utils.display_month): card charges count in their invoice due
    # month; everything else counts in its own month.
    resolver = DisplayMonthResolver.from_db(db, uid)
    all_txs = (
        db.query(Transaction)
        .filter(Transaction.user_id == uid, Transaction.deleted_at.is_(None))
        .order_by(Transaction.transaction_date.asc(), Transaction.created_at.asc())
        .all()
    )
    month_txs = [tx for tx in all_txs if resolver.display_month(tx) == target_month]
    monthly_totals: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for tx in all_txs:
        key = resolver.display_month(tx)
        monthly_totals[key][tx.type.value if hasattr(tx.type, "value") else str(tx.type)] += float(tx.amount or 0)

    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "month": target_month,
        "accounts": [
            {"id": str(a.id), "name": a.name, "type": a.type.value if hasattr(a.type, "value") else str(a.type),
             "balance": _money(a.balance), "is_default": bool(a.is_default)}
            for a in accounts
        ],
        "categories": [{"id": str(c.id), "name": c.name, "slug": c.slug} for c in categories],
        "budgets": [
            {"category": b.category, "limit_amount": _money(b.limit_amount), "is_active": bool(b.is_active)}
            for b in db.query(Budget).filter(Budget.user_id == uid).all()
        ],
        "spending_limits": [
            {"limit_type": str(l.limit_type.value if hasattr(l.limit_type, "value") else l.limit_type),
             "category": l.category.name if l.category else None,
             "limit_amount": _money(l.limit_amount), "is_active": bool(l.is_active)}
            for l in db.query(SpendingLimit).filter(SpendingLimit.user_id == uid).all()
        ],
        "goals": [
            {"id": str(g.id), "name": g.name, "target_amount": _money(g.target_amount),
             "current_amount": _money(g.current_amount), "target_date": _iso(g.target_date),
             "is_active": bool(g.is_active)}
            for g in db.query(Goal).filter(Goal.user_id == uid).all()
        ],
        "recurring_rules": [
            {"id": str(r.id), "description": r.description, "amount": _money(r.amount),
             "category_name": r.category_name, "day_of_month": r.day_of_month,
             "payment_method": r.payment_method, "frequency": r.frequency,
             "is_active": bool(r.is_active), "auto_create": bool(r.auto_create),
             "account_name": acct_map.get(r.account_id), "source": r.source,
             "last_generated_month": r.last_generated_month}
            for r in db.query(RecurringRule)
            .filter(RecurringRule.user_id == uid, RecurringRule.deleted_at.is_(None))
            .all()
        ],
        "category_rules": [
            {"pattern": r.pattern, "category_name": r.category_name, "action": r.action,
             "is_active": bool(r.is_active), "matches_count": r.matches_count}
            for r in db.query(CategoryRule).filter(CategoryRule.user_id == uid).all()
        ],
        "ai_suggestions_pending": [
            {"id": str(s.id), "module": s.module, "title": s.title}
            for s in db.query(AISuggestion)
            .filter(AISuggestion.user_id == uid, AISuggestion.status == "pending")
            .all()
        ],
        "monthly_totals": {k: {t: round(v, 2) for t, v in sorted(vals.items())} for k, vals in sorted(monthly_totals.items())},
        "month_transactions": [
            {"id": str(tx.id), "description": tx.description, "amount": _money(tx.amount),
             "type": tx.type.value if hasattr(tx.type, "value") else str(tx.type),
             "transaction_date": tx.transaction_date.isoformat(),
             "statement_month": tx.statement_month,
             "categories": tx_categories.get(tx.id, []),
             "account_name": acct_map.get(tx.account_id),
             "payment_method": tx.payment_method, "source": tx.source,
             "external_id": tx.external_id, "is_reconciled": bool(tx.is_reconciled),
             "installment_number": tx.installment_number, "installment_total": tx.installment_total}
            for tx in month_txs
        ],
    }


class MirrorBudget(BaseModel):
    category: str = Field(min_length=1, max_length=100)
    limit_amount: Decimal = Field(gt=0)


class MirrorGoal(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    target_amount: Decimal = Field(gt=0)
    target_date: Optional[date] = None
    current_amount: Optional[Decimal] = Field(default=None, ge=0)


class MirrorRecurring(BaseModel):
    description: str = Field(min_length=1, max_length=255)
    amount: Decimal = Field(gt=0)
    type: str = Field(default="expense", pattern=r"^(expense|income)$")
    last_generated_month: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    category_name: Optional[str] = Field(default=None, max_length=100)
    day_of_month: int = Field(default=5, ge=1, le=31)
    payment_method: Optional[str] = Field(default=None, max_length=30)
    frequency: str = Field(default="monthly", pattern=r"^(monthly|weekly|yearly)$")
    is_active: bool = True
    account_name: Optional[str] = Field(default=None, max_length=100)


class MirrorCategoryRule(BaseModel):
    pattern: str = Field(min_length=2, max_length=120)
    category_name: str = Field(min_length=1, max_length=100)


class MirrorTransaction(BaseModel):
    external_id: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=255)
    amount: Decimal = Field(gt=0)
    type: str = Field(default="expense", pattern=r"^(expense|income|transfer)$")
    transaction_date: date
    original_purchase_date: Optional[date] = None
    statement_month: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    category_name: Optional[str] = Field(default=None, max_length=100)
    payment_method: Optional[str] = Field(default=None, max_length=30)
    installment_number: Optional[int] = None
    installment_total: Optional[int] = None
    account_name: Optional[str] = Field(default=None, max_length=100)
    paid: bool = False


class SheetMirrorRequest(BaseModel):
    source: str = Field(default="sheet_mirror", max_length=60)
    budgets: list[MirrorBudget] = Field(default_factory=list)
    replace_budgets: bool = False
    total_monthly_limit: Optional[Decimal] = Field(default=None, gt=0)
    goal: Optional[MirrorGoal] = None
    recurring: list[MirrorRecurring] = Field(default_factory=list)
    deactivate_recurring_patterns: list[str] = Field(default_factory=list)
    category_rules: list[MirrorCategoryRule] = Field(default_factory=list)
    transactions: list[MirrorTransaction] = Field(default_factory=list, max_length=1000)
    dismiss_ai_suggestion_modules: list[str] = Field(default_factory=list)
    soft_delete_transaction_ids: list[str] = Field(default_factory=list)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", _normalize_text(name)).strip("-")
    return slug[:100] or "categoria"


def _resolve_category(db: Session, uid: UUID, name: str) -> Category:
    categories = (
        db.query(Category).filter(Category.user_id == uid, Category.deleted_at.is_(None)).all()
    )
    target = _normalize_text(name)
    for cat in categories:
        if _normalize_text(cat.name) == target:
            return cat
    cat = Category(user_id=uid, name=name[:100], slug=_slugify(name), is_system=False)
    db.add(cat)
    db.flush()
    return cat


def _resolve_account(db: Session, uid: UUID, name: Optional[str]) -> Account:
    accounts = (
        db.query(Account).filter(Account.user_id == uid, Account.deleted_at.is_(None)).all()
    )
    if name:
        target = _normalize_text(name)
        for acct in accounts:
            if _normalize_text(acct.name) == target:
                return acct
        # Substring fallback must respect the kind of account the sheet row
        # names: a bare bank name ("Bradesco") must resolve to the checking
        # account, never to the credit card of the same bank (that collision
        # posted Pix/boleto rows onto the card account in Dec/2026).
        target_is_card = "cartao" in target or "credito" in target
        for want_card in (target_is_card, not target_is_card):
            for acct in accounts:
                normalized = _normalize_text(acct.name)
                acct_is_card = acct.type == AccountType.CREDIT_CARD
                if acct_is_card != want_card:
                    continue
                if target and (target in normalized or normalized in target):
                    return acct
        acct_type = AccountType.CREDIT_CARD if "cartao" in target else AccountType.CHECKING
        acct = Account(
            user_id=uid, name=name[:100], type=acct_type, balance=Decimal("0"),
            currency="BRL", user_edited=False,
            origin_metadata={"provider": "sheet_mirror"},
        )
        db.add(acct)
        db.flush()
        return acct
    if accounts:
        return next((a for a in accounts if a.is_default), accounts[0])
    acct = Account(
        user_id=uid, name="Planilha (espelho)", type=AccountType.CHECKING,
        balance=Decimal("0"), currency="BRL", is_default=True,
        origin_metadata={"provider": "sheet_mirror"},
    )
    db.add(acct)
    db.flush()
    return acct


@router.post("/sync/sheet-mirror")
async def agent_sheet_mirror(
    payload: SheetMirrorRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    _require_mirror_scope(actor)
    ensure_agent_schema(db)
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key é obrigatório.")
    uid = actor.user_id
    payload_dict = payload.model_dump(mode="json")
    payload_hash = _payload_hash(payload_dict)
    replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
    if replay is not None:
        return replay

    report: dict[str, Any] = {
        "source": payload.source,
        "budgets_upserted": 0, "budgets_deactivated": 0,
        "goal_updated": False, "recurring_upserted": 0, "recurring_deactivated": 0,
        "category_rules_upserted": 0,
        "transactions_created": 0, "transactions_updated": 0,
        "transactions_skipped_already_present": 0,
        "ai_suggestions_dismissed": 0, "transactions_soft_deleted": 0,
    }

    # Budgets (+ optional replace: deactivate budgets outside the mirror set)
    mirrored_categories = set()
    for item in payload.budgets:
        _resolve_category(db, uid, item.category)
        mirrored_categories.add(_normalize_text(item.category))
        budget = (
            db.query(Budget)
            .filter(Budget.user_id == uid, func.lower(Budget.category) == item.category.lower())
            .first()
        )
        if budget is None:
            budget = Budget(user_id=uid, category=item.category, limit_amount=item.limit_amount)
            db.add(budget)
        else:
            budget.category = item.category
            budget.limit_amount = item.limit_amount
            budget.is_active = True
        report["budgets_upserted"] += 1
    if payload.replace_budgets:
        for budget in db.query(Budget).filter(Budget.user_id == uid, Budget.is_active.is_(True)).all():
            if _normalize_text(budget.category) not in mirrored_categories:
                budget.is_active = False
                report["budgets_deactivated"] += 1
    if payload.total_monthly_limit is not None:
        limit = (
            db.query(SpendingLimit)
            .filter(SpendingLimit.user_id == uid, SpendingLimit.limit_type == LimitType.TOTAL,
                    SpendingLimit.period == LimitPeriod.MONTHLY)
            .first()
        )
        if limit is None:
            limit = SpendingLimit(
                user_id=uid, limit_type=LimitType.TOTAL, period=LimitPeriod.MONTHLY,
                limit_amount=payload.total_monthly_limit,
            )
            db.add(limit)
        else:
            limit.limit_amount = payload.total_monthly_limit
            limit.is_active = True

    # Goal (keep current_amount unless explicitly provided)
    if payload.goal is not None:
        goal = (
            db.query(Goal)
            .filter(Goal.user_id == uid, func.lower(Goal.name).contains("reserva"))
            .order_by(Goal.created_at.asc())
            .first()
        )
        if goal is None:
            goal = Goal(user_id=uid, name=payload.goal.name, target_amount=payload.goal.target_amount,
                        current_amount=payload.goal.current_amount or Decimal("0"))
            db.add(goal)
        else:
            goal.name = payload.goal.name
            goal.target_amount = payload.goal.target_amount
            if payload.goal.current_amount is not None:
                goal.current_amount = payload.goal.current_amount
        goal.target_date = payload.goal.target_date
        goal.is_active = True
        report["goal_updated"] = True

    # Recurring rules (auto_create off: Open Finance approval queue is the
    # entry path; rules exist for due-date digest and divergence checks)
    existing_rules = (
        db.query(RecurringRule)
        .filter(RecurringRule.user_id == uid, RecurringRule.deleted_at.is_(None))
        .all()
    )
    for item in payload.recurring:
        if item.category_name:
            _resolve_category(db, uid, item.category_name)
        target = _normalize_text(item.description)
        rule = next((r for r in existing_rules if _normalize_text(r.description) == target), None)
        if rule is None:
            rule = next(
                (r for r in existing_rules
                 if target and (target in _normalize_text(r.description)
                                or _normalize_text(r.description) in target)),
                None,
            )
        account = _resolve_account(db, uid, item.account_name)
        if rule is None:
            rule = RecurringRule(user_id=uid, account_id=account.id, description=item.description)
            db.add(rule)
            existing_rules.append(rule)
        rule.account_id = account.id
        rule.type = TransactionType.INCOME if item.type == "income" else TransactionType.EXPENSE
        rule.amount = item.amount
        rule.description = item.description
        rule.merchant_name = item.description
        rule.category_name = item.category_name
        rule.payment_method = item.payment_method
        rule.frequency = item.frequency
        if item.last_generated_month:
            # Anchor for yearly rules: the projection fires a yearly rule
            # only in the month of its last generation (anniversary).
            rule.last_generated_month = item.last_generated_month
        rule.day_of_month = item.day_of_month
        rule.is_active = item.is_active
        rule.auto_create = False
        rule.source = "sheet_mirror"
        report["recurring_upserted"] += 1
    for pattern in payload.deactivate_recurring_patterns:
        needle = _normalize_text(pattern)
        for rule in existing_rules:
            if needle and needle in _normalize_text(rule.description) and rule.is_active:
                rule.is_active = False
                report["recurring_deactivated"] += 1

    # Category rules learned from the sheet
    for item in payload.category_rules:
        _resolve_category(db, uid, item.category_name)
        rule = (
            db.query(CategoryRule)
            .filter(CategoryRule.user_id == uid, func.lower(CategoryRule.pattern) == item.pattern.lower())
            .first()
        )
        if rule is None:
            rule = CategoryRule(user_id=uid, pattern=item.pattern[:120])
            db.add(rule)
        rule.match_field = "any"
        rule.action = "categorize"
        rule.category_name = item.category_name
        rule.is_active = True
        report["category_rules_upserted"] += 1

    # Transactions: upsert by external_id; multiset-skip rows already present
    # from another source so calibration never double-counts December.
    existing_txs = (
        db.query(Transaction)
        .filter(Transaction.user_id == uid, Transaction.deleted_at.is_(None))
        .all()
    )
    by_external = {tx.external_id: tx for tx in existing_txs if tx.external_id}
    present_counter: dict[tuple, int] = defaultdict(int)
    for tx in existing_txs:
        if tx.source == "sheet_mirror":
            continue
        month_key = tx.statement_month or tx.transaction_date.strftime("%Y-%m")
        present_counter[(_normalize_text(tx.description), str(Decimal(str(tx.amount)).quantize(Decimal("0.01"))), month_key)] += 1

    claimed_ids: set[UUID] = set()
    for item in payload.transactions:
        category = _resolve_category(db, uid, item.category_name) if item.category_name else None
        account = _resolve_account(db, uid, item.account_name)
        tx = by_external.get(item.external_id)
        if tx is None and item.statement_month:
            # Calibration rows imported earlier from the sheet carry no
            # external_id and may hold stale amounts. Claim the matching
            # row (description + statement month + installment) and update
            # it in place instead of double-counting December.
            candidates = [
                row for row in existing_txs
                if row.id not in claimed_ids
                and row.source in ("spreadsheet", "sheet_mirror")
                and row.statement_month == item.statement_month
                and _normalize_text(row.description) == _normalize_text(item.description)
                and (item.installment_number is None or row.installment_number in (None, item.installment_number))
            ]
            if candidates:
                tx = min(candidates, key=lambda row: abs(Decimal(str(row.amount)) - item.amount))
                tx.external_id = item.external_id
                tx.source = "sheet_mirror"
                by_external[item.external_id] = tx
        if tx is not None:
            claimed_ids.add(tx.id)
        if tx is None:
            month_key = item.statement_month or item.transaction_date.strftime("%Y-%m")
            present_key = (_normalize_text(item.description), str(item.amount.quantize(Decimal("0.01"))), month_key)
            if present_counter.get(present_key, 0) > 0:
                present_counter[present_key] -= 1
                report["transactions_skipped_already_present"] += 1
                continue
            tx = Transaction(
                user_id=uid, account_id=account.id, external_id=item.external_id,
                source="sheet_mirror", description=item.description, amount=item.amount,
                type=TransactionType(item.type), transaction_date=item.transaction_date,
            )
            db.add(tx)
            db.flush()
            by_external[item.external_id] = tx
            report["transactions_created"] += 1
        else:
            report["transactions_updated"] += 1
        tx.account_id = account.id
        tx.description = item.description
        tx.amount = item.amount
        tx.type = TransactionType(item.type)
        tx.transaction_date = item.transaction_date
        tx.original_purchase_date = item.original_purchase_date
        tx.statement_month = item.statement_month
        tx.payment_method = item.payment_method
        tx.installment_number = item.installment_number
        tx.installment_total = item.installment_total
        tx.is_reconciled = item.paid
        tx.tags = ["sheet_mirror", "paid" if item.paid else "previsto"]
        tx.origin_metadata = {"provider": "sheet_mirror", "source": payload.source,
                              "external_id": item.external_id, "paid": item.paid}
        if category is not None:
            db.query(TransactionCategory).filter(
                TransactionCategory.transaction_id == tx.id
            ).delete(synchronize_session=False)
            db.add(TransactionCategory(transaction_id=tx.id, category_id=category.id, percentage=Decimal("100")))

    if payload.dismiss_ai_suggestion_modules:
        for suggestion in (
            db.query(AISuggestion)
            .filter(AISuggestion.user_id == uid, AISuggestion.status == "pending",
                    AISuggestion.module.in_(payload.dismiss_ai_suggestion_modules))
            .all()
        ):
            suggestion.status = "dismissed"
            suggestion.resolved_at = datetime.utcnow()
            report["ai_suggestions_dismissed"] += 1

    for raw_id in payload.soft_delete_transaction_ids:
        tx = (
            db.query(Transaction)
            .filter(Transaction.id == parse_uuid(raw_id, "transaction_id"),
                    Transaction.user_id == uid, Transaction.deleted_at.is_(None))
            .first()
        )
        if tx is not None:
            tx.deleted_at = datetime.utcnow()
            report["transactions_soft_deleted"] += 1

    _audit(db, actor, entity_type="sheet_mirror", entity_id=None,
           action="sheet_mirror_sync", new_values=report, idempotency_key=idempotency_key)
    _record_operation(db, actor, key=idempotency_key, operation="sheet_mirror_sync",
                      payload_hash=payload_hash, result=report)
    db.commit()
    return report


# ---------------------------------------------------------------------------
# POST /agent/v1/open-finance/reconcile-apply — apply an approved
# reconciliation of the Open Finance queue.
#
# The user reviews a reconciliation prepared by the agent (already-posted,
# movement, genuinely new, estimate correction, ambiguous) and approves it
# in chat; this endpoint executes exactly those per-item decisions with
# category/statement-month overrides, audit and idempotency. Items not
# listed stay pending. It never pays or moves money: approve only posts the
# already-occurred bank transaction, reject only clears the queue row.
# Authorization matches the sheet mirror (mirror:write or full preset).
# ---------------------------------------------------------------------------


class ReconcileItem(BaseModel):
    pending_id: str = Field(min_length=1, max_length=64)
    action: str = Field(pattern=r"^(approve|reject|correct_estimate)$")
    reason: Optional[str] = Field(default=None, max_length=200)
    # Overrides applied on approve (defaults come from the pending row).
    category_name: Optional[str] = Field(default=None, max_length=100)
    statement_month: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    description: Optional[str] = Field(default=None, max_length=255)
    type: Optional[str] = Field(default=None, pattern=r"^(expense|income|transfer)$")
    amount: Optional[Decimal] = Field(default=None, gt=0)
    transaction_date: Optional[date] = None
    # correct_estimate: identify the existing mirrored transaction to mark
    # paid/confirmed instead of posting a duplicate.
    match_description: Optional[str] = Field(default=None, max_length=255)
    match_statement_month: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    match_amount: Optional[Decimal] = Field(default=None, gt=0)


class ReconcileApplyRequest(BaseModel):
    source: str = Field(default="of_reconciliation", max_length=60)
    items: list[ReconcileItem] = Field(min_length=1, max_length=500)


@router.post("/open-finance/reconcile-apply")
async def agent_open_finance_reconcile_apply(
    payload: ReconcileApplyRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    _require_mirror_scope(actor)
    ensure_agent_schema(db)
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key é obrigatório.")
    uid = actor.user_id
    payload_dict = payload.model_dump(mode="json")
    payload_hash = _payload_hash(payload_dict)
    replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
    if replay is not None:
        return replay

    ids = [parse_uuid(item.pending_id, "pending_id") for item in payload.items]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=400, detail="pending_id duplicado no payload.")
    rows = {
        row.id: row
        for row in db.query(OFPendingTransaction)
        .filter(OFPendingTransaction.user_id == uid, OFPendingTransaction.id.in_(ids))
        .all()
    }
    missing = [str(pid) for pid in ids if pid not in rows]
    if missing:
        raise HTTPException(status_code=404, detail=f"Pendências não encontradas: {missing}")

    report: dict[str, Any] = {
        "source": payload.source,
        "approved_created": 0,
        "approved_already_present": 0,
        "rejected": 0,
        "estimates_corrected": 0,
        "already_resolved": 0,
        "results": [],
    }
    now = datetime.utcnow()
    report_created_ids: set[UUID] = set()

    for item in payload.items:
        pending = rows[parse_uuid(item.pending_id, "pending_id")]
        if pending.status != "pending":
            # Idempotent per item even under a fresh idempotency key.
            report["already_resolved"] += 1
            report["results"].append(
                {"pending_id": str(pending.id), "action": item.action,
                 "status": pending.status, "outcome": "already_resolved"}
            )
            continue

        meta = dict(pending.origin_metadata or {})
        meta["reconciliation"] = {
            "source": payload.source, "action": item.action,
            "reason": item.reason, "applied_at": now.isoformat() + "Z",
            "actor_type": actor.actor_type,
        }
        pending.origin_metadata = meta
        pending.reviewed_at = now

        if item.action == "reject":
            pending.status = "rejected"
            report["rejected"] += 1
            report["results"].append(
                {"pending_id": str(pending.id), "action": item.action,
                 "status": "rejected", "outcome": "rejected"}
            )
            continue

        if item.action == "correct_estimate":
            target_amount = item.match_amount or Decimal(str(pending.amount))
            candidates = [
                tx for tx in db.query(Transaction)
                .filter(Transaction.user_id == uid, Transaction.deleted_at.is_(None))
                .all()
                if Decimal(str(tx.amount)) == target_amount
                and (item.match_statement_month is None
                     or tx.statement_month == item.match_statement_month)
                and (item.match_description is None
                     or _normalize_text(tx.description) == _normalize_text(item.match_description))
            ]
            if len(candidates) != 1:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"correct_estimate sem match único para {pending.id}: "
                        f"{len(candidates)} candidatos."
                    ),
                )
            matched = candidates[0]
            matched.is_reconciled = True
            tags = [t for t in (matched.tags or []) if t != "previsto"]
            if "paid" not in tags:
                tags.append("paid")
            matched.tags = tags
            pending.status = "approved"
            pending.approved_transaction_id = matched.id
            report["estimates_corrected"] += 1
            report["results"].append(
                {"pending_id": str(pending.id), "action": item.action,
                 "status": "approved", "outcome": "estimate_corrected",
                 "transaction_id": str(matched.id)}
            )
            continue

        # approve: post the already-occurred transaction with overrides.
        # The (user_id, external_id, source) unique index also covers
        # soft-deleted rows, and distinct pendings can share an external_id
        # (e.g. repeated yield credits). An active pre-existing duplicate
        # means already posted; a soft-deleted or same-batch duplicate must
        # not block posting this item, so it is created without external_id
        # (the pending row keeps the bank-side id for audit).
        dup = (
            db.query(Transaction)
            .filter(
                Transaction.user_id == uid,
                Transaction.deleted_at.is_(None),
                Transaction.dedup_hash == pending.dedup_hash,
            )
            .first()
        )
        external_conflict = False
        if pending.external_id:
            ext_dup = (
                db.query(Transaction)
                .filter(
                    Transaction.user_id == uid,
                    Transaction.external_id == pending.external_id,
                    Transaction.source == "open_finance",
                )
                .first()
            )
            if ext_dup is not None:
                if dup is None and ext_dup.deleted_at is None \
                        and ext_dup.id not in report_created_ids:
                    dup = ext_dup
                else:
                    external_conflict = True
        if dup is not None:
            pending.status = "approved"
            pending.approved_transaction_id = dup.id
            report["approved_already_present"] += 1
            report["results"].append(
                {"pending_id": str(pending.id), "action": item.action,
                 "status": "approved", "outcome": "already_present",
                 "transaction_id": str(dup.id)}
            )
            continue

        tx_type = TransactionType(item.type) if item.type else pending.type
        tx_amount = item.amount or Decimal(str(pending.amount))
        tx = Transaction(
            id=uuid4(),
            user_id=uid,
            account_id=pending.mony_account_id,
            type=tx_type,
            amount=tx_amount,
            currency=pending.currency or "BRL",
            description=(item.description or pending.description)[:255],
            merchant_name=pending.merchant_name,
            transaction_date=item.transaction_date or pending.transaction_date,
            statement_month=item.statement_month or pending.statement_month,
            payment_method=pending.payment_method,
            installment_number=pending.installment_number,
            installment_total=pending.installment_total,
            is_reconciled=True,
            source="open_finance",
            external_id=None if external_conflict else pending.external_id,
            dedup_hash=pending.dedup_hash,
            user_edited=False,
            tags=["open_finance", "reconciled", "paid"],
            origin_metadata={**(pending.origin_metadata or {}),
                             "reconciliation_source": payload.source},
        )
        db.add(tx)
        db.flush()

        acct = db.query(Account).filter(Account.id == pending.mony_account_id).first()
        if acct is not None:
            from routes.open_finance_pluggy import is_pluggy_anchored_account

            if not is_pluggy_anchored_account(db, uid, acct.id):
                # Anchored (Pluggy) accounts take their balance from the
                # bank at every sync; a ledger delta here double-counts.
                delta = tx_amount if tx_type == TransactionType.INCOME else -tx_amount
                if tx_type == TransactionType.TRANSFER:
                    delta = Decimal("0")
                acct.balance = Decimal(str(acct.balance or 0)) + delta

        category = _resolve_category(
            db, uid, item.category_name or pending.suggested_category_name or "Outros"
        )
        db.add(TransactionCategory(
            transaction_id=tx.id, category_id=category.id, percentage=Decimal("100")
        ))
        pending.status = "approved"
        pending.approved_transaction_id = tx.id
        report_created_ids.add(tx.id)
        report["approved_created"] += 1
        report["results"].append(
            {"pending_id": str(pending.id), "action": item.action,
             "status": "approved", "outcome": "created",
             "transaction_id": str(tx.id)}
        )

    db.flush()
    remaining = (
        db.query(OFPendingTransaction)
        .filter(OFPendingTransaction.user_id == uid,
                OFPendingTransaction.status == "pending")
        .all()
    )
    report["remaining_pending"] = [
        {"id": str(r.id), "description": r.description, "amount": _money(r.amount),
         "transaction_date": r.transaction_date.isoformat() if r.transaction_date else None}
        for r in remaining
    ]
    _audit(db, actor, entity_type="open_finance", entity_id=None,
           action="open_finance_reconcile_apply",
           new_values={k: v for k, v in report.items() if k != "results"},
           idempotency_key=idempotency_key)
    _record_operation(db, actor, key=idempotency_key,
                      operation="open_finance_reconcile_apply",
                      payload_hash=payload_hash, result=report)
    db.commit()
    return report


# ---------------------------------------------------------------------------
# POST /agent/v1/open-finance/sync — agent-triggered Pluggy sync
#
# Webhook/cron are the automatic paths, but when they silently stop the
# agent needs a legitimate way to pull now. New transactions only enter
# the approval queue; nothing is posted or paid.
# ---------------------------------------------------------------------------


class OpenFinanceSyncRequest(BaseModel):
    lookback_days: int = Field(default=45, ge=1, le=120)


@router.post("/open-finance/sync")
async def agent_open_finance_sync(
    payload: OpenFinanceSyncRequest,
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    _require_mirror_scope(actor)
    ensure_agent_schema(db)
    if not is_pluggy_configured():
        raise HTTPException(status_code=503, detail="Pluggy não configurado no servidor.")
    from routes.open_finance_pluggy import _ensure_mony_account, _record_sync_error, _sync_pluggy_account_txs

    uid = actor.user_id
    linked_rows = (
        db.query(OFLinkedAccount)
        .filter(OFLinkedAccount.user_id == uid, OFLinkedAccount.provider == "pluggy",
                OFLinkedAccount.is_active.is_(True))
        .all()
    )
    since = date.today() - timedelta(days=payload.lookback_days)
    report: dict[str, Any] = {
        "accounts_found": len(linked_rows), "accounts_synced": 0,
        "new_pending_transactions": 0, "skipped_dedup": 0, "reconciled": 0,
        "errors": [],
    }
    for linked in linked_rows:
        mony_acct = _ensure_mony_account(db, linked)
        try:
            stats = await _sync_pluggy_account_txs(
                db, uid=uid, linked=linked, mony_account=mony_acct,
                pluggy_account_id=linked.external_account_id,
                is_credit_card=(linked.account_type == AccountType.CREDIT_CARD.value),
                from_date=since,
            )
            db.commit()
            report["accounts_synced"] += 1
            report["new_pending_transactions"] += stats["inserted"]
            report["skipped_dedup"] += stats["skipped_dedup"]
            report["reconciled"] += stats["reconciled"]
        except Exception as exc:  # noqa: BLE001
            _record_sync_error(db, linked.id, exc)
            report["errors"].append(f"linked:{linked.id}:{type(exc).__name__}: {str(exc)[:300]}")
    # Investments ride along with the transaction sync (same contract as
    # the webhook/cron paths): best-effort and savepoint-isolated inside
    # auto_sync_investments, so it can never fail this sync. This is also
    # what populates fixed-income principal (proventos) for the user.
    from services.investments_sync import auto_sync_investments

    inv_result = await auto_sync_investments(db, uid, trigger="agent")
    report["investments_status"] = inv_result.get("status")
    report["investments_positions_synced"] = inv_result.get("positions_synced", 0)
    report["investments_positions_created"] = inv_result.get("positions_created", 0)

    job = OFSyncJob(
        user_id=uid, status="completed" if not report["errors"] else "failed",
        trigger="agent", accounts_queued=len(linked_rows),
        accounts_processed=report["accounts_synced"],
        transactions_inserted=report["new_pending_transactions"],
        transactions_skipped=report["skipped_dedup"] + report["reconciled"],
        error_message="; ".join(report["errors"])[:1000] or None,
        started_at=datetime.utcnow(), finished_at=datetime.utcnow(),
    )
    db.add(job)
    _audit(db, actor, entity_type="open_finance", entity_id=None,
           action="open_finance_agent_sync", new_values=report)
    db.commit()
    return report


# ---------------------------------------------------------------------------
# POST /agent/v1/open-finance/backfill-bills — re-fetch card transactions
# over a long window so stored pendings/transactions gain their provider
# billId, and sync the bills (GET /bills) + purchase windows the
# display-month resolver trusts. Idempotent by construction (dedup,
# upserts and metadata enrichment only); nothing is posted or paid.
# ---------------------------------------------------------------------------


class OpenFinanceBackfillBillsRequest(BaseModel):
    from_date: Optional[date] = None


@router.post("/open-finance/backfill-bills")
async def agent_open_finance_backfill_bills(
    payload: OpenFinanceBackfillBillsRequest,
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    _require_mirror_scope(actor)
    ensure_agent_schema(db)
    if not is_pluggy_configured():
        raise HTTPException(status_code=503, detail="Pluggy não configurado no servidor.")
    from routes.open_finance_pluggy import _ensure_mony_account, _record_sync_error, _sync_pluggy_account_txs

    uid = actor.user_id
    start = payload.from_date or date(2026, 10, 1)
    linked_rows = (
        db.query(OFLinkedAccount)
        .filter(OFLinkedAccount.user_id == uid, OFLinkedAccount.provider == "pluggy",
                OFLinkedAccount.is_active.is_(True),
                OFLinkedAccount.account_type == AccountType.CREDIT_CARD.value)
        .all()
    )
    report: dict[str, Any] = {
        "from_date": start.isoformat(),
        "accounts_found": len(linked_rows),
        "accounts": [],
        "errors": [],
    }
    for linked in linked_rows:
        mony_acct = _ensure_mony_account(db, linked)
        try:
            stats = await _sync_pluggy_account_txs(
                db, uid=uid, linked=linked, mony_account=mony_acct,
                pluggy_account_id=linked.external_account_id,
                is_credit_card=True,
                from_date=start,
            )
            db.commit()
            bills = (
                db.query(OFCardBill)
                .filter(OFCardBill.linked_account_id == linked.id)
                .order_by(OFCardBill.due_date.asc())
                .all()
            )
            report["accounts"].append({
                "account_name": mony_acct.name,
                "inserted": stats["inserted"],
                "skipped_dedup": stats["skipped_dedup"],
                "reconciled": stats["reconciled"],
                "bills_synced": stats.get("bills_synced", 0),
                "bill_ids_enriched": stats.get("bill_ids_enriched", 0),
                "bills": [
                    {
                        "external_bill_id": b.external_bill_id,
                        "due_date": b.due_date.isoformat() if b.due_date else None,
                        "total_amount": _money(b.total_amount) if b.total_amount is not None else None,
                        "window_start": b.window_start.isoformat() if b.window_start else None,
                        "window_end": b.window_end.isoformat() if b.window_end else None,
                    }
                    for b in bills
                ],
            })
        except Exception as exc:  # noqa: BLE001
            _record_sync_error(db, linked.id, exc)
            report["errors"].append(f"linked:{linked.id}:{type(exc).__name__}: {str(exc)[:300]}")
    _audit(db, actor, entity_type="open_finance", entity_id=None,
           action="open_finance_backfill_bills",
           new_values={"from_date": report["from_date"],
                       "accounts_found": report["accounts_found"],
                       "errors": report["errors"]})
    db.commit()
    return report


# ---------------------------------------------------------------------------
# Transaction category correction + category housekeeping (2026-12-29)
#
# The reconcile-apply approve path resolves category names through
# _resolve_category, which CREATES the category when the name is unknown —
# that is how classifier suggestions ("Alimentação", "Lazer") became real
# categories on 2026-12-29. The endpoints below are the corrective
# counterpart: they only ever reference categories that already exist,
# never create one, and refuse to remove a category that is still in use.
# ---------------------------------------------------------------------------


def _find_existing_category(db: Session, uid: UUID, name: str) -> Optional[Category]:
    """Normalized-name lookup among the user's live categories. Never creates."""
    target = _normalize_text(name)
    for cat in (
        db.query(Category)
        .filter(Category.user_id == uid, Category.deleted_at.is_(None))
        .all()
    ):
        if _normalize_text(cat.name) == target:
            return cat
    return None


@router.get("/categories")
async def agent_categories(
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    require_scope(actor, "finance:read")
    ensure_agent_schema(db)
    uid = actor.user_id
    counts: dict[UUID, int] = {}
    for (cid,) in (
        db.query(TransactionCategory.category_id)
        .join(Transaction, Transaction.id == TransactionCategory.transaction_id)
        .filter(Transaction.user_id == uid, Transaction.deleted_at.is_(None))
        .all()
    ):
        counts[cid] = counts.get(cid, 0) + 1
    categories = (
        db.query(Category)
        .filter(Category.user_id == uid, Category.deleted_at.is_(None))
        .order_by(Category.created_at.asc())
        .all()
    )
    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "categories": [
            {
                "id": str(c.id),
                "name": c.name,
                "slug": c.slug,
                "is_system": bool(c.is_system),
                "created_at": _iso(c.created_at),
                "transaction_count": counts.get(c.id, 0),
            }
            for c in categories
        ],
    }


class TxCategoryUpdateItem(BaseModel):
    transaction_id: str
    category_name: str = Field(min_length=1, max_length=100)


class TxCategoryUpdateRequest(BaseModel):
    source: str = Field(default="agent_tx_category_update", max_length=60)
    reason: Optional[str] = Field(default=None, max_length=300)
    items: list[TxCategoryUpdateItem] = Field(min_length=1, max_length=50)


@router.post("/transactions/update-category")
async def agent_update_transaction_category(
    payload: TxCategoryUpdateRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    _require_mirror_scope(actor)
    ensure_agent_schema(db)
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key é obrigatório.")
    uid = actor.user_id
    payload_dict = payload.model_dump(mode="json")
    payload_hash = _payload_hash(payload_dict)
    replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
    if replay is not None:
        return replay

    # Validate everything before touching anything: the batch is atomic.
    tx_ids = [parse_uuid(item.transaction_id, "transaction_id") for item in payload.items]
    if len(set(tx_ids)) != len(tx_ids):
        raise HTTPException(status_code=400, detail="transaction_id duplicado no payload.")
    resolved: list[tuple[Transaction, Category]] = []
    for item, tx_id in zip(payload.items, tx_ids):
        tx = (
            db.query(Transaction)
            .filter(Transaction.id == tx_id, Transaction.user_id == uid,
                    Transaction.deleted_at.is_(None))
            .first()
        )
        if tx is None:
            raise HTTPException(status_code=404, detail=f"Transação não encontrada: {item.transaction_id}")
        cat = _find_existing_category(db, uid, item.category_name)
        if cat is None:
            raise HTTPException(
                status_code=404,
                detail=f"Categoria inexistente (nenhuma categoria é criada por este endpoint): {item.category_name}",
            )
        resolved.append((tx, cat))

    cat_names = {
        c.id: c.name
        for c in db.query(Category).filter(Category.user_id == uid).all()
    }
    report: dict[str, Any] = {
        "source": payload.source,
        "reason": payload.reason,
        "updated": 0,
        "already_in_category": 0,
        "results": [],
    }
    for tx, cat in resolved:
        links = (
            db.query(TransactionCategory)
            .filter(TransactionCategory.transaction_id == tx.id)
            .all()
        )
        before = [cat_names.get(link.category_id) for link in links]
        if [link.category_id for link in links] == [cat.id]:
            outcome = "already_in_category"
            report["already_in_category"] += 1
        else:
            db.query(TransactionCategory).filter(
                TransactionCategory.transaction_id == tx.id
            ).delete(synchronize_session=False)
            db.add(TransactionCategory(
                transaction_id=tx.id, category_id=cat.id, percentage=Decimal("100")
            ))
            outcome = "updated"
            report["updated"] += 1
        result = {
            "transaction_id": str(tx.id),
            "description": tx.description,
            "category_before": before,
            "category_after": cat.name,
            "outcome": outcome,
        }
        report["results"].append(result)
        _audit(db, actor, entity_type="transaction", entity_id=tx.id,
               action="transaction_update_category", new_values=result,
               idempotency_key=idempotency_key)
    _record_operation(db, actor, key=idempotency_key,
                      operation="transaction_update_category",
                      payload_hash=payload_hash, result=report)
    db.commit()
    return report


class CategoryRemoveRequest(BaseModel):
    category_id: Optional[str] = None
    category_name: Optional[str] = Field(default=None, max_length=100)
    reason: Optional[str] = Field(default=None, max_length=300)


@router.post("/categories/remove")
async def agent_remove_category(
    payload: CategoryRemoveRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    actor: AgentActor = Depends(get_agent_actor),
    db: Session = Depends(get_db),
):
    _require_mirror_scope(actor)
    ensure_agent_schema(db)
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key é obrigatório.")
    uid = actor.user_id
    payload_dict = payload.model_dump(mode="json")
    payload_hash = _payload_hash(payload_dict)
    replay = _idempotent_replay(db, actor, idempotency_key, payload_hash)
    if replay is not None:
        return replay

    if not payload.category_id and not payload.category_name:
        raise HTTPException(status_code=400, detail="Informe category_id ou category_name.")
    category: Optional[Category] = None
    if payload.category_id:
        cid = parse_uuid(payload.category_id, "category_id")
        category = (
            db.query(Category)
            .filter(Category.id == cid, Category.user_id == uid)
            .first()
        )
    else:
        target = _normalize_text(payload.category_name or "")
        for cat in db.query(Category).filter(Category.user_id == uid).all():
            if _normalize_text(cat.name) == target:
                category = cat
                break
    if category is None:
        raise HTTPException(status_code=404, detail="Categoria não encontrada.")

    base = {
        "category": {
            "id": str(category.id), "name": category.name,
            "created_at": _iso(category.created_at),
            "is_system": bool(category.is_system),
        },
        "reason": payload.reason,
    }
    if category.deleted_at is not None:
        report = {**base, "outcome": "already_removed"}
        _record_operation(db, actor, key=idempotency_key, operation="category_remove",
                          payload_hash=payload_hash, result=report)
        db.commit()
        return report

    if category.is_system:
        raise HTTPException(status_code=409, detail="Categoria de sistema não pode ser removida.")
    active_links = (
        db.query(TransactionCategory)
        .join(Transaction, Transaction.id == TransactionCategory.transaction_id)
        .filter(TransactionCategory.category_id == category.id,
                Transaction.deleted_at.is_(None))
        .count()
    )
    if active_links:
        raise HTTPException(
            status_code=409,
            detail=f"Categoria ainda tem {active_links} transação(ões) ativa(s); nada removido.",
        )
    limits = (
        db.query(SpendingLimit)
        .filter(SpendingLimit.user_id == uid, SpendingLimit.category_id == category.id)
        .count()
    )
    if limits:
        raise HTTPException(status_code=409, detail="Categoria é usada por limite(s) de gastos; nada removido.")
    children = (
        db.query(Category)
        .filter(Category.user_id == uid, Category.parent_id == category.id,
                Category.deleted_at.is_(None))
        .count()
    )
    if children:
        raise HTTPException(status_code=409, detail="Categoria tem subcategorias ativas; nada removido.")
    budgets = [
        b for b in db.query(Budget).filter(Budget.user_id == uid).all()
        if _normalize_text(b.category) == _normalize_text(category.name)
    ]
    if budgets:
        raise HTTPException(status_code=409, detail="Categoria é usada por orçamento(s); nada removido.")

    category.deleted_at = datetime.utcnow()
    report = {**base, "outcome": "removed"}
    _audit(db, actor, entity_type="category", entity_id=category.id,
           action="category_remove", new_values=report, idempotency_key=idempotency_key)
    _record_operation(db, actor, key=idempotency_key, operation="category_remove",
                      payload_hash=payload_hash, result=report)
    db.commit()
    return report
