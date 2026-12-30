"""
Sheet-wins display-month resolution (user correction, 2026-12-30).

The spreadsheet "Economias & Organizações" is the official guide for
the month of every entry: a transaction that exists in a tab displays
in THAT tab's month. The invoice machinery (bill id / bill windows /
closing-day profile, PRs #39–#43) applies only to card purchases that
exist in no tab.

Resolution order implemented in ``DisplayMonthResolver.display_month``:

1. sheet-originated rows (``sheet_mirror`` / ``spreadsheet``) -> their
   stored tab month, on every account type;
2. Open Finance card charges with a sheet counterpart -> the tab month
   (sheet anchor match, then a stored month that differs from the
   purchase month — a sheet calibration written at reconciliation);
3. everything else card-shaped -> the invoice rule, unchanged.

Cases mirror the production reconciliation of 2026-12-30 (Visa 4082
profile closing 29 / due 10; the December Visa bill closed 27/11).
"""

from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.base import Base
from database.models import (
    Account,
    AccountType,
    Transaction,
    TransactionType,
    User,
)
from utils.display_month import DisplayMonthResolver

VISA = uuid4()
CHECKING = uuid4()

VISA_BILL_JAN = "bill-visa-due-2027-01-10"


def _resolver(**overrides) -> DisplayMonthResolver:
    kwargs = dict(
        card_profiles={VISA: (29, 10)},
        credit_card_account_ids={VISA},
        bill_due_months={(VISA, VISA_BILL_JAN): "2027-01"},
        bill_windows={
            VISA: [
                (date(2026, 10, 28), date(2026, 11, 27), "2026-12"),
                (date(2026, 11, 28), date(2026, 12, 28), "2027-01"),
            ]
        },
        sheet_anchors={},
    )
    kwargs.update(overrides)
    return DisplayMonthResolver(**kwargs)


def _tx(account_id, **kw) -> Transaction:
    base = dict(
        user_id=uuid4(),
        account_id=account_id,
        type=TransactionType.EXPENSE,
        amount=Decimal("100.00"),
        description="tx",
        transaction_date=date(2026, 12, 15),
        statement_month="2026-12",
        payment_method="credit_card",
        source="open_finance",
    )
    base.update(kw)
    return Transaction(**base)


# ---------------------------------------------------------------------------
# 1. Sheet rows keep the tab month everywhere
# ---------------------------------------------------------------------------


def test_sheet_row_on_checking_with_october_date_shows_in_tab_month():
    # KREA AI / POP LAB AI / OPEN AI rows: Pix on the Sofisa checking
    # account, October movement dates, November tab (stored month).
    tx = _tx(
        CHECKING,
        payment_method="pix",
        source="spreadsheet",
        transaction_date=date(2026, 10, 25),
        statement_month="2026-11",
        description="KREA AI",
    )
    assert _resolver().display_month(tx) == "2026-11"


def test_sheet_card_row_without_stored_month_falls_back_to_date_month():
    tx = _tx(
        VISA,
        source="sheet_mirror",
        transaction_date=date(2026, 12, 15),
        statement_month=None,
    )
    assert _resolver().display_month(tx) == "2026-12"


# ---------------------------------------------------------------------------
# 2. Sheet anchors pull an Open Finance charge to the tab month
# ---------------------------------------------------------------------------


def test_anchor_beats_bill_tag():
    # Google One pattern: bought 28/10, the bank put it on the bill due
    # 10/12 — and the spreadsheet's December tab carries the same
    # purchase (sheet date 27/10). The tab month and the bill agree
    # here; use a January-tagged variant to prove the anchor wins.
    resolver = _resolver(
        sheet_anchors={
            VISA: [(96.99, "GOOGLE ONE", date(2026, 10, 27), "2026-12")]
        }
    )
    tx = _tx(
        VISA,
        amount=Decimal("96.99"),
        description="Google One",
        transaction_date=date(2026, 10, 28),
        statement_month="2026-10",
        origin_metadata={"bill_id": VISA_BILL_JAN},
    )
    assert resolver.display_month(tx) == "2026-12"


def test_anchor_requires_equal_amount():
    resolver = _resolver(
        sheet_anchors={
            VISA: [(248.00, "POSTO FIGUEIRA VELHA", date(2026, 10, 8), "2026-11")]
        }
    )
    tx = _tx(
        VISA,
        amount=Decimal("248.05"),
        description="Posto Figueira Velha",
        transaction_date=date(2026, 10, 9),
        statement_month="2026-10",
    )
    # 5 cents off: not the same purchase for the resolver (the profile
    # still lands it in November, the tab month, by the invoice rule).
    assert resolver.display_month(tx) == "2026-11"


