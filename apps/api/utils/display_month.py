"""
Display-month resolution for monthly reports.

User decision (2026-12-29, stated three times, final wording): ONLY
credit-card purchases move to the month their invoice is DUE. Everything
else — Pix, boleto, transfers, debit, income — stays in the month of the
movement itself (its transaction date) and never migrates. This mirrors
the user's spreadsheet, where card purchases sit in the due month's tab
and all other movements sit in their own month.

``DisplayMonthResolver.display_month(tx)`` is the single source of truth
for "which YYYY-MM bucket does this transaction belong to in monthly
reports":

- Real card charges (expense/refund on a credit-card account with
  ``payment_method`` ``credit_card`` or unset — the PR #35 convention;
  Pix/boleto/debit/transfer rows sitting on a card account are NOT card
  charges):
  - Provider bill assignment wins over every heuristic (PR #40): when
    the bank tagged the purchase with a bill id
    (``creditCardMetadata.billId``, stored in ``origin_metadata``) and
    that bill's real due date is known (Pluggy ``GET /bills``), the
    purchase belongs to that bill's due month. When the purchase date
    falls inside a known bill's purchase window for the account (the
    first/last tagged purchase dates of each bill, frontiers between
    consecutive bills), it belongs to that bill's due month too — this
    is what places sheet-mirror rows, which carry no bill id, on their
    real invoice. Real closings move month to month (Bradesco Visa
    closed on the 27th in one cycle, the 29th in the next), so a fixed
    closing-day profile misplaces boundary purchases; the bank's own
    bill assignment does not. The CURRENT (still open) bill is not
    listed by the provider yet and its purchases carry no tag, so the
    resolver infers its window: it starts the day after the latest
    known bill window ends, is due one month after that bill, and is
    capped at 35 days (see ``_append_open_bill_window``).
  - Sheet-originated rows (``sheet_mirror`` / ``spreadsheet``) outside
    every known bill window keep their stored ``statement_month``: the
    mirror already writes the sheet month, which IS the due month.
    Recomputing from the purchase date would shift them a second time
    (e.g. a January sheet row pushed into February).
  - All other sources (Open Finance approvals, manual entries) are
    computed from the card profile's closing/due days — the stored
    ``statement_month`` on those rows is the purchase month written at
    sync time and is deliberately ignored here.
  - When the account has no active card profile, fall back to the
    stored ``statement_month`` / purchase month (nothing reliable to
    compute from; the profile is the only source of closing/due days).
- Every other transaction: the transaction date's month, unconditionally
  — a stored ``statement_month`` never moves a Pix, a boleto, a
  transfer, a debit charge or an income entry.

Nothing here writes data: the month is derived at read time, so stored
transactions are never edited.
"""

from __future__ import annotations

import calendar
import logging
import re
from datetime import date, timedelta
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from database.models import (
    Account,
    AccountType,
    CreditCard,
    OFCardBill,
    OFPendingTransaction,
    Transaction,
    TransactionType,
)

logger = logging.getLogger(__name__)

_YM_RE = re.compile(r"^\d{4}-\d{2}$")

_card_bills_schema_ensured = False


def ensure_card_bills_schema() -> None:
    """Create ``of_card_bills`` if missing (idempotent, additive).

    Production (Vercel serverless) has no automatic Alembic step, so —
    like the agent API's ``ensure_agent_schema`` and the investments
    sync-state ensure — the table is created lazily on first use, on
    its own engine connection, so a DDL failure can never poison the
    caller's request transaction.
    """
    global _card_bills_schema_ensured
    if _card_bills_schema_ensured:
        return
    try:
        from database.base import engine

        OFCardBill.__table__.create(bind=engine, checkfirst=True)
    except Exception:  # noqa: BLE001 — resolver must proceed; bills stay unknown
        logger.exception("Failed to ensure of_card_bills table")
    _card_bills_schema_ensured = True

