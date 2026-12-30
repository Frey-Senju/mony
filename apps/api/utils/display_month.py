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
  - Sheet-originated rows (``sheet_mirror`` / ``spreadsheet``) keep their
    stored ``statement_month``: the mirror already writes the sheet
    month, which IS the due month. Recomputing from the purchase date
    would shift them a second time (e.g. a January sheet row pushed
    into February).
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
import re
from datetime import date
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from database.models import Account, AccountType, CreditCard, Transaction, TransactionType

_YM_RE = re.compile(r"^\d{4}-\d{2}$")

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
    ) -> None:
        # account_id -> (closing_day, due_day)
        self.card_profiles = card_profiles
        self.credit_card_account_ids = credit_card_account_ids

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
        return cls(profiles, cc_ids)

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
