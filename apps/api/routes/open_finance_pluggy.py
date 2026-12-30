"""
Pluggy Real Open Finance routes for Mony API.

Endpoints:
  GET  /open-finance/pluggy/status               — check live vs sandbox mode & dedup status
  POST /open-finance/pluggy/connect-token        — generate Pluggy Connect Widget token
  POST /open-finance/pluggy/items                — link/reconnect a Pluggy item + full 3-layer dedup sync
  POST /open-finance/pluggy/sync/{linked_id}     — re-sync a Pluggy-linked account with 3-layer dedup
  POST /open-finance/pluggy/webhook              — receive real-time Pluggy push webhooks
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
import asyncio
import calendar
import hashlib
import hmac
import json
import logging
import os
import re
import time
from typing import Any, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database.base import get_db
from database.models import (
    Account,
    AccountType,
    ConsentStatus,
    CreditCard,
    LinkedAccountSyncStatus,
    OFCardBill,
    OFConsent,
    OFInstitution,
    OFLinkedAccount,
    Notification,
    NotificationType,
    OFPendingTransaction,
    OFSyncJob,
    SyncJobStatus,
    Transaction,
    TransactionSource,
    TransactionType,
)
from routes.categories import ensure_default_categories
from routes.transactions import _balance_delta, _resolve_category, _set_transaction_category
from services.ai_analyzer import _classify_category, _detect_payment_method, _extract_installment
from services.dedup_engine import (
    assign_batch_dedup_hashes,
    check_3layer_dedup,
    compute_account_fingerprint,
)
from services.pluggy_client import (
    create_connect_token,
    fetch_pluggy_accounts,
    fetch_pluggy_bills,
    fetch_pluggy_connectors,
    fetch_pluggy_item,
    fetch_pluggy_transactions,
    is_pluggy_configured,
    normalize_pluggy_balance,
)
from services.ai_review_engine import run_proactive_review
from services.investments_sync import auto_sync_investments
from services.recurrence_detector import detect_and_register_recurrences
from services.rules_engine import (
    detect_and_link_paired_transfers,
    is_internal_transfer_text,
    load_active_rules,
    match_user_rule,
)
from utils.auth import get_current_user_from_header
from utils.display_month import ensure_card_bills_schema
from utils.uuid_utils import parse_uuid

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/open-finance/pluggy", tags=["open-finance-pluggy"])


class ConnectTokenRequest(BaseModel):
    item_id: Optional[str] = None


class RegisterPluggyItemRequest(BaseModel):
    item_id: str = Field(min_length=3, max_length=200)
    institution_name: Optional[str] = None
    lookback_days: int = Field(default=90, ge=1, le=365)


def _map_pluggy_account_type(p_type: str, subtype: Optional[str]) -> AccountType:
    st = (subtype or "").upper()
    pt = (p_type or "").upper()
    if pt == "CREDIT" or "CREDIT" in st:
        return AccountType.CREDIT_CARD
    if "SAVINGS" in st:
        return AccountType.SAVINGS
    if "INVEST" in pt or "INVEST" in st:
        return AccountType.INVESTMENT
    return AccountType.CHECKING


def _map_pluggy_payment_method(raw_tx: dict[str, Any], is_credit_card: bool) -> str:
    pd = raw_tx.get("paymentData") or {}
    pm = str(pd.get("paymentMethod") or "").upper()
    if "PIX" in pm:
        return "pix"
    if "BOLETO" in pm:
        return "boleto"
    if "CREDIT" in pm or is_credit_card:
        return "credit_card"
    if "DEBIT" in pm:
        return "debit_card"
    if "TED" in pm or "DOC" in pm or "TRANSFER" in pm:
        return "bank_transfer"
    return _detect_payment_method(str(raw_tx.get("description") or ""), "credit_card" if is_credit_card else "other")


def _parse_pluggy_tx(raw_tx: dict[str, Any], is_credit_card: bool) -> Optional[dict[str, Any]]:
    raw_amt = raw_tx.get("amount")
    if raw_amt is None:
        return None
    amt_float = float(raw_amt)
    if amt_float == 0:
        return None

    tx_type_raw = str(raw_tx.get("type") or "").upper()
    if is_credit_card:
        # On credit card accounts, positive or DEBIT charges are expenses, negative refunds are refunds
        tx_type = TransactionType.REFUND if (tx_type_raw == "CREDIT" and amt_float > 0) else TransactionType.EXPENSE
    else:
        tx_type = TransactionType.INCOME if (tx_type_raw == "CREDIT" or amt_float > 0) else TransactionType.EXPENSE

    date_raw = str(raw_tx.get("date") or "")[:10]
    try:
        tx_date = date.fromisoformat(date_raw)
    except ValueError:
        tx_date = date.today()

    desc = str(raw_tx.get("description") or "Transação Open Finance").strip()[:255]
    cc_meta = raw_tx.get("creditCardMetadata") or {}
    inst_num = cc_meta.get("installmentNumber")
    inst_tot = cc_meta.get("totalInstallments")
    if not inst_num:
        inst_num, inst_tot, _ = _extract_installment(desc)

    stmt_month = None
    bill_id = cc_meta.get("billId")
    if bill_id and re.match(r"^\d{4}-\d{2}$", str(bill_id)):
        stmt_month = str(bill_id)
    else:
        stmt_month = tx_date.strftime("%Y-%m")
    # The real provider bill id is a UUID on Open Finance connectors
    # (only the sandbox uses "YYYY-MM"). Persist it verbatim: it is the
    # bank's own assignment of this purchase to an invoice, and the
    # display-month resolver trusts it over any closing-day profile.
    bill_id_str = str(bill_id) if bill_id else None

    merchant = None
    m_obj = raw_tx.get("merchant")
    if isinstance(m_obj, dict):
        merchant = m_obj.get("name") or m_obj.get("businessName")
    if not merchant:
        merchant = desc[:120]

    return {
        "external_id": str(raw_tx.get("id") or ""),
        "type": tx_type,
        "amount": Decimal(f"{abs(amt_float):.2f}"),
        "currency": raw_tx.get("currencyCode") or "BRL",
        "description": desc,
        "merchant_name": str(merchant)[:255] if merchant else None,
        "transaction_date": tx_date,
        "statement_month": stmt_month,
        "bill_id": bill_id_str,
        "payment_method": _map_pluggy_payment_method(raw_tx, is_credit_card),
        "installment_number": int(inst_num) if inst_num else None,
        "installment_total": int(inst_tot) if inst_tot else None,
    }


def _get_or_create_institution(db: Session, connector_id: str, name: str, logo_url: Optional[str]) -> OFInstitution:
    ext_id = f"pluggy-{connector_id}"
    inst = db.query(OFInstitution).filter(OFInstitution.external_id == ext_id).first()
    if inst:
        return inst
    inst = OFInstitution(
        external_id=ext_id,
        name=name[:200],
        logo_url=logo_url,
        authorization_server_url="https://connect.pluggy.ai",
        token_endpoint="https://api.pluggy.ai/auth",
        accounts_endpoint="https://api.pluggy.ai/accounts",
        is_sandbox=not is_pluggy_configured(),
        is_active=True,
    )
    db.add(inst)
    db.flush()
    return inst


def _ensure_mony_account(db: Session, linked: OFLinkedAccount) -> Account:
    """Return the Mony account for a linked OF account, recreating it if gone.

    Root cause of the Nov/Dec stall: linked rows pointed at a Mony account
    that had been deleted, so cron/webhook silently skipped every sync.
    """
    if linked.mony_account_id:
        acct = db.query(Account).filter(Account.id == linked.mony_account_id).first()
        if acct:
            if acct.deleted_at is not None:
                acct.deleted_at = None  # restore the exact account the link points at
                db.commit()
                logger.warning("OF linked %s restored deleted Mony account %s", linked.id, acct.id)
            return acct
    type_map = {
        "checking": AccountType.CHECKING,
        "savings": AccountType.SAVINGS,
        "credit_card": AccountType.CREDIT_CARD,
    }
    acct_type = type_map.get(linked.account_type or "", AccountType.CHECKING)
    label = {"checking": "Conta corrente", "savings": "Poupança", "credit_card": "Cartão"}.get(
        linked.account_type or "", "Conta"
    )
    inst = db.query(OFInstitution).filter(OFInstitution.id == linked.institution_id).first()
    name = f"{inst.name if inst else 'Open Finance'} {label}"
    if linked.account_number_last4:
        name += f" ••••{linked.account_number_last4}"
    acct = (
        db.query(Account)
        .filter(Account.user_id == linked.user_id, Account.name == name)
        .first()
    )
    if acct is not None and acct.deleted_at is not None:
        acct.deleted_at = None  # restore instead of violating uq_accounts_user_name
    if acct is None:
        acct = Account(user_id=linked.user_id, name=name, type=acct_type, balance=Decimal("0"),
                       currency="BRL", is_default=False)
        db.add(acct)
        db.flush()
    linked.mony_account_id = acct.id
    db.commit()
    logger.warning("OF linked %s relinked to Mony account %s (%s)", linked.id, acct.id, name)
    return acct

def is_pluggy_anchored_account(db: Session, user_id: UUID, account_id: Optional[UUID]) -> bool:
    """True when an Account's balance is owned by the Pluggy anchor.

    Balances of Pluggy-linked accounts are refreshed from the bank's own
    reported balance on every sync (see ``_refresh_mony_account_balance``),
    so posting a transaction must NOT also apply a ledger delta to them —
    the bank balance already includes the transaction, and applying the
    delta double-counts it (this drift is what drove a Sofisa checking
    account to an artificial -R$ 6.646,19).
    """
    if account_id is None:
        return False
    return (
        db.query(OFLinkedAccount.id)
        .filter(
            OFLinkedAccount.user_id == user_id,
            OFLinkedAccount.mony_account_id == account_id,
            OFLinkedAccount.provider == "pluggy",
            OFLinkedAccount.is_active.is_(True),
        )
        .first()
        is not None
    )


async def _refresh_mony_account_balance(
    db: Session,
    *,
    linked: OFLinkedAccount,
    mony_account: Account,
    pluggy_account_id: str,
) -> bool:
    """Re-anchor a Pluggy-linked account's balance to the bank-reported one.

    Best-effort: any Pluggy failure leaves the stored balance untouched.
    Accounts the user edited manually (``user_edited``) are never
    overwritten — same convention as the item-connect flow.
    """
    if getattr(mony_account, "user_edited", False):
        return False
    item_id = linked.external_item_id
    if not item_id:
        return False
    try:
        pluggy_accounts = await fetch_pluggy_accounts(item_id)
    except Exception as exc:  # noqa: BLE001 — balance refresh must not break tx sync
        logger.warning("Pluggy balance fetch failed for item %s: %s", str(item_id)[-6:], exc)
        return False
    match = next(
        (a for a in pluggy_accounts if str(a.get("id")) == str(pluggy_account_id)),
        None,
    )
    if match is None:
        return False
    normalized = normalize_pluggy_balance(mony_account.type, match.get("balance"))
    mony_account.balance = normalized
    meta = dict(mony_account.origin_metadata or {})
    try:
        meta["official_balance_raw"] = float(match.get("balance") or 0)
    except (TypeError, ValueError):
        meta["official_balance_raw"] = None
    meta["official_balance"] = float(normalized)
    meta["provider"] = "pluggy"
    meta["pluggy_account_id"] = str(pluggy_account_id)
    meta["synced_at"] = datetime.utcnow().isoformat()
    mony_account.origin_metadata = meta
    return True


def _parse_bill_date(raw: Any) -> Optional[date]:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


def _parse_bill_amount(raw: Any) -> Optional[Decimal]:
    if raw is None:
        return None
    try:
        return Decimal(f"{float(raw):.2f}")
    except (TypeError, ValueError):
        return None


async def _sync_pluggy_card_bills(
    db: Session,
    *,
    linked: OFLinkedAccount,
    mony_account: Account,
    pluggy_account_id: str,
    parsed: list[dict[str, Any]],
) -> int:
    """Upsert the account's card bills (Pluggy GET /bills) and their
    purchase windows.

    Windows come from THIS raw fetch's billId tags — deliberately not
    from stored Mony rows — so purchases the dedup engine skipped
    (already mirrored from the spreadsheet, already rejected, …) still
    evidence which bill the bank put them on. Windows only ever expand.
    Bills seen only through transaction tags (the provider's /bills
    lists only ISSUED bills, so the current — possibly still open —
    bill is missing there) get their due date INFERRED: card bills are
    monthly, so an unlisted bill whose purchase window starts right
    after a known bill's window closed is due one month after that
    bill. When /bills later reports the real bill, the upsert above
    overwrites the inference with the bank's data (same external id).
    """
    raw_bills = await fetch_pluggy_bills(pluggy_account_id)

    tag_dates: dict[str, list[date]] = {}
    for item in parsed:
        bid = item.get("bill_id")
        if bid:
            tag_dates.setdefault(str(bid), []).append(item["transaction_date"])

    existing = {
        b.external_bill_id: b
        for b in db.query(OFCardBill)
        .filter(OFCardBill.linked_account_id == linked.id)
        .all()
    }

    def _apply_window(row: OFCardBill, bid: str) -> None:
        dates = tag_dates.get(bid)
        if not dates:
            return
        lo, hi = min(dates), max(dates)
        if row.window_start is None or lo < row.window_start:
            row.window_start = lo
        if row.window_end is None or hi > row.window_end:
            row.window_end = hi

    seen: set[str] = set()
    for raw in raw_bills:
        bid = str(raw.get("id") or "")
        if not bid:
            continue
        seen.add(bid)
        row = existing.get(bid)
        if row is None:
            row = OFCardBill(
                id=uuid4(),
                user_id=linked.user_id,
                linked_account_id=linked.id,
                mony_account_id=mony_account.id,
                external_bill_id=bid,
            )
            db.add(row)
            existing[bid] = row
        due = _parse_bill_date(raw.get("dueDate"))
        if due is not None:
            row.due_date = due
        total = _parse_bill_amount(raw.get("totalAmount"))
        if total is not None:
            row.total_amount = total
        minimum = _parse_bill_amount(raw.get("minimumPaymentAmount"))
        if minimum is not None:
            row.minimum_payment_amount = minimum
        _apply_window(row, bid)

    for bid in tag_dates:
        if bid in seen:
            continue
        row = existing.get(bid)
        if row is None:
            row = OFCardBill(
                id=uuid4(),
                user_id=linked.user_id,
                linked_account_id=linked.id,
                mony_account_id=mony_account.id,
                external_bill_id=bid,
            )
            db.add(row)
            existing[bid] = row
        _apply_window(row, bid)

    known = [
        (r.window_start, r.window_end, r.due_date)
        for r in existing.values()
        if r.due_date is not None and r.window_start is not None and r.window_end is not None
    ]
    unknown_rows = [
        r
        for r in existing.values()
        if r.due_date is None and r.window_start is not None and r.window_end is not None
    ]
    if known and unknown_rows:
        dues = _infer_open_bill_dues(
            known, [(r.window_start, r.window_end) for r in unknown_rows]
        )
        for row, due in zip(unknown_rows, dues):
            if due is not None:
                row.due_date = due

    db.flush()
    return len(existing)


def _add_one_month(d: date) -> date:
    year = d.year + (1 if d.month == 12 else 0)
    month = 1 if d.month == 12 else d.month + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _infer_open_bill_dues(
    known: list[tuple[date, date, date]],
    unknown: list[tuple[date, date]],
) -> list[date | None]:
    """Due date for each tag-only bill, or None when it cannot be placed.

    ``known`` entries are (window_start, window_end, due_date) of bills
    the provider listed; ``unknown`` entries are (window_start,
    window_end) of bills seen only in transaction tags. Card bills are
    monthly: an unlisted bill whose window starts after a known bill's
    window ended — and does not overlap any known window — is due one
    month after the latest such bill. Several unlisted bills chain in
    window order. Anything ambiguous (overlap, or no preceding bill)
    stays None and the resolver falls back for those purchases.
    """
    pool = sorted(known, key=lambda k: k[1])
    result: list[date | None] = [None] * len(unknown)
    for i in sorted(range(len(unknown)), key=lambda j: unknown[j][0]):
        start, end = unknown[i]
        if any(s <= start <= e for s, e, _ in pool):
            continue
        anchor_due: date | None = None
        for _s, e, due in pool:
            if e < start:
                anchor_due = due
        if anchor_due is None:
            continue
        due = _add_one_month(anchor_due)
        result[i] = due
        pool.append((start, end, due))
        pool.sort(key=lambda k: k[1])
    return result


def _enrich_bill_ids(
    db: Session,
    *,
    uid: UUID,
    mony_account_id: UUID,
    parsed: list[dict[str, Any]],
) -> int:
    """Backfill ``bill_id`` into stored pendings/transactions of this
    account, matched by provider ``external_id``.

    Every sync re-fetches recent transactions; rows stored before the
    billId existed (or approved from pendings staged without it) gain
    the tag here, so the display-month resolver can place them on their
    real invoice without a separate migration pass.
    """
    by_ext = {
        item["external_id"]: str(item["bill_id"])
        for item in parsed
        if item.get("external_id") and item.get("bill_id")
    }
    if not by_ext:
        return 0
    changed = 0
    pendings = (
        db.query(OFPendingTransaction)
        .filter(
            OFPendingTransaction.user_id == uid,
            OFPendingTransaction.mony_account_id == mony_account_id,
            OFPendingTransaction.external_id.in_(list(by_ext)),
        )
        .all()
    )
    for pending in pendings:
        meta = dict(pending.origin_metadata or {})
        if meta.get("bill_id") != by_ext[pending.external_id]:
            meta["bill_id"] = by_ext[pending.external_id]
            pending.origin_metadata = meta
            changed += 1
    txs = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == uid,
            Transaction.account_id == mony_account_id,
            Transaction.source == TransactionSource.OPEN_FINANCE.value,
            Transaction.external_id.in_(list(by_ext)),
        )
        .all()
    )
    for tx in txs:
        meta = dict(tx.origin_metadata or {})
        if meta.get("bill_id") != by_ext[tx.external_id]:
            meta["bill_id"] = by_ext[tx.external_id]
            tx.origin_metadata = meta
            changed += 1
    db.flush()
    return changed


async def _sync_pluggy_account_txs(
    db: Session,
    *,
    uid: UUID,
    linked: OFLinkedAccount,
    mony_account: Account,
    pluggy_account_id: str,
    is_credit_card: bool,
    from_date: date,
) -> dict[str, int]:
    """Fetch Pluggy transactions for one account and persist through 3-layer deduplication."""
    raw_txs = await fetch_pluggy_transactions(pluggy_account_id, from_date=from_date)
    parsed = [p for raw in raw_txs if (p := _parse_pluggy_tx(raw, is_credit_card)) is not None]

    # Card bills + billId backfill (best-effort: a bills failure must
    # never break the transaction sync). Runs before the dedup loop so
    # windows are built from the full raw fetch, including purchases
    # the dedup below will skip.
    bills_synced = 0
    bill_ids_enriched = 0
    if is_credit_card:
        # The bills table is ensured lazily on its own connection
        # (production has no Alembic step), and both steps run inside a
        # savepoint: a failure here must never poison the caller's
        # transaction and sink the whole transaction sync.
        ensure_card_bills_schema()
        try:
            with db.begin_nested():
                bills_synced = await _sync_pluggy_card_bills(
                    db,
                    linked=linked,
                    mony_account=mony_account,
                    pluggy_account_id=pluggy_account_id,
                    parsed=parsed,
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Pluggy bills sync failed for account %s: %s", str(pluggy_account_id)[-6:], exc)
        try:
            with db.begin_nested():
                bill_ids_enriched = _enrich_bill_ids(
                    db, uid=uid, mony_account_id=mony_account.id, parsed=parsed
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("billId enrichment failed for account %s: %s", str(pluggy_account_id)[-6:], exc)

    categories = ensure_default_categories(db, uid)
    cat_names = [c.name for c in categories]
    active_rules = load_active_rules(db, uid)

    acct_fp = linked.account_fingerprint or compute_account_fingerprint(
        mony_account.name,
        linked.account_type,
        linked.account_number_last4,
        linked.owner_name,
    )
    dedup_hashes = assign_batch_dedup_hashes(
        user_id=uid,
        account_fingerprint=acct_fp,
        items=parsed,
    )

    inserted = 0
    skipped_dedup = 0
    reconciled = 0

    for item, dhash in zip(parsed, dedup_hashes):
        # Check if already staged, approved, or rejected in the approval queue
        existing_pending = (
            db.query(OFPendingTransaction)
            .filter(
                OFPendingTransaction.user_id == uid,
                (OFPendingTransaction.dedup_hash == dhash)
                | (
                    (OFPendingTransaction.external_id == item["external_id"])
                    if item["external_id"]
                    else False
                ),
            )
            .first()
        )
        if existing_pending is not None:
            skipped_dedup += 1
            continue

        action, existing = check_3layer_dedup(
            db,
            user_id=uid,
            external_id=item["external_id"] or None,
            source=TransactionSource.OPEN_FINANCE.value,
            dedup_hash=dhash,
            tx_type=item["type"],
            amount=item["amount"],
            tx_date=item["transaction_date"],
            statement_month=item["statement_month"],
            description=item["description"],
            merchant_name=item["merchant_name"],
        )

        if action in ("duplicate_external_id", "duplicate_content_hash"):
            skipped_dedup += 1
            continue

        if action == "reconcile_manual" and existing is not None:
            existing.is_reconciled = True
            existing.external_id = item["external_id"] or existing.external_id
            existing.dedup_hash = dhash
            if not existing.payment_method:
                existing.payment_method = item["payment_method"]
            reconciled += 1
            continue

        matched_rule = match_user_rule(active_rules, item["description"], item["merchant_name"])
        tx_type = item["type"]
        rule_category: Optional[str] = None
        if matched_rule is not None:
            matched_rule.matches_count = int(matched_rule.matches_count or 0) + 1
            if matched_rule.action == "mark_transfer":
                tx_type = TransactionType.TRANSFER
            elif matched_rule.action == "categorize" and matched_rule.category_name:
                rule_category = matched_rule.category_name
        elif tx_type in (TransactionType.EXPENSE, TransactionType.INCOME) and is_internal_transfer_text(
            item["description"], item["merchant_name"]
        ):
            tx_type = TransactionType.TRANSFER

        cat_label = rule_category or _classify_category(
            f"{item['description']} {item['merchant_name'] or ''}",
            cat_names,
            tx_type.value,
        )
        # Heuristic confidence for the agent approval queue (not a probability
        # from a model): user rule > keyword classifier > fallback bucket.
        if rule_category:
            category_source, category_confidence = "user_rule", 0.95
        elif tx_type == TransactionType.TRANSFER:
            category_source, category_confidence = "transfer_detection", 0.8
        elif cat_label and cat_label != "Outros":
            category_source, category_confidence = "keyword_classifier", 0.7
        else:
            category_source, category_confidence = "fallback", 0.4

        # Story 7.1: Stage in approval queue — NEVER enters user expenses without explicit approval!
        pending = OFPendingTransaction(
            id=uuid4(),
            user_id=uid,
            linked_account_id=linked.id,
            mony_account_id=mony_account.id,
            external_id=item["external_id"] or None,
            dedup_hash=dhash,
            type=tx_type,
            amount=item["amount"],
            currency=item["currency"],
            description=item["description"],
            merchant_name=item["merchant_name"],
            transaction_date=item["transaction_date"],
            statement_month=item["statement_month"],
            payment_method=item["payment_method"],
            installment_number=item["installment_number"],
            installment_total=item["installment_total"],
            suggested_category_name=cat_label,
            status="pending",
            origin_metadata={
                "provider": "pluggy",
                "external_id": item["external_id"] or None,
                "bill_id": item.get("bill_id"),
                "dedup_hash": dhash,
                "original_description": item["description"],
                "original_amount": float(item["amount"]),
                "original_date": item["transaction_date"].isoformat(),
                "original_type": item["type"].value,
                "pluggy_account_id": pluggy_account_id,
                "category_source": category_source,
                "category_confidence": category_confidence,
            },
        )
        db.add(pending)
        db.flush()
        inserted += 1

    # Re-anchor the account balance to what the bank reports now. Before
    # this, balances were only set at item-connect time and then drifted
    # with every approved pending (double-counting the anchor).
    await _refresh_mony_account_balance(
        db,
        linked=linked,
        mony_account=mony_account,
        pluggy_account_id=pluggy_account_id,
    )

    linked.last_sync_at = datetime.utcnow()
    linked.last_sync_attempt_at = datetime.utcnow()
    linked.sync_status = LinkedAccountSyncStatus.IDLE.value
    linked.last_sync_error = None
    return {
        "inserted": inserted,
        "skipped_dedup": skipped_dedup,
        "reconciled": reconciled,
        "bills_synced": bills_synced,
        "bill_ids_enriched": bill_ids_enriched,
    }



def _record_sync_error(db: Session, linked_id: UUID, exc: Exception) -> None:
    """Persist a sync failure on the linked account (was silently swallowed)."""
    db.rollback()
    row = db.query(OFLinkedAccount).filter(OFLinkedAccount.id == linked_id).first()
    if row is not None:
        row.last_sync_attempt_at = datetime.utcnow()
        row.sync_status = LinkedAccountSyncStatus.ERROR.value
        row.last_sync_error = f"{type(exc).__name__}: {str(exc)[:500]}"
        db.commit()


@router.get("/status")
async def pluggy_status(
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    uid = parse_uuid(user_id, "user_id")
    linked = (
        db.query(OFLinkedAccount)
        .filter(
            OFLinkedAccount.user_id == uid,
            OFLinkedAccount.provider == "pluggy",
            OFLinkedAccount.is_active.is_(True),
        )
        .all()
    )
    items = sorted({a.external_item_id for a in linked if a.external_item_id})
    configured = is_pluggy_configured()
    connectors = await fetch_pluggy_connectors(include_sandbox=False) if configured else []
    meu_pluggy_only = bool(
        configured
        and len(connectors) == 1
        and (connectors[0].get("id") == 200 or "meupluggy" in str(connectors[0].get("name", "")).lower())
    )
    return {
        "configured": configured,
        "mode": "live" if configured else "sandbox",
        "meu_pluggy_only": meu_pluggy_only,
        "available_live_connectors": len(connectors),
        "connected_accounts": len(linked),
        "connected_items": items,
        "dedup_engine": "3-layer-reconnect-safe",
    }


@router.post("/connect-token")
async def pluggy_connect_token(
    payload: Optional[ConnectTokenRequest] = None,
    user_id: str = Depends(get_current_user_from_header),
):
    """Generate a short-lived Pluggy Connect Widget token for the user."""
    backend_url = os.getenv("BACKEND_PUBLIC_URL", "https://mony-api-one.vercel.app").rstrip("/")
    frontend_url = os.getenv("FRONTEND_URL", "https://mony-kappa.vercel.app").rstrip("/")
    webhook_url = f"{backend_url}/open-finance/pluggy/webhook"
    oauth_redirect_uri = f"{frontend_url}/settings/connections"
    try:
        return await create_connect_token(
            client_user_id=str(user_id),
            item_id=payload.item_id if payload else None,
            webhook_url=webhook_url,
            oauth_redirect_uri=oauth_redirect_uri,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Pluggy connect_token failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Falha ao iniciar Pluggy Connect: {exc}",
        ) from exc


@router.post("/items", status_code=status.HTTP_201_CREATED)
async def register_pluggy_item(
    payload: RegisterPluggyItemRequest,
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """
    Register (or safely reconnect!) a Pluggy Open Finance Item.

    Reuses existing Mony accounts matched by `account_fingerprint` and runs
    3-layer deduplication across all imported transactions so reconnecting a
    bank NEVER creates duplicate accounts or duplicate transactions.
    """
    uid = parse_uuid(user_id, "user_id")
    try:
        item_data = await fetch_pluggy_item(payload.item_id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Não foi possível localizar o Item '{payload.item_id}' na Pluggy: {exc}",
        ) from exc

    connector = item_data.get("connector") or {}
    inst_name = payload.institution_name or connector.get("name") or "Instituição Open Finance"
    inst = _get_or_create_institution(
        db,
        connector_id=str(connector.get("id") or "generic"),
        name=inst_name,
        logo_url=connector.get("imageUrl"),
    )

    # Create authorized consent record with unique state_token
    consent = OFConsent(
        user_id=uid,
        institution_id=inst.id,
        external_consent_id=payload.item_id,
        status=ConsentStatus.AUTHORIZED,
        permissions=["accounts", "transactions", "credit_cards", "investments"],
        state_token=f"{payload.item_id[:48]}-{uuid4().hex[:12]}"[:64],
        authorization_url="https://connect.pluggy.ai",
        expires_at=datetime.utcnow() + timedelta(days=365),
    )
    db.add(consent)
    db.flush()

    # Freshly connected Pluggy items can take 1-3s to expose accounts while UPDATING
    pluggy_accounts = await fetch_pluggy_accounts(payload.item_id)
    if not pluggy_accounts and is_pluggy_configured() and not payload.item_id.startswith("sandbox-") and not os.getenv("PYTEST_CURRENT_TEST"):
        for _ in range(3):
            await asyncio.sleep(2.0)
            pluggy_accounts = await fetch_pluggy_accounts(payload.item_id)
            if pluggy_accounts:
                break
    since = date.today() - timedelta(days=payload.lookback_days)

    accounts_linked = 0
    accounts_reused = 0
    total_inserted = 0
    total_skipped = 0
    total_reconciled = 0

    for p_acct in pluggy_accounts:
        p_acct_id = str(p_acct.get("id"))
        acct_type = _map_pluggy_account_type(str(p_acct.get("type") or ""), p_acct.get("subtype"))
        raw_num = str(p_acct.get("number") or p_acct_id)
        last4 = re.sub(r"\D", "", raw_num)[-4:] or raw_num[-4:]
        owner = p_acct.get("owner") or ""
        fp = compute_account_fingerprint(inst_name, acct_type.value, last4, owner)
        balance_raw = Decimal(f"{float(p_acct.get('balance') or 0):.2f}")
        # Mony stores credit-card balances as liabilities (negative);
        # Pluggy usually reports the amount owed as a positive number.
        balance_val = normalize_pluggy_balance(acct_type, balance_raw)

        # Check if user ALREADY linked this same bank account before (reconnect scenario!)
        existing_linked = (
            db.query(OFLinkedAccount)
            .filter(
                OFLinkedAccount.user_id == uid,
                OFLinkedAccount.account_fingerprint == fp,
            )
            .first()
        )

        mony_acct: Optional[Account] = None
        if existing_linked is not None:
            accounts_reused += 1
            existing_linked.external_account_id = p_acct_id
            existing_linked.external_item_id = payload.item_id
            existing_linked.consent_id = consent.id
            existing_linked.institution_id = inst.id
            existing_linked.provider = "pluggy"
            existing_linked.is_active = True
            linked = existing_linked
            if existing_linked.mony_account_id:
                mony_acct = (
                    db.query(Account)
                    .filter(Account.id == existing_linked.mony_account_id, Account.deleted_at.is_(None))
                    .first()
                )
        else:
            accounts_linked += 1
            linked = OFLinkedAccount(
                user_id=uid,
                consent_id=consent.id,
                institution_id=inst.id,
                external_account_id=p_acct_id,
                account_type=acct_type.value,
                account_number_last4=last4,
                owner_name=owner[:200] if owner else None,
                currency=p_acct.get("currencyCode") or "BRL",
                is_active=True,
                provider="pluggy",
                external_item_id=payload.item_id,
                account_fingerprint=fp,
            )
            db.add(linked)
            db.flush()

        acct_origin = {
            "provider": "pluggy",
            "pluggy_account_id": p_acct_id,
            "external_item_id": payload.item_id,
            "account_fingerprint": fp,
            "institution_name": inst_name,
            "owner_name": owner[:200] if owner else None,
            "last4": last4,
            "official_balance": float(balance_val),
            "official_balance_raw": float(balance_raw),
            "synced_at": datetime.utcnow().isoformat(),
        }

        if mony_acct is None:
            # Prefer the account previously created for THIS Pluggy account
            # (origin_metadata carries its id) — a pure name match merged
            # Bradesco checking + savings (same display name and last4)
            # into a single Mony account that both links kept overwriting.
            for cand in (
                db.query(Account)
                .filter(Account.user_id == uid, Account.deleted_at.is_(None))
                .all()
            ):
                meta = cand.origin_metadata or {}
                if isinstance(meta, dict) and meta.get("pluggy_account_id") == p_acct_id:
                    mony_acct = cand
                    break
            if mony_acct is not None:
                if not getattr(mony_acct, "user_edited", False):
                    mony_acct.balance = balance_val
                mony_acct.origin_metadata = acct_origin
                linked.mony_account_id = mony_acct.id

        if mony_acct is None:
            base_name = f"{inst_name} · {p_acct.get('name') or acct_type.value}"
            # Disambiguate same-named accounts of one item (checking vs
            # savings share name + last4 at several banks).
            type_label = {
                AccountType.SAVINGS: "Poupança",
                AccountType.CHECKING: "Conta Corrente",
                AccountType.CREDIT_CARD: "Cartão",
                AccountType.INVESTMENT: "Investimentos",
            }.get(acct_type)
            if type_label and type_label.lower() not in base_name.lower():
                base_name = f"{base_name} · {type_label}"
            if last4:
                base_name = f"{base_name} ({last4})"
            candidate_name = base_name[:100]
            existing_by_name = (
                db.query(Account)
                .filter(
                    Account.user_id == uid,
                    Account.name == candidate_name,
                    Account.deleted_at.is_(None),
                )
                .first()
            )
            if existing_by_name is not None:
                mony_acct = existing_by_name
                if not getattr(mony_acct, "user_edited", False):
                    mony_acct.balance = balance_val
                mony_acct.origin_metadata = acct_origin
            else:
                mony_acct = Account(
                    user_id=uid,
                    name=candidate_name,
                    type=acct_type,
                    balance=balance_val,
                    currency=p_acct.get("currencyCode") or "BRL",
                    user_edited=False,
                    origin_metadata=acct_origin,
                )
                db.add(mony_acct)
                db.flush()
            linked.mony_account_id = mony_acct.id
        else:
            if not getattr(mony_acct, "user_edited", False):
                mony_acct.balance = balance_val
            mony_acct.origin_metadata = acct_origin

        # Story 5.6: Auto-register / update CreditCard profile from Pluggy creditData
        if acct_type == AccountType.CREDIT_CARD:
            credit_data = p_acct.get("creditData") or {}
            raw_limit = credit_data.get("creditLimit") or 5000.0
            limit_dec = Decimal(f"{max(100.0, float(raw_limit)):.2f}")
            close_day = 10
            due_day = 17
            for key_name, target_var in (("balanceCloseDate", "close"), ("balanceDueDate", "due")):
                raw_dt = str(credit_data.get(key_name) or "")[:10]
                if len(raw_dt) == 10:
                    try:
                        parsed_day = int(raw_dt[8:10])
                        if 1 <= parsed_day <= 31:
                            if target_var == "close":
                                close_day = parsed_day
                            else:
                                due_day = parsed_day
                    except ValueError:
                        pass
            brand_raw = str(credit_data.get("brand") or p_acct.get("name") or "").lower()
            brand = (
                "visa"
                if "visa" in brand_raw
                else ("elo" if "elo" in brand_raw else ("amex" if "amex" in brand_raw or "american" in brand_raw else "mastercard"))
            )
            card_color = (
                "#7c3aed"
                if "nubank" in inst_name.lower()
                else ("#ea580c" if "inter" in inst_name.lower() or "itau" in inst_name.lower() else "#0f172a")
            )
            existing_card = (
                db.query(CreditCard)
                .filter(
                    CreditCard.user_id == uid,
                    CreditCard.deleted_at.is_(None),
                    (CreditCard.account_id == mony_acct.id) | (CreditCard.external_account_id == p_acct_id),
                )
                .first()
            )
            if existing_card is None:
                db.add(
                    CreditCard(
                        user_id=uid,
                        account_id=mony_acct.id,
                        name=f"{inst_name} · {p_acct.get('name') or 'Cartão'}"[:100],
                        brand=brand,
                        last4=last4[:4] if last4 else None,
                        credit_limit=limit_dec,
                        closing_day=close_day,
                        due_day=due_day,
                        color=card_color,
                        is_active=True,
                        user_edited=False,
                        external_account_id=p_acct_id,
                        pluggy_balance=balance_raw,
                    )
                )
            else:
                existing_card.external_account_id = p_acct_id
                existing_card.pluggy_balance = balance_raw
                # The credit limit is bank-reported data, not a user
                # preference: always follow Pluggy, even when the user has
                # edited the profile (name/days/color stay protected below).
                if credit_data.get("creditLimit"):
                    existing_card.credit_limit = limit_dec
                if not getattr(existing_card, "user_edited", False):
                    if credit_data.get("balanceCloseDate"):
                        existing_card.closing_day = close_day
                    if credit_data.get("balanceDueDate"):
                        existing_card.due_day = due_day

        stats = await _sync_pluggy_account_txs(
            db,
            uid=uid,
            linked=linked,
            mony_account=mony_acct,
            pluggy_account_id=p_acct_id,
            is_credit_card=(acct_type == AccountType.CREDIT_CARD),
            from_date=since,
        )
        total_inserted += stats["inserted"]
        total_skipped += stats["skipped_dedup"]
        total_reconciled += stats["reconciled"]

    # Story 5.4 & 5.3: Auto-detect recurrences and run proactive AI review after sync
    rec_stats = detect_and_register_recurrences(db, uid, lookback_days=180)
    review_stats = run_proactive_review(db, uid, lookback_days=120)

    job = OFSyncJob(
        user_id=uid,
        status=SyncJobStatus.COMPLETED.value,
        trigger="manual",
        accounts_queued=len(pluggy_accounts),
        accounts_processed=len(pluggy_accounts),
        transactions_inserted=total_inserted,
        transactions_skipped=total_skipped + total_reconciled,
        started_at=datetime.utcnow(),
        finished_at=datetime.utcnow(),
    )
    db.add(job)
    db.commit()

    # Coupled automatic investments sync for the freshly connected item
    # (best-effort, error-isolated — never fails the connection flow).
    inv_result = await auto_sync_investments(db, uid, trigger="connect")
    db.commit()

    return {
        "item_id": payload.item_id,
        "institution_name": inst_name,
        "mode": "live" if is_pluggy_configured() and not payload.item_id.startswith("sandbox-") else "sandbox",
        "accounts_linked": accounts_linked,
        "accounts_reused": accounts_reused,
        "transactions_inserted": total_inserted,
        "transactions_skipped_dedup": total_skipped,
        "transactions_reconciled": total_reconciled,
        "recurrences_detected": rec_stats["detected_and_registered"],
        "ai_suggestions_created": review_stats["created"],
        "investments_status": inv_result["status"],
        "investments_synced": inv_result.get("positions_synced", 0),
    }


@router.post("/sync/{linked_account_id}")
async def sync_pluggy_linked_account(
    linked_account_id: str,
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    uid = parse_uuid(user_id, "user_id")
    lid = parse_uuid(linked_account_id, "linked_account_id")
    linked = (
        db.query(OFLinkedAccount)
        .filter(
            OFLinkedAccount.id == lid,
            OFLinkedAccount.user_id == uid,
            OFLinkedAccount.is_active.is_(True),
        )
        .first()
    )
    if not linked:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conta vinculada não encontrada.")

    mony_acct = _ensure_mony_account(db, linked)

    since = date.today() - timedelta(days=30)
    try:
        stats = await _sync_pluggy_account_txs(
            db,
            uid=uid,
            linked=linked,
            mony_account=mony_acct,
            pluggy_account_id=linked.external_account_id,
            is_credit_card=(linked.account_type == AccountType.CREDIT_CARD.value),
            from_date=since,
        )
    except Exception as exc:  # noqa: BLE001
        _record_sync_error(db, linked.id, exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Falha ao sincronizar com a Pluggy: {exc}",
        ) from exc
    # Coupled automatic investments sync (best-effort, error-isolated).
    inv_result = await auto_sync_investments(db, uid, trigger="manual")
    db.commit()
    return {
        "linked_account_id": str(linked.id),
        "transactions_inserted": stats["inserted"],
        "transactions_skipped_dedup": stats["skipped_dedup"],
        "transactions_reconciled": stats["reconciled"],
        "investments_status": inv_result["status"],
        "investments_synced": inv_result.get("positions_synced", 0),
    }


@router.post("/refresh-balances")
async def refresh_pluggy_balances(
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """Fast refresh of bank balances across all active Pluggy Open Finance items.

    Fetches each unique Pluggy item once, updates every linked non-user-edited
    Mony account balance using Pluggy sign normalization, and returns the
    unified liquid bank total (checking + savings + cash, excluding credit cards).
    """
    uid = parse_uuid(user_id, "user_id")
    now = datetime.utcnow()
    configured = is_pluggy_configured()

    linked_rows = (
        db.query(OFLinkedAccount)
        .filter(
            OFLinkedAccount.user_id == uid,
            OFLinkedAccount.provider == "pluggy",
            OFLinkedAccount.is_active.is_(True),
        )
        .all()
    )

    by_item: dict[str, list[OFLinkedAccount]] = {}
    for row in linked_rows:
        if row.external_item_id:
            by_item.setdefault(str(row.external_item_id), []).append(row)

    refreshed_accounts = 0
    errors: list[dict[str, str]] = []

    if configured and by_item:
        for item_id, rows in by_item.items():
            try:
                pluggy_accounts = await fetch_pluggy_accounts(item_id)
            except Exception as exc:  # noqa: BLE001 — isolate per-bank failures
                logger.warning("Pluggy refresh-balances failed for item %s: %s", item_id[-6:], exc)
                errors.append({"item_id": item_id, "error": str(exc)[:300]})
                continue

            acct_by_ext = {str(a.get("id")): a for a in (pluggy_accounts or []) if a.get("id") is not None}

            for linked in rows:
                mony_acct = _ensure_mony_account(db, linked)
                match = acct_by_ext.get(str(linked.external_account_id))
                if match is None:
                    continue
                if getattr(mony_acct, "user_edited", False):
                    continue

                normalized = normalize_pluggy_balance(mony_acct.type, match.get("balance"))
                mony_acct.balance = normalized
                mony_acct.updated_at = now
                meta = dict(mony_acct.origin_metadata or {})
                try:
                    meta["official_balance_raw"] = float(match.get("balance") or 0)
                except (TypeError, ValueError):
                    meta["official_balance_raw"] = None
                meta["official_balance"] = float(normalized)
                meta["provider"] = "pluggy"
                meta["pluggy_account_id"] = str(linked.external_account_id)
                meta["synced_at"] = now.isoformat()
                mony_acct.origin_metadata = meta

                linked.last_sync_at = now
                linked.last_sync_attempt_at = now
                linked.sync_status = LinkedAccountSyncStatus.IDLE.value
                linked.last_sync_error = None
                refreshed_accounts += 1

        db.commit()

    active_accounts = (
        db.query(Account)
        .filter(Account.user_id == uid, Account.deleted_at.is_(None))
        .all()
    )
    liquid_types = {AccountType.CHECKING, AccountType.SAVINGS, AccountType.CASH}
    bank_balance_total = round(
        sum(float(a.balance or 0) for a in active_accounts if a.type in liquid_types),
        2,
    )

    return {
        "configured": configured,
        "refreshed_accounts": refreshed_accounts,
        "bank_balance_total": bank_balance_total,
        "synced_at": now.isoformat(),
        "errors": errors,
    }


def _verify_pluggy_signature(raw_body: bytes, header: Optional[str]) -> bool:
    """Verify Pluggy's X-Pluggy-Signature (t=<unix>,v1=<hmac-sha256 hex>).

    The signing secret is generated by the team Owner in the Pluggy
    Dashboard (Applications -> Configure -> Webhooks) and configured here
    as PLUGGY_WEBHOOK_SECRET (PLUGGY_WEBHOOK_SECRET_OLD accepted during
    rotation). When no secret is configured, deliveries arrive unsigned
    (Pluggy behaviour) and are accepted with a warning, because the sync
    itself re-fetches data from Pluggy with server credentials — the
    webhook body is never trusted as transaction data. Once a secret is
    configured, verification is fail-closed.
    """
    secrets = [
        value.strip()
        for value in (
            os.getenv("PLUGGY_WEBHOOK_SECRET", ""),
            os.getenv("PLUGGY_WEBHOOK_SECRET_OLD", ""),
        )
        if value.strip()
    ]
    if not secrets:
        logger.warning(
            "Pluggy webhook received without signature verification "
            "(PLUGGY_WEBHOOK_SECRET not configured)."
        )
        return True
    if not header:
        return False
    parts = dict(part.split("=", 1) for part in header.split(",") if "=" in part)
    timestamp, signature = parts.get("t", ""), parts.get("v1", "")
    if not timestamp.isdigit() or not signature:
        return False
    if abs(time.time() - int(timestamp)) > 300:
        return False
    signed = f"{timestamp}.".encode("utf-8") + raw_body
    return any(
        hmac.compare_digest(
            hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest(),
            signature.lower(),
        )
        for secret in secrets
    )


@router.post("/webhook", status_code=status.HTTP_200_OK)
async def pluggy_webhook(
    request: Request,
    db: Session = Depends(get_db),
):
    """Handle Pluggy real-time webhooks (`item/updated`, `transactions/created`).

    New transactions are only staged in the approval queue
    (`of_pending_transactions`) — never posted directly. Idempotency comes
    from the 3-layer dedup in `_sync_pluggy_account_txs`, so Pluggy
    retries/replays do not duplicate pendências.
    """
    raw_body = await request.body()
    if not _verify_pluggy_signature(raw_body, request.headers.get("x-pluggy-signature")):
        raise HTTPException(status_code=401, detail="Assinatura do webhook Pluggy inválida.")
    try:
        body = json.loads(raw_body or b"{}")
    except json.JSONDecodeError:
        return {"received": True, "processed": False}
    event = body.get("event")
    item_id = body.get("itemId")
    if not item_id:
        return {"received": True, "processed": False}

    linked_rows = (
        db.query(OFLinkedAccount)
        .filter(OFLinkedAccount.external_item_id == str(item_id), OFLinkedAccount.is_active.is_(True))
        .all()
    )
    if not linked_rows:
        logger.warning(
            "Pluggy webhook for item %s matched no active linked account; "
            "item may never have been registered in Mony or was deactivated.",
            str(item_id)[-6:],
        )
        return {
            "received": True,
            "event": event,
            "processed": False,
            "reason": "no_active_linked_account_for_item",
            "accounts_synced": 0,
            "new_pending_transactions": 0,
        }
    synced = 0
    new_pending = 0
    for linked in linked_rows:
        mony_acct = _ensure_mony_account(db, linked)
        try:
            stats = await _sync_pluggy_account_txs(
                db,
                uid=linked.user_id,
                linked=linked,
                mony_account=mony_acct,
                pluggy_account_id=linked.external_account_id,
                is_credit_card=(linked.account_type == AccountType.CREDIT_CARD.value),
                from_date=date.today() - timedelta(days=14),
            )
            synced += 1
            inserted = int(stats.get("inserted") or 0)
            if inserted > 0:
                new_pending += inserted
                db.add(
                    Notification(
                        id=uuid4(),
                        user_id=linked.user_id,
                        type=NotificationType.CUSTOM,
                        title="Novas compras do Open Finance aguardando aprovação",
                        message=(
                            f"{inserted} transação(ões) nova(s) na conta {mony_acct.name} "
                            "entraram na fila de aprovação do Mony. Nada foi lançado ainda."
                        ),
                        related_entity_type="of_pending_transactions",
                        is_read=False,
                    )
                )
                try:
                    from services.push_service import send_push_to_user

                    send_push_to_user(
                        db,
                        linked.user_id,
                        title="Open Finance: aprovação pendente",
                        body=f"{inserted} transação(ões) nova(s) aguardando sua aprovação no Mony.",
                        url="/settings/connections",
                        tag="mony-of-pending",
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Push for OF pending failed: %s", exc)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Pluggy webhook sync failed for linked=%s: %s", linked.id, exc)
            _record_sync_error(db, linked.id, exc)
    # Coupled automatic investments sync: same Pluggy items, best-effort and
    # error-isolated (savepoint) so it can never break the transaction sync
    # above. Debounced per user against webhook bursts.
    investments_sync: dict[str, str] = {}
    for inv_uid in {linked.user_id for linked in linked_rows}:
        inv_result = await auto_sync_investments(db, inv_uid, trigger="webhook")
        investments_sync[str(inv_uid)] = inv_result["status"]
    db.commit()
    return {
        "received": True,
        "event": event,
        "accounts_synced": synced,
        "new_pending_transactions": new_pending,
        "investments_sync": investments_sync,
    }


# ============ Stories 7.1 & 7.2: Approval Queue & Safe Open Finance Cleanup ============


class PendingUpdateRequest(BaseModel):
    description: Optional[str] = Field(default=None, min_length=1, max_length=255)
    amount: Optional[float] = Field(default=None, gt=0)
    type: Optional[TransactionType] = None
    mony_account_id: Optional[str] = None
    suggested_category_name: Optional[str] = Field(default=None, max_length=100)
    statement_month: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    payment_method: Optional[str] = Field(default=None, max_length=30)
    transaction_date: Optional[date] = None


class PendingActionRequest(BaseModel):
    ids: list[str] = Field(default_factory=list)
    approve_all: bool = False


class CleanOpenFinanceRequest(BaseModel):
    clear_pending: bool = True
    clear_auto_cards: bool = False


def _serialize_pending(p: OFPendingTransaction, acct_map: dict[UUID, str]) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "mony_account_id": str(p.mony_account_id),
        "account_name": acct_map.get(p.mony_account_id, "Conta"),
        "type": p.type.value if hasattr(p.type, "value") else str(p.type),
        "amount": round(float(p.amount or 0), 2),
        "currency": p.currency or "BRL",
        "description": p.description,
        "merchant_name": p.merchant_name,
        "transaction_date": p.transaction_date.isoformat() if p.transaction_date else None,
        "statement_month": p.statement_month,
        "payment_method": p.payment_method,
        "installment_number": p.installment_number,
        "installment_total": p.installment_total,
        "suggested_category_name": p.suggested_category_name or "Outros",
        "status": p.status,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


@router.get("/pending")
async def list_pending_open_finance(
    status_filter: str = "pending",
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """List Open Finance transactions waiting in the approval queue (Story 7.1)."""
    uid = parse_uuid(user_id, "user_id")
    accts = db.query(Account).filter(Account.user_id == uid, Account.deleted_at.is_(None)).all()
    acct_map = {a.id: a.name for a in accts}

    q = db.query(OFPendingTransaction).filter(OFPendingTransaction.user_id == uid)
    if status_filter in ("pending", "approved", "rejected"):
        q = q.filter(OFPendingTransaction.status == status_filter)
    rows = q.order_by(OFPendingTransaction.transaction_date.desc(), OFPendingTransaction.created_at.desc()).limit(500).all()

    pending_total = (
        db.query(OFPendingTransaction)
        .filter(OFPendingTransaction.user_id == uid, OFPendingTransaction.status == "pending")
        .count()
    )
    items = [_serialize_pending(r, acct_map) for r in rows]
    total_expenses = round(sum(i["amount"] for i in items if i["type"] == "expense"), 2)
    total_income = round(sum(i["amount"] for i in items if i["type"] == "income"), 2)
    return {
        "items": items,
        "pending_count": pending_total,
        "total_expenses": total_expenses,
        "total_income": total_income,
    }


@router.patch("/pending/{pending_id}")
async def edit_pending_open_finance(
    pending_id: str,
    payload: PendingUpdateRequest,
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """Edit a pending Open Finance transaction before approving it (Story 7.1)."""
    uid = parse_uuid(user_id, "user_id")
    pid = parse_uuid(pending_id, "pending_id")
    row = (
        db.query(OFPendingTransaction)
        .filter(
            OFPendingTransaction.id == pid,
            OFPendingTransaction.user_id == uid,
            OFPendingTransaction.status == "pending",
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Transação pendente não encontrada.")

    data = payload.model_dump(exclude_unset=True)
    if "mony_account_id" in data and data["mony_account_id"]:
        aid = parse_uuid(data.pop("mony_account_id"), "mony_account_id")
        acct = db.query(Account).filter(Account.id == aid, Account.user_id == uid, Account.deleted_at.is_(None)).first()
        if not acct:
            raise HTTPException(status_code=404, detail="Conta de destino não encontrada.")
        row.mony_account_id = acct.id
    for k, v in data.items():
        if k == "amount" and v is not None:
            setattr(row, k, Decimal(str(v)))
        else:
            setattr(row, k, v)
    db.commit()
    db.refresh(row)
    accts = db.query(Account).filter(Account.user_id == uid, Account.deleted_at.is_(None)).all()
    return _serialize_pending(row, {a.id: a.name for a in accts})


@router.post("/pending/approve")
async def approve_pending_open_finance(
    payload: PendingActionRequest,
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """Approve 1 or many pending Open Finance transactions into real expenses/income (Story 7.1)."""
    uid = parse_uuid(user_id, "user_id")
    q = db.query(OFPendingTransaction).filter(
        OFPendingTransaction.user_id == uid,
        OFPendingTransaction.status == "pending",
    )
    if not payload.approve_all:
        if not payload.ids:
            raise HTTPException(status_code=400, detail="Selecione ao menos uma transação para aprovar.")
        uuids = [parse_uuid(i, "pending_id") for i in payload.ids]
        q = q.filter(OFPendingTransaction.id.in_(uuids))

    targets = q.all()
    if not targets:
        return {"approved": 0, "skipped_duplicates": 0}

    ensure_default_categories(db, uid)
    approved = 0
    skipped = 0

    for p in targets:
        # Final dedup safety against existing transactions
        dup = (
            db.query(Transaction)
            .filter(
                Transaction.user_id == uid,
                Transaction.deleted_at.is_(None),
                (Transaction.dedup_hash == p.dedup_hash)
                | ((Transaction.external_id == p.external_id) if p.external_id else False),
            )
            .first()
        )
        if dup is not None:
            p.status = "approved"
            p.approved_transaction_id = dup.id
            p.reviewed_at = datetime.utcnow()
            skipped += 1
            continue

        tx = Transaction(
            id=uuid4(),
            user_id=uid,
            account_id=p.mony_account_id,
            type=p.type,
            amount=p.amount,
            currency=p.currency or "BRL",
            description=p.description,
            merchant_name=p.merchant_name,
            transaction_date=p.transaction_date,
            statement_month=p.statement_month,
            payment_method=p.payment_method,
            installment_number=p.installment_number,
            installment_total=p.installment_total,
            is_reconciled=True,
            source=TransactionSource.OPEN_FINANCE.value,
            external_id=p.external_id,
            dedup_hash=p.dedup_hash,
            user_edited=False,
            origin_metadata=p.origin_metadata,
        )
        db.add(tx)
        db.flush()

        acct = db.query(Account).filter(Account.id == p.mony_account_id).first()
        if acct is not None and not is_pluggy_anchored_account(db, uid, acct.id):
            # Pluggy-anchored accounts take their balance from the bank on
            # every sync; applying the ledger delta here double-counts.
            acct.balance = Decimal(str(acct.balance or 0)) + _balance_delta(tx.type, Decimal(str(tx.amount)))

        cat = _resolve_category(db, uid, category_name=p.suggested_category_name or "Outros")
        if cat is not None:
            _set_transaction_category(db, tx, cat)

        p.status = "approved"
        p.approved_transaction_id = tx.id
        p.reviewed_at = datetime.utcnow()
        approved += 1

    if approved > 0:
        detect_and_link_paired_transfers(db, uid, days_back=90)
        detect_and_register_recurrences(db, uid, lookback_days=180)
        run_proactive_review(db, uid, lookback_days=120)

    db.commit()
    return {"approved": approved, "skipped_duplicates": skipped}


@router.post("/pending/reject")
async def reject_pending_open_finance(
    payload: PendingActionRequest,
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """Reject 1 or many pending Open Finance transactions so they never enter expenses or re-sync (Story 7.1)."""
    uid = parse_uuid(user_id, "user_id")
    q = db.query(OFPendingTransaction).filter(
        OFPendingTransaction.user_id == uid,
        OFPendingTransaction.status == "pending",
    )
    if not payload.approve_all:
        if not payload.ids:
            raise HTTPException(status_code=400, detail="Selecione ao menos uma transação para rejeitar.")
        uuids = [parse_uuid(i, "pending_id") for i in payload.ids]
        q = q.filter(OFPendingTransaction.id.in_(uuids))

    targets = q.all()
    now = datetime.utcnow()
    for p in targets:
        p.status = "rejected"
        p.reviewed_at = now
    db.commit()
    return {"rejected": len(targets)}


@router.get("/imported-summary")
async def get_open_finance_imported_summary(
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """Report how many Open Finance records currently exist in the user's account (Story 7.2)."""
    uid = parse_uuid(user_id, "user_id")
    tx_count = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == uid,
            Transaction.deleted_at.is_(None),
            Transaction.source == TransactionSource.OPEN_FINANCE.value,
        )
        .count()
    )
    pending_count = (
        db.query(OFPendingTransaction)
        .filter(OFPendingTransaction.user_id == uid, OFPendingTransaction.status == "pending")
        .count()
    )
    auto_cards = (
        db.query(CreditCard)
        .filter(
            CreditCard.user_id == uid,
            CreditCard.deleted_at.is_(None),
            CreditCard.external_account_id.isnot(None),
        )
        .count()
    )
    return {
        "transactions_open_finance": tx_count,
        "pending_approval": pending_count,
        "auto_credit_cards": auto_cards,
    }