# Sources whose rows are born with the spreadsheet month (due-month
# criterion) already stored in statement_month.
SHEET_SOURCES = frozenset({"sheet_mirror", "spreadsheet"})

_CARD_CHARGE_TYPES = (TransactionType.EXPENSE, TransactionType.REFUND)


def add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta
    return total // 12, (total % 12) + 1


def shift_ym(ym: str, delta: int) -> str:
    """Shift a ``YYYY-MM`` string by ``delta`` months."""
    y, m = add_months(int(ym[:4]), int(ym[5:7]), delta)
    return f"{y:04d}-{m:02d}"


def month_window(ym: str, span: int = 3) -> tuple[str, str, date, date]:
    """Candidate window around ``ym`` for pre-filtering report queries.

    Returns ``(stmt_lo, stmt_hi, date_lo, date_hi)``: a transaction can
    only display in ``ym`` when its stored statement_month or its
    transaction date sits within ``span`` months of it (a due month is
    never earlier than the purchase month and at most ~2 months later;
    sheet rows carry the target month directly in statement_month).
    """
    lo = shift_ym(ym, -span)
    hi = shift_ym(ym, span)
    ly, lm = int(lo[:4]), int(lo[5:7])
    hy, hm = int(hi[:4]), int(hi[5:7])
    date_lo = date(ly, lm, 1)
    date_hi = date(hy, hm, calendar.monthrange(hy, hm)[1])
    return lo, hi, date_lo, date_hi


def invoice_due_ym(tx_date: date, closing_day: int, due_day: int) -> str:
    """Due month (``YYYY-MM``) of the invoice a purchase belongs to.

    Same cycle convention as ``routes/credit_cards._compute_cycle_info``
    and the AI review engine: a purchase made on/after ``closing_day``
    lands on the next month's invoice (the invoice whose closing month
    is the following month); when ``due_day <= closing_day`` the due
    date falls in the month after the closing month, otherwise in the
    closing month itself.
    """
    y, m = tx_date.year, tx_date.month
    if tx_date.day >= closing_day:
        y, m = add_months(y, m, 1)
    if due_day <= closing_day:
        y, m = add_months(y, m, 1)
    return f"{y:04d}-{m:02d}"


def _stored_or_date_ym(tx: Transaction) -> str:
    stmt = tx.statement_month
    if stmt and _YM_RE.match(stmt):
        return stmt
    return tx.transaction_date.strftime("%Y-%m")


_OPEN_BILL_MAX_DAYS = 35


def _append_open_bill_window(windows: list[tuple[date, date, str]]) -> None:
    """Append the CURRENT (still open) bill's window, inferred.

    The provider lists only ISSUED bills in ``GET /bills`` and tags only
    their purchases, so the bill currently accruing purchases is
    invisible until it closes — its purchases would fall back to the
    fixed-day profile and land in the wrong month (the exact failure
    PR #40 set out to fix). Card bills are monthly and contiguous: the
    open bill starts the day after the latest known window ends and is
    due one month after the latest known bill. The inferred window is
    capped at 35 days — real cycles run 28–32 days, so the cap covers
    closing-day drift without swallowing the following cycle; anything
    later falls back to the PR #39 rules. As soon as the provider lists
    the real bill, its real window takes over and the inference moves
    to the next cycle.
    """
    if not windows:
        return
    _lo, hi, ym = windows[-1]
    windows.append(
        (hi + timedelta(days=1), hi + timedelta(days=_OPEN_BILL_MAX_DAYS), shift_ym(ym, 1))
    )


