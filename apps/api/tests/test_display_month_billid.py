"""
Bill-id display-month resolution (user decision, 2026-12-30):

A card purchase belongs to the month its REAL invoice is due. Real
closings move month to month (Bradesco Visa closed on 27/11 in the
cycle due 10/12/2026, not on the profile's fixed day 29; XP closed
around 08/12 in the cycle due 15/12/2026, not on day 15), so the
closing/due-day profile misplaces boundary purchases. The provider
(Pluggy, Open Finance connectors) tags every card transaction with the
bill it belongs to (``creditCardMetadata.billId``) and reports each
bill's due date via ``GET /bills`` — the resolver trusts that, in this
order:

1. the purchase's own stored bill id -> that bill's due month;
2. the purchase date inside a known bill's purchase window -> that
   bill's due month;
3. the PR #39 fallback (other rows use the closing/due profile).

Sheet-originated rows are NOT governed by this order: since the
user's correction later on 2026-12-30 ("a planilha é o guia oficial"),
a row that exists in a spreadsheet tab displays in the tab month —
see test_display_month_sheet_wins.py. The bill cases below therefore
use Open Finance rows (no sheet counterpart) only.

Cases below mirror the production reconciliation of 2026-12-30.
"""

import asyncio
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
    OFCardBill,
    OFLinkedAccount,
    OFPendingTransaction,
    Transaction,
    TransactionType,
    User,
)
from routes.open_finance_pluggy import (
    _enrich_bill_ids,
    _parse_pluggy_tx,
    _sync_pluggy_card_bills,
)
from utils.display_month import DisplayMonthResolver


VISA = uuid4()
XP = uuid4()

VISA_BILL_DEC = "bill-visa-due-2026-12-10"
VISA_BILL_JAN = "bill-visa-due-2027-01-10"
XP_BILL_DEC = "bill-xp-due-2026-12-15"
XP_BILL_JAN = "bill-xp-due-2027-01-15"


def _resolver() -> DisplayMonthResolver:
    return DisplayMonthResolver(
        # Profiles intentionally keep the (wrong at the boundary) fixed
        # days: Visa 29/10, XP 15/22. Bills must override them.
        card_profiles={VISA: (29, 10), XP: (15, 22)},
        credit_card_account_ids={VISA, XP},
        bill_due_months={
            (VISA, VISA_BILL_DEC): "2026-12",
            (VISA, VISA_BILL_JAN): "2027-01",
            (XP, XP_BILL_DEC): "2026-12",
            (XP, XP_BILL_JAN): "2027-01",
        },
        bill_windows={
            # Visa cycle due 10/12 closed 27/11 (real), purchases
            # 28/10..27/11; cycle due 10/01/2027: purchases 28/11..28/12.
            VISA: [
                (date(2026, 10, 28), date(2026, 11, 27), "2026-12"),
                (date(2026, 11, 28), date(2026, 12, 28), "2027-01"),
            ],
            # XP cycle due 15/12 closed ~08/12, purchases ..06/12 in the
            # observed window; cycle due 15/01/2027: purchases 09/12..28/12.
            XP: [
                (date(2026, 11, 9), date(2026, 12, 6), "2026-12"),
                (date(2026, 12, 9), date(2026, 12, 28), "2027-01"),
            ],
        },
    )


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
# 1. The purchase's own bill id wins
# ---------------------------------------------------------------------------


def test_bill_id_beats_fixed_profile_at_the_boundary():
    # Bought 28/11: the fixed profile (closing 29) puts it on the bill
    # due 10/12, but the real closing was 27/11 — the bank tagged it
    # with the January bill.
    tx = _tx(
        VISA,
        transaction_date=date(2026, 11, 28),
        statement_month="2026-11",
        origin_metadata={"bill_id": VISA_BILL_JAN},
    )
    assert _resolver().display_month(tx) == "2027-01"


def test_unknown_bill_id_falls_through_to_window():
    tx = _tx(
        VISA,
        transaction_date=date(2026, 12, 20),
        origin_metadata={"bill_id": "bill-not-synced-yet"},
    )
    assert _resolver().display_month(tx) == "2027-01"