@router.delete("/imported-data")
async def clean_open_finance_imported_data(
    clear_pending: bool = True,
    clear_auto_cards: bool = False,
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """
    Safely erase all transactions previously imported via Open Finance (source='open_finance'),
    reverting their balance impact while preserving 100% of manual & spreadsheet transactions (Story 7.2).
    """
    uid = parse_uuid(user_id, "user_id")
    of_txs = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == uid,
            Transaction.deleted_at.is_(None),
            Transaction.source == TransactionSource.OPEN_FINANCE.value,
        )
        .all()
    )

    now = datetime.utcnow()
    accts_cache: dict[UUID, Account] = {
        a.id: a for a in db.query(Account).filter(Account.user_id == uid, Account.deleted_at.is_(None)).all()
    }
    deleted_txs = 0
    for tx in of_txs:
        acct = accts_cache.get(tx.account_id)
        if acct is not None and not is_pluggy_anchored_account(db, uid, acct.id):
            acct.balance = Decimal(str(acct.balance or 0)) - _balance_delta(tx.type, Decimal(str(tx.amount)))
        tx.deleted_at = now
        deleted_txs += 1

    deleted_pending = 0
    if clear_pending:
        deleted_pending = (
            db.query(OFPendingTransaction)
            .filter(OFPendingTransaction.user_id == uid)
            .delete(synchronize_session=False)
        )

    deleted_cards = 0
    if clear_auto_cards:
        cards = (
            db.query(CreditCard)
            .filter(
                CreditCard.user_id == uid,
                CreditCard.deleted_at.is_(None),
                CreditCard.external_account_id.isnot(None),
            )
            .all()
        )
        for c in cards:
            c.deleted_at = now
            deleted_cards += 1

    db.commit()
    return {
        "deleted_transactions": deleted_txs,
        "deleted_pending": deleted_pending,
        "deleted_auto_cards": deleted_cards,
        "manual_and_spreadsheet_preserved": True,
    }