class DisplayMonthResolver:
    """Resolves display months for one user's transactions.

    Built once per request from the user's accounts and active
    credit-card profiles; then applied per transaction in Python
    aggregations.
    """

    def __init__(
        self,
        card_profiles: dict[UUID, tuple[int, int]],
        credit_card_account_ids: set[UUID],
        bill_due_months: Optional[dict[tuple[UUID, str], str]] = None,
        bill_windows: Optional[dict[UUID, list[tuple[date, date, str]]]] = None,
    ) -> None:
        # account_id -> (closing_day, due_day)
        self.card_profiles = card_profiles
        self.credit_card_account_ids = credit_card_account_ids
        # (account_id, provider bill id) -> due month "YYYY-MM"
        self.bill_due_months = bill_due_months or {}
        # account_id -> [(window_start, window_end, due_ym)] sorted by
        # window_end: the purchase window of each known bill.
        self.bill_windows = bill_windows or {}

    @classmethod
    def from_db(cls, db: Session, user_id: UUID) -> "DisplayMonthResolver":
        accounts = (
            db.query(Account)
            .filter(
                Account.user_id == user_id,
                Account.deleted_at.is_(None),
                Account.type == AccountType.CREDIT_CARD,
            )
            .all()
        )
        cc_ids = {a.id for a in accounts}
        profiles: dict[UUID, tuple[int, int]] = {}
        if cc_ids:
            cards = (
                db.query(CreditCard)
                .filter(
                    CreditCard.user_id == user_id,
                    CreditCard.deleted_at.is_(None),
                    CreditCard.is_active.is_(True),
                    CreditCard.account_id.in_(cc_ids),
                )
                .all()
            )
            for card in cards:
                if card.account_id is not None and card.closing_day and card.due_day:
                    profiles[card.account_id] = (int(card.closing_day), int(card.due_day))
        bill_due_months, bill_windows = cls._load_bills(db, user_id, cc_ids)
        return cls(profiles, cc_ids, bill_due_months, bill_windows)

    @staticmethod
    def _load_bills(
        db: Session, user_id: UUID, cc_ids: set[UUID]
    ) -> tuple[dict[tuple[UUID, str], str], dict[UUID, list[tuple[date, date, str]]]]:
        """Provider bills + purchase windows for the user's card accounts.

        A bill is usable only when the provider reported its due date.
        Windows start from the spans stored at sync time and are
        expanded here with every bill-tagged transaction/pending in the
        database, so a resolver built right after an approval already
        sees the freshest tags.
        """
        bill_due_months: dict[tuple[UUID, str], str] = {}
        bill_windows: dict[UUID, list[tuple[date, date, str]]] = {}
        if not cc_ids:
            return bill_due_months, bill_windows
        try:
            return DisplayMonthResolver._load_bills_inner(db, user_id, cc_ids)
        except Exception:  # noqa: BLE001 — bills are an enhancement; any
            # failure must degrade to the PR #39 rules, never break a report.
            logger.exception("Failed to load card bills for display-month resolver")
            return {}, {}

    @staticmethod
    def _load_bills_inner(
        db: Session, user_id: UUID, cc_ids: set[UUID]
    ) -> tuple[dict[tuple[UUID, str], str], dict[UUID, list[tuple[date, date, str]]]]:
        bill_due_months: dict[tuple[UUID, str], str] = {}
        bill_windows: dict[UUID, list[tuple[date, date, str]]] = {}
        ensure_card_bills_schema()
        bills = (
            db.query(OFCardBill)
            .filter(
                OFCardBill.user_id == user_id,
                OFCardBill.mony_account_id.in_(cc_ids),
                OFCardBill.due_date.isnot(None),
            )
            .all()
        )
        spans: dict[tuple[UUID, str], list[Optional[date]]] = {}
        for bill in bills:
            key = (bill.mony_account_id, bill.external_bill_id)
            bill_due_months[key] = bill.due_date.strftime("%Y-%m")
            spans[key] = [bill.window_start, bill.window_end]

        def _tag(account_id: Optional[UUID], meta: Any, when: Optional[date]) -> None:
            if account_id is None or when is None or not isinstance(meta, dict):
                return
            bid = meta.get("bill_id")
            if not bid:
                return
            span = spans.get((account_id, str(bid)))
            if span is None:
                return
            if span[0] is None or when < span[0]:
                span[0] = when
            if span[1] is None or when > span[1]:
                span[1] = when

        tagged_txs = (
            db.query(Transaction)
            .filter(
                Transaction.user_id == user_id,
                Transaction.account_id.in_(cc_ids),
                Transaction.deleted_at.is_(None),
            )
            .all()
        )
        for tx in tagged_txs:
            _tag(tx.account_id, tx.origin_metadata, tx.transaction_date)
        tagged_pendings = (
            db.query(OFPendingTransaction)
            .filter(
                OFPendingTransaction.user_id == user_id,
                OFPendingTransaction.mony_account_id.in_(cc_ids),
            )
            .all()
        )
        for pending in tagged_pendings:
            _tag(pending.mony_account_id, pending.origin_metadata, pending.transaction_date)

        for (account_id, _bid), (lo, hi) in spans.items():
            if lo is None or hi is None:
                continue
            due_ym = bill_due_months[(account_id, _bid)]
            bill_windows.setdefault(account_id, []).append((lo, hi, due_ym))
        for account_id in bill_windows:
            bill_windows[account_id].sort(key=lambda w: w[1])
            _append_open_bill_window(bill_windows[account_id])
        return bill_due_months, bill_windows

    def _bill_month(self, tx: Transaction) -> Optional[str]:
        """Due month of the provider bill that owns this purchase.

        Exact tag first (the bank assigned this very purchase to a
        bill); then the purchase-window calendar: a date belongs to the
        first bill whose window ends on/after it, provided it is not
        before the earliest known window — dates in the gap between two
        consecutive bills belong to the later bill (they were charged
        after the earlier bill's last tagged purchase, i.e. after it
        closed). Outside every known window: ``None`` (caller falls
        back to the PR #39 rules).
        """
        meta = tx.origin_metadata
        if isinstance(meta, dict):
            bid = meta.get("bill_id")
            if bid:
                ym = self.bill_due_months.get((tx.account_id, str(bid)))
                if ym is not None:
                    return ym
        spans = self.bill_windows.get(tx.account_id)
        if not spans or tx.transaction_date is None:
            return None
        d = tx.transaction_date
        prev_end: Optional[date] = None
        for lo, hi, ym in spans:
            if d > hi:
                prev_end = hi
                continue
            if prev_end is None and d < lo:
                return None  # before the earliest known bill window
            return ym
        return None

    def is_card_charge(self, tx: Transaction) -> bool:
        """True only for real credit-card purchases/charges (PR #35:
        legacy rows without an explicit payment method on a card
        account count as charges; Pix, boleto, debit or transfer rows
        on the account do not)."""
        if tx.account_id not in self.credit_card_account_ids:
            return False
        if tx.type not in _CARD_CHARGE_TYPES:
            return False
        return (tx.payment_method or "credit_card") == "credit_card"

    def display_month(self, tx: Transaction) -> str:
        if self.is_card_charge(tx):
            bill_ym = self._bill_month(tx)
            if bill_ym is not None:
                return bill_ym
            if (tx.source or "") in SHEET_SOURCES:
                # Born with the sheet (due) month already stored; never
                # shift a sheet row a second time.
                return _stored_or_date_ym(tx)
            profile = self.card_profiles.get(tx.account_id)
            if profile is not None and tx.transaction_date is not None:
                closing_day, due_day = profile
                return invoice_due_ym(tx.transaction_date, closing_day, due_day)
            return _stored_or_date_ym(tx)
        # Everything else — Pix, boleto, transfer, debit, income, any
        # non-card movement — stays in the month it was made. A stored
        # statement_month never migrates it.
        return tx.transaction_date.strftime("%Y-%m")


def display_month(tx: Transaction, resolver: DisplayMonthResolver) -> str:
    return resolver.display_month(tx)