# ---------------------------------------------------------------------------
# 2. Sheet rows NEVER follow bill windows (user correction, 2026-12-30:
# the spreadsheet is the official guide; the invoice rule applies only
# to purchases that exist in no tab). PRs #40–#43 originally placed
# mirror rows on their real bill; that moved 62 December-tab items
# (R$ 5.274,61) into January and the user rejected the divergence.
# ---------------------------------------------------------------------------


def test_mirror_row_inside_window_keeps_tab_month():
    # The 55 Visa mirror purchases of the December tab: stored with the
    # tab month, all inside the January bill's window — they stay in
    # December, because they ARE in the December tab.
    tx = _tx(VISA, source="sheet_mirror", transaction_date=date(2026, 12, 15))
    assert _resolver().display_month(tx) == "2026-12"


def test_mirror_row_on_real_closing_day_keeps_tab_month():
    # 27/11 was the real closing day of the December Visa bill, but a
    # mirror row stored with the November tab month stays in November.
    tx = _tx(
        VISA,
        source="sheet_mirror",
        transaction_date=date(2026, 11, 27),
        statement_month="2026-11",
    )
    assert _resolver().display_month(tx) == "2026-11"


def test_gap_date_belongs_to_the_next_bill():
    # 07/12 and 08/12 sit between the two XP windows: charged after the
    # December bill's last tagged purchase, so they belong to January's.
    # (Open Finance rows — no sheet counterpart — keep the bill rule.)
    for day in (7, 8):
        tx = _tx(XP, transaction_date=date(2026, 12, day))
        assert _resolver().display_month(tx) == "2027-01"


def test_xp_firm_items_of_the_december_tab_stay_in_december():
    # Clube Livelo 09/12, Manual 17/12 and 28/12, Clube iFood 19/12:
    # confirmed on the official XP invoice due 15/01/2027, but they sit
    # in the spreadsheet's December tab — the tab governs.
    for day in (9, 17, 19, 28):
        tx = _tx(XP, source="sheet_mirror", transaction_date=date(2026, 12, day))
        assert _resolver().display_month(tx) == "2026-12", day


def test_xp_items_of_the_december_bill_stay_in_december():
    for day in (6,):
        tx = _tx(XP, source="sheet_mirror", transaction_date=date(2026, 12, day))
        assert _resolver().display_month(tx) == "2026-12", day


# ---------------------------------------------------------------------------
# 3. Outside every known window: PR #39 fallback, unchanged
# ---------------------------------------------------------------------------


def test_mirror_row_after_last_window_keeps_stored_month():
    # Amaflor installment 2/2: mirror row dated at its January hit
    # date, stored with the January sheet month — after the last known
    # window, so the stored month governs (never shifted twice).
    tx = _tx(
        XP,
        source="sheet_mirror",
        transaction_date=date(2027, 1, 6),
        statement_month="2027-01",
    )
    assert _resolver().display_month(tx) == "2027-01"


def test_mirror_row_before_first_window_keeps_stored_month():
    tx = _tx(
        VISA,
        source="sheet_mirror",
        transaction_date=date(2026, 9, 12),
        statement_month="2026-11",
    )
    assert _resolver().display_month(tx) == "2026-11"


def test_of_row_outside_windows_still_uses_profile():
    # A January purchase beyond every synced bill: profile decides,
    # exactly like PR #39 (Visa closing 29/due 10 -> February bill).
    tx = _tx(VISA, transaction_date=date(2027, 1, 15), statement_month="2027-01")
    assert _resolver().display_month(tx) == "2027-02"


def test_non_card_charge_ignores_bills():
    tx = _tx(
        VISA,
        payment_method="pix",
        transaction_date=date(2026, 12, 15),
        origin_metadata={"bill_id": VISA_BILL_JAN},
    )
    assert _resolver().display_month(tx) == "2026-12"


# ---------------------------------------------------------------------------
# Pluggy parsing: the bill id survives
# ---------------------------------------------------------------------------