def test_anchor_requires_date_within_three_days():
    resolver = _resolver(
        sheet_anchors={
            VISA: [(50.00, "VELOE", date(2026, 12, 10), "2026-12")]
        }
    )
    tx = _tx(
        VISA,
        amount=Decimal("50.00"),
        description="Veloe",
        transaction_date=date(2026, 12, 20),
        statement_month="2026-12",
    )
    # Anchor 10 days away: no match; the bill window decides (January).
    assert resolver.display_month(tx) == "2027-01"


def test_anchor_requires_similar_description():
    resolver = _resolver(
        sheet_anchors={
            VISA: [(50.00, "VELOE", date(2026, 12, 19), "2026-12")]
        }
    )
    tx = _tx(
        VISA,
        amount=Decimal("50.00"),
        description="Posto Central",
        transaction_date=date(2026, 12, 20),
        statement_month="2026-12",
    )
    assert resolver.display_month(tx) == "2027-01"


def test_installment_anchor_date_never_matches_later_installments():
    # Justos pattern: the sheet anchors every installment on the FIRST
    # purchase date (14/10). Installment 3/10 charged 15/12 sits months
    # away from its anchor, so it keeps the invoice rule -> January,
    # which is also where the January tab carries it.
    resolver = _resolver(
        sheet_anchors={
            VISA: [(254.54, "JUSTOS SEGURO", date(2026, 10, 14), "2027-01")]
        }
    )
    tx = _tx(
        VISA,
        amount=Decimal("254.54"),
        description="Justos Seguros",
        transaction_date=date(2026, 12, 15),
        statement_month="2026-12",
        installment_number=3,
        installment_total=10,
    )
    assert resolver.display_month(tx) == "2027-01"


# ---------------------------------------------------------------------------
# 3. Stored-month calibration (dedup-skipped OF rows) beats the bill
# ---------------------------------------------------------------------------


def test_calibrated_stored_month_beats_bill_tag():
    # RMA / Wellhub pattern: purchases of 28/11 tagged by the bank to
    # the January bill, but the spreadsheet carries them in the
    # December tab and reconciliation stored 2026-12 on the OF rows
    # (the mirror dedup-skipped its own rows against them).
    for desc in ("RMA COMÉRCIO DE ALIMENTOS", "WELLHUB"):
        tx = _tx(
            VISA,
            description=desc,
            transaction_date=date(2026, 11, 28),
            statement_month="2026-12",
            origin_metadata={"bill_id": VISA_BILL_JAN},
        )
        assert _resolver().display_month(tx) == "2026-12", desc


def test_stored_purchase_month_does_not_trigger_calibration():
    # The sync stores the purchase month: stored == purchase month is
    # NOT a calibration, so the bill tag still governs.
    tx = _tx(
        VISA,
        transaction_date=date(2026, 11, 28),
        statement_month="2026-11",
        origin_metadata={"bill_id": VISA_BILL_JAN},
    )
    assert _resolver().display_month(tx) == "2027-01"


# ---------------------------------------------------------------------------
# 4. from_db loads anchors from real sheet rows
# ---------------------------------------------------------------------------


def _make_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()
    user = User(
        id=uuid4(), email="sheetwins@mony.test", full_name="Sheet Wins",
        password_hash="x",
    )
    db.add(user)
    db.commit()
    return db, user


def test_resolver_from_db_anchor_pulls_of_charge_to_tab_month():
    db, user = _make_db()
    acct = Account(
        id=uuid4(), user_id=user.id, name="MeuPluggy · VISA INFINITE (4082)",
        type=AccountType.CREDIT_CARD, balance=0, is_default=False,
    )
    db.add(acct)
    db.commit()
    mirror = Transaction(
        id=uuid4(), user_id=user.id, account_id=acct.id,
        type=TransactionType.EXPENSE, amount=Decimal("96.99"),
        description="GOOGLE ONE", transaction_date=date(2026, 12, 27),
        original_purchase_date=date(2026, 10, 27),
        statement_month="2026-12", payment_method="credit_card",
        source="sheet_mirror", external_id="sheet-gone",
    )
    of_tx = Transaction(
        id=uuid4(), user_id=user.id, account_id=acct.id,
        type=TransactionType.EXPENSE, amount=Decimal("96.99"),
        description="Google One", transaction_date=date(2026, 10, 28),
        statement_month="2026-10", payment_method="credit_card",
        source="open_finance", external_id="ext-gone",
    )
    db.add_all([mirror, of_tx])
    db.commit()

    resolver = DisplayMonthResolver.from_db(db, user.id)
    # The mirror row's anchor (original purchase date 27/10, tab month
    # 2026-12) identifies the OF charge of 28/10 as the same purchase.
    assert resolver.display_month(of_tx) == "2026-12"
    assert resolver.display_month(mirror) == "2026-12"