def test_parse_pluggy_tx_preserves_uuid_bill_id():
    raw = {
        "id": "tx-1",
        "description": "LOJA EXEMPLO",
        "amount": -50.0,
        "date": "2026-11-28T10:00:00Z",
        "currencyCode": "BRL",
        "type": "DEBIT",
        "paymentData": {"paymentMethod": "CREDIT_CARD"},
        "creditCardMetadata": {
            "billId": "9b2f8c1e-0000-4000-8000-aaaaaaaaaaaa",
            "installmentNumber": 1,
            "totalInstallments": 3,
        },
    }
    parsed = _parse_pluggy_tx(raw, is_credit_card=True)
    assert parsed["bill_id"] == "9b2f8c1e-0000-4000-8000-aaaaaaaaaaaa"
    assert parsed["installment_number"] == 1
    assert parsed["installment_total"] == 3
    # Stored statement month stays the purchase month (the resolver
    # ignores it for OF rows); only the sandbox "YYYY-MM" bill id maps
    # onto it, as before.
    assert parsed["statement_month"] == "2026-11"


def test_parse_pluggy_tx_without_metadata_has_no_bill_id():
    raw = {
        "id": "tx-2",
        "description": "UBER",
        "amount": -20.0,
        "date": "2026-12-01T10:00:00Z",
        "type": "DEBIT",
    }
    parsed = _parse_pluggy_tx(raw, is_credit_card=True)
    assert parsed["bill_id"] is None


# ---------------------------------------------------------------------------
# DB level: bills sync, enrichment, resolver built from the database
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
        id=uuid4(), email="billid@mony.test", full_name="Bill Id",
        password_hash="x",
    )
    db.add(user)
    db.commit()
    return db, user


def _seed_card(db, user):
    acct = Account(
        id=uuid4(), user_id=user.id, name="MeuPluggy · VISA INFINITE (4082)",
        type=AccountType.CREDIT_CARD, balance=0, is_default=False,
    )
    db.add(acct)
    linked = OFLinkedAccount(
        id=uuid4(), user_id=user.id, consent_id=uuid4(),
        institution_id=uuid4(), external_account_id="pluggy-acct-4082",
        account_type="credit_card", account_number_last4="4082",
        provider="pluggy", external_item_id="item-1",
        mony_account_id=acct.id,
    )
    db.add(linked)
    db.commit()
    return acct, linked


def test_bills_sync_upserts_and_expands_windows(monkeypatch):
    db, user = _make_db()
    acct, linked = _seed_card(db, user)

    async def fake_bills(account_id):
        return [
            {"id": VISA_BILL_JAN, "dueDate": "2027-01-10", "totalAmount": 9100.55,
             "minimumPaymentAmount": 455.0},
        ]

    monkeypatch.setattr(
        "routes.open_finance_pluggy.fetch_pluggy_bills", fake_bills
    )
    parsed = [
        {"bill_id": VISA_BILL_JAN, "transaction_date": date(2026, 11, 28)},
        {"bill_id": VISA_BILL_JAN, "transaction_date": date(2026, 12, 28)},
        {"bill_id": VISA_BILL_DEC, "transaction_date": date(2026, 11, 27)},
        {"bill_id": None, "transaction_date": date(2026, 12, 1)},
    ]
    count = asyncio.run(
        _sync_pluggy_card_bills(
            db, linked=linked, mony_account=acct,
            pluggy_account_id="pluggy-acct-4082", parsed=parsed,
        )
    )
    assert count == 2
    bills = {b.external_bill_id: b for b in db.query(OFCardBill).all()}
    jan = bills[VISA_BILL_JAN]
    assert jan.due_date == date(2027, 1, 10)
    assert jan.total_amount == Decimal("9100.55")
    assert jan.window_start == date(2026, 11, 28)
    assert jan.window_end == date(2026, 12, 28)
    # Tag-only bill: window recorded, due date still unknown.
    dec = bills[VISA_BILL_DEC]
    assert dec.due_date is None
    assert dec.window_start == dec.window_end == date(2026, 11, 27)


def test_enrich_bill_ids_updates_pendings_and_transactions():
    db, user = _make_db()
    acct, linked = _seed_card(db, user)
    pending = OFPendingTransaction(
        id=uuid4(), user_id=user.id, linked_account_id=linked.id,
        mony_account_id=acct.id, external_id="ext-p-1", dedup_hash="h1",
        type=TransactionType.EXPENSE, amount=Decimal("63.86"),
        description="RMA COMERCIO", transaction_date=date(2026, 11, 28),
        statement_month="2026-11", status="rejected",
        origin_metadata={"provider": "pluggy"},
    )
    tx = Transaction(
        id=uuid4(), user_id=user.id, account_id=acct.id,
        type=TransactionType.EXPENSE, amount=Decimal("91.70"),
        description="WELLHUB", transaction_date=date(2026, 11, 28),
        statement_month="2026-11", payment_method="credit_card",
        source="open_finance", external_id="ext-t-1",
        origin_metadata={"provider": "pluggy"},
    )
    db.add_all([pending, tx])
    db.commit()

    parsed = [
        {"external_id": "ext-p-1", "bill_id": VISA_BILL_JAN},
        {"external_id": "ext-t-1", "bill_id": VISA_BILL_JAN},
        {"external_id": "ext-absent", "bill_id": VISA_BILL_JAN},
    ]
    changed = _enrich_bill_ids(db, uid=user.id, mony_account_id=acct.id, parsed=parsed)
    assert changed == 2
    db.refresh(pending)
    db.refresh(tx)
    assert pending.origin_metadata["bill_id"] == VISA_BILL_JAN
    assert tx.origin_metadata["bill_id"] == VISA_BILL_JAN
    # Idempotent: a second pass changes nothing.
    assert _enrich_bill_ids(db, uid=user.id, mony_account_id=acct.id, parsed=parsed) == 0


def test_resolver_from_db_uses_bills_and_tags():
    db, user = _make_db()
    acct, linked = _seed_card(db, user)
    db.add_all([
        OFCardBill(
            id=uuid4(), user_id=user.id, linked_account_id=linked.id,
            mony_account_id=acct.id, external_bill_id=VISA_BILL_DEC,
            due_date=date(2026, 12, 10),
            window_start=date(2026, 10, 28), window_end=date(2026, 11, 27),
        ),
        OFCardBill(
            id=uuid4(), user_id=user.id, linked_account_id=linked.id,
            mony_account_id=acct.id, external_bill_id=VISA_BILL_JAN,
            due_date=date(2027, 1, 10),
            window_start=date(2026, 11, 28), window_end=date(2026, 12, 20),
        ),
    ])
    tagged = Transaction(
        id=uuid4(), user_id=user.id, account_id=acct.id,
        type=TransactionType.EXPENSE, amount=Decimal("10.00"),
        description="LAST JAN PURCHASE", transaction_date=date(2026, 12, 28),
        statement_month="2026-12", payment_method="credit_card",
        source="open_finance", external_id="ext-late",
        origin_metadata={"bill_id": VISA_BILL_JAN},
    )
    mirror = Transaction(
        id=uuid4(), user_id=user.id, account_id=acct.id,
        type=TransactionType.EXPENSE, amount=Decimal("20.00"),
        description="MIRROR DEC PURCHASE", transaction_date=date(2026, 12, 22),
        statement_month="2026-12", payment_method="credit_card",
        source="sheet_mirror", external_id="sheet-1",
    )
    db.add_all([tagged, mirror])
    db.commit()

    resolver = DisplayMonthResolver.from_db(db, user.id)
    # The tagged transaction resolves by its own bill id...
    assert resolver.display_month(tagged) == "2027-01"
    # ...but the mirror row of 22/12 keeps its tab month (stored
    # 2026-12): sheet rows never follow bill windows (2026-12-30).
    assert resolver.display_month(mirror) == "2026-12"


# ---------------------------------------------------------------------------
# Open-bill due inference (tag-only bills missing from GET /bills)
# ---------------------------------------------------------------------------

from routes.open_finance_pluggy import _add_one_month, _infer_open_bill_dues


def test_add_one_month_year_rollover_and_clamp():
    assert _add_one_month(date(2026, 12, 10)) == date(2027, 1, 10)
    assert _add_one_month(date(2026, 1, 31)) == date(2026, 2, 28)


def test_infer_open_bill_due_visa_january():
    known = [(date(2026, 10, 28), date(2026, 11, 27), date(2026, 12, 10))]
    unknown = [(date(2026, 11, 28), date(2026, 12, 28))]
    assert _infer_open_bill_dues(known, unknown) == [date(2027, 1, 10)]


def test_infer_open_bill_due_xp_january():
    known = [(date(2026, 11, 16), date(2026, 12, 6), date(2026, 12, 15))]
    unknown = [(date(2026, 12, 9), date(2026, 12, 28))]
    assert _infer_open_bill_dues(known, unknown) == [date(2027, 1, 15)]


def test_infer_open_bill_overlap_is_ambiguous():
    known = [(date(2026, 10, 28), date(2026, 11, 27), date(2026, 12, 10))]
    unknown = [(date(2026, 11, 10), date(2026, 12, 5))]
    assert _infer_open_bill_dues(known, unknown) == [None]


def test_infer_open_bill_without_preceding_bill():
    known = [(date(2026, 10, 28), date(2026, 11, 27), date(2026, 12, 10))]
    unknown = [(date(2026, 9, 5), date(2026, 9, 27))]
    assert _infer_open_bill_dues(known, unknown) == [None]


def test_infer_open_bill_chains_two_unlisted_bills():
    known = [(date(2026, 10, 28), date(2026, 11, 27), date(2026, 12, 10))]
    unknown = [
        (date(2027, 1, 5), date(2027, 1, 27)),
        (date(2026, 11, 28), date(2026, 12, 28)),
    ]
    assert _infer_open_bill_dues(known, unknown) == [
        date(2027, 2, 10),
        date(2027, 1, 10),
    ]


# ---------------------------------------------------------------------------
# Open (not yet issued) bill: inferred window in the resolver
# ---------------------------------------------------------------------------


def test_resolver_from_db_open_bill_window():
    """Only the December bill is known (the January bill is still open:
    the provider has not listed it and tagged nothing to it). Purchases
    after the December window belong to the open bill, due in January;
    purchases beyond the 35-day cap keep the fallback."""
    db, user = _make_db()
    acct, linked = _seed_card(db, user)
    db.add(
        OFCardBill(
            id=uuid4(), user_id=user.id, linked_account_id=linked.id,
            mony_account_id=acct.id, external_bill_id=VISA_BILL_DEC,
            due_date=date(2026, 12, 10),
            window_start=date(2026, 10, 28), window_end=date(2026, 11, 27),
        )
    )
    mirror_dec = Transaction(
        id=uuid4(), user_id=user.id, account_id=acct.id,
        type=TransactionType.EXPENSE, amount=Decimal("44.99"),
        description="MIRROR OPEN-BILL PURCHASE",
        transaction_date=date(2026, 12, 15),
        statement_month="2026-12", payment_method="credit_card",
        source="sheet_mirror", external_id="sheet-open-1",
    )
    of_nov28 = Transaction(
        id=uuid4(), user_id=user.id, account_id=acct.id,
        type=TransactionType.EXPENSE, amount=Decimal("63.86"),
        description="OF PURCHASE 28/11 UNTAGGED",
        transaction_date=date(2026, 11, 28),
        statement_month="2026-11", payment_method="credit_card",
        source="open_finance", external_id="ext-open-1",
        origin_metadata={"provider": "pluggy"},
    )
    mirror_far = Transaction(
        id=uuid4(), user_id=user.id, account_id=acct.id,
        type=TransactionType.EXPENSE, amount=Decimal("10.00"),
        description="MIRROR FAR FUTURE",
        transaction_date=date(2027, 3, 1),
        statement_month="2027-03", payment_method="credit_card",
        source="sheet_mirror", external_id="sheet-open-2",
    )
    db.add_all([mirror_dec, of_nov28, mirror_far])
    db.commit()

    resolver = DisplayMonthResolver.from_db(db, user.id)
    # The mirror row keeps its tab month even inside the inferred open
    # window (sheet wins, 2026-12-30); the untagged OF purchase of
    # 28/11 has no sheet counterpart, so the inferred open window puts
    # it on the January bill.
    assert resolver.display_month(mirror_dec) == "2026-12"
    assert resolver.display_month(of_nov28) == "2027-01"
    # Beyond the cap: PR #39 fallback (sheet row keeps its stored month).
    assert resolver.display_month(mirror_far) == "2027-03"
