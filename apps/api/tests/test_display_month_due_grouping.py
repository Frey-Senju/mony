"""
Display-month grouping (user decision, 2026-12-29):

ONLY credit-card purchases are reported in the month their invoice is
DUE. Everything else — Pix, boleto, transfers, debit, income — stays in
the month of the movement itself and never migrates, even when a stored
``statement_month`` says otherwise, and even for Pix posted on a
credit-card account or mirrored from the spreadsheet.

Card profile used in most tests mirrors the production Bradesco Visa
Infinite: closing_day=29, due_day=10 (a purchase on Nov 28 falls on the
invoice due Dec 10; a purchase on Nov 29 falls on the one due Jan 10 —
the exact boundary observed in the production reconciliation overrides).
"""

from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.base import Base, get_db
from database.models import (
    Account,
    AccountType,
    Category,
    CreditCard,
    Transaction,
    TransactionCategory,
    TransactionType,
    User,
)
from main import app
from routes.budgets import _calculate_spent
from utils.auth import create_access_token, hash_password
from utils.display_month import DisplayMonthResolver, invoice_due_ym


# ---------------------------------------------------------------------------
# Pure rule: invoice due month from closing/due days
# ---------------------------------------------------------------------------


def test_invoice_due_ym_visa_cycle_closing29_due10():
    # due_day (10) <= closing_day (29): due falls in the month AFTER closing.
    assert invoice_due_ym(date(2026, 11, 28), 29, 10) == "2026-12"
    assert invoice_due_ym(date(2026, 11, 29), 29, 10) == "2027-01"
    assert invoice_due_ym(date(2026, 12, 11), 29, 10) == "2027-01"
    assert invoice_due_ym(date(2026, 12, 28), 29, 10) == "2027-01"
    assert invoice_due_ym(date(2026, 12, 29), 29, 10) == "2027-02"
    assert invoice_due_ym(date(2026, 12, 1), 29, 10) == "2027-01"


def test_invoice_due_ym_due_after_closing_same_month():
    # closing 3, due 10: due falls in the closing month itself.
    assert invoice_due_ym(date(2026, 12, 2), 3, 10) == "2026-12"
    assert invoice_due_ym(date(2026, 12, 3), 3, 10) == "2027-01"
    assert invoice_due_ym(date(2026, 12, 31), 3, 10) == "2027-01"


def test_invoice_due_ym_xp_like_closing15_due22():
    assert invoice_due_ym(date(2026, 12, 14), 15, 22) == "2026-12"
    assert invoice_due_ym(date(2026, 12, 15), 15, 22) == "2027-01"


def test_invoice_due_ym_due_before_closing():
    # closing 10, due 5: invoice closing in January is due in February.
    assert invoice_due_ym(date(2026, 1, 9), 10, 5) == "2026-02"
    assert invoice_due_ym(date(2026, 1, 10), 10, 5) == "2026-03"


# ---------------------------------------------------------------------------
# Resolver matrix
# ---------------------------------------------------------------------------

CARD_ACCT = uuid4()
CHECKING_ACCT = uuid4()
NO_PROFILE_CARD_ACCT = uuid4()


def _resolver() -> DisplayMonthResolver:
    return DisplayMonthResolver(
        card_profiles={CARD_ACCT: (29, 10)},
        credit_card_account_ids={CARD_ACCT, NO_PROFILE_CARD_ACCT},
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


def test_of_card_purchase_moves_to_due_month_ignoring_stored_statement_month():
    tx = _tx(CARD_ACCT)  # bought Dec 15, stored stmt = purchase month
    assert _resolver().display_month(tx) == "2027-01"


def test_of_card_purchase_before_closing_boundary_stays_in_its_due_month():
    tx = _tx(CARD_ACCT, transaction_date=date(2026, 11, 28), statement_month="2026-11")
    assert _resolver().display_month(tx) == "2026-12"


def test_legacy_card_row_without_payment_method_counts_as_card_charge():
    tx = _tx(CARD_ACCT, payment_method=None)
    assert _resolver().display_month(tx) == "2027-01"


def test_card_refund_follows_the_invoice_due_month():
    tx = _tx(CARD_ACCT, type=TransactionType.REFUND)
    assert _resolver().display_month(tx) == "2027-01"


def test_sheet_mirror_card_row_is_never_shifted_twice():
    # Mirror row already carries the sheet (due) month 2027-01; the cycle
    # computation alone would push a Dec-30 purchase to 2027-02.
    tx = _tx(
        CARD_ACCT,
        transaction_date=date(2026, 12, 30),
        statement_month="2027-01",
        source="sheet_mirror",
    )
    assert _resolver().display_month(tx) == "2027-01"


def test_spreadsheet_card_row_keeps_sheet_month():
    tx = _tx(
        CARD_ACCT,
        transaction_date=date(2026, 9, 12),
        statement_month="2026-11",
        source="spreadsheet",
    )
    assert _resolver().display_month(tx) == "2026-11"


def test_card_charge_without_profile_falls_back_to_stored_month():
    tx = _tx(NO_PROFILE_CARD_ACCT)
    assert _resolver().display_month(tx) == "2026-12"


def test_pix_on_card_account_never_migrates():
    tx = _tx(CARD_ACCT, payment_method="pix", statement_month="2027-01")
    assert _resolver().display_month(tx) == "2026-12"


def test_pix_mirrored_from_sheet_keeps_tab_month():
    # User correction, 2026-12-30: the spreadsheet is the official
    # guide — a sheet row displays in its tab month even when it is a
    # Pix with an October movement date sitting in the November tab
    # (this fixture is the real OPEN AI (EBANX) row). Open Finance and
    # manual Pix rows still never migrate (tests below).
    tx = _tx(
        CHECKING_ACCT,
        payment_method="pix",
        source="sheet_mirror",
        transaction_date=date(2026, 10, 7),
        statement_month="2026-11",
    )
    assert _resolver().display_month(tx) == "2026-11"


def test_boleto_never_migrates():
    # A boleto NOT originated from the sheet: a foreign stored
    # statement_month never moves it.
    tx = _tx(
        CHECKING_ACCT,
        payment_method="boleto",
        source="manual",
        transaction_date=date(2026, 12, 10),
        statement_month="2027-01",
    )
    assert _resolver().display_month(tx) == "2026-12"


def test_transfer_never_migrates():
    tx = _tx(
        CHECKING_ACCT,
        type=TransactionType.TRANSFER,
        payment_method="bank_transfer",
        source="manual",
        transaction_date=date(2026, 12, 8),
        statement_month="2027-01",
    )
    assert _resolver().display_month(tx) == "2026-12"


def test_debit_never_migrates():
    tx = _tx(
        CHECKING_ACCT,
        payment_method="debit_card",
        transaction_date=date(2026, 12, 8),
        statement_month="2027-01",
    )
    assert _resolver().display_month(tx) == "2026-12"


def test_income_never_migrates():
    tx = _tx(
        CHECKING_ACCT,
        type=TransactionType.INCOME,
        payment_method="pix",
        source="open_finance",
        transaction_date=date(2026, 12, 2),
        statement_month="2027-01",
    )
    assert _resolver().display_month(tx) == "2026-12"


def test_credit_card_method_on_checking_account_is_not_a_card_purchase():
    tx = _tx(CHECKING_ACCT, statement_month="2027-01")
    assert _resolver().display_month(tx) == "2026-12"


# ---------------------------------------------------------------------------
# Endpoints (dashboard summary, reports, list, budgets, projection)
# ---------------------------------------------------------------------------


def _make_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    db = TestingSessionLocal()
    user = User(
        id=uuid4(),
        email="due-month@mony.test",
        full_name="Due Month",
        password_hash=hash_password("TestPass123!"),
    )
    db.add(user)
    checking = Account(
        id=uuid4(), user_id=user.id, name="Conta Corrente",
        type=AccountType.CHECKING, balance=5000.00, is_default=True,
    )
    db.add(checking)
    db.commit()
    token = create_access_token(str(user.id))
    return TestClient(app), db, user, checking, {"Authorization": f"Bearer {token}"}


def _seed(client, db, user, checking, headers):
    """Seed the production-like scenario; returns (card_account_id, ids)."""
    card_resp = client.post(
        "/credit-cards",
        headers=headers,
        json={
            "name": "Visa Infinite", "brand": "visa", "last4": "4082",
            "credit_limit": 25000.00, "closing_day": 29, "due_day": 10,
            "color": "#0f172a",
        },
    )
    assert card_resp.status_code == 201, card_resp.text
    card_acct = UUID(card_resp.json()["account_id"])

    mercado = Category(id=uuid4(), user_id=user.id, name="Mercado", slug="mercado")
    lazer = Category(id=uuid4(), user_id=user.id, name="Lazer", slug="lazer")
    db.add_all([mercado, lazer])
    db.commit()

    def add(account_id, amount, tx_date, stmt, pm, source, tx_type=TransactionType.EXPENSE,
            desc="tx", category=None, inst=None):
        tx = Transaction(
            user_id=user.id, account_id=account_id, type=tx_type,
            amount=Decimal(str(amount)), description=desc,
            transaction_date=tx_date, statement_month=stmt,
            payment_method=pm, source=source,
            installment_number=inst[0] if inst else None,
            installment_total=inst[1] if inst else None,
        )
        db.add(tx)
        db.flush()
        if category is not None:
            db.add(TransactionCategory(transaction_id=tx.id, category_id=category.id))
        db.commit()
        return tx

    ids = {}
    # Card purchase via Open Finance, stored with the PURCHASE month:
    # must display in January 2027 (invoice due Jan 10).
    ids["of_card"] = add(card_acct, 200.00, date(2026, 12, 15), "2026-12",
                         "credit_card", "open_finance", desc="Supermercado", category=mercado)
    # Card purchase on Nov 28: invoice due Dec 10 -> December.
    ids["of_card_nov"] = add(card_acct, 50.00, date(2026, 11, 28), "2026-11",
                             "credit_card", "open_finance", desc="Farmácia")
    # Sheet-mirror card row already carrying the due month: stays January.
    ids["mirror_card"] = add(card_acct, 70.00, date(2026, 12, 30), "2027-01",
                             "credit_card", "sheet_mirror", desc="Assinatura")
    # Installment 1/3 bought Dec 15 via OF: recorded under January.
    ids["inst"] = add(card_acct, 90.00, date(2026, 12, 15), "2026-12",
                      "credit_card", "open_finance", desc="Curso (1/3)", inst=(1, 3))
    # Pix that leaked onto the CARD account with a January statement tag:
    # Pix never migrates -> December.
    ids["pix_card"] = add(card_acct, 999.00, date(2026, 12, 20), "2027-01",
                          "pix", "open_finance", desc="Pix corretora", category=lazer)
    # Checking movements with a foreign statement_month: never migrate.
    ids["pix"] = add(checking.id, 300.00, date(2026, 12, 5), "2027-01",
                     "pix", "open_finance", desc="Pix enviado")
    ids["boleto"] = add(checking.id, 400.00, date(2026, 12, 10), "2027-01",
                        "boleto", "manual", desc="Aluguel")
    ids["income"] = add(checking.id, 5000.00, date(2026, 12, 2), "2027-01",
                         "pix", "open_finance", desc="Salário",
                         tx_type=TransactionType.INCOME)
    ids["transfer"] = add(checking.id, 150.00, date(2026, 12, 8), "2027-01",
                           "bank_transfer", "manual", desc="Transferência",
                           tx_type=TransactionType.TRANSFER)
    return card_acct, ids


def test_month_summary_groups_card_by_due_month_and_keeps_pix_put():
    client, db, user, checking, headers = _make_client()
    try:
        _seed(client, db, user, checking, headers)

        jan = client.get("/transactions/summary/month?month=2027-01", headers=headers)
        assert jan.status_code == 200, jan.text
        jan = jan.json()
        # 200 (OF card) + 70 (mirror card) + 90 (installment) — Pix excluded.
        assert jan["total_expenses"] == 360.00
        assert jan["total_income"] == 0.00

        dec = client.get("/transactions/summary/month?month=2026-12", headers=headers)
        assert dec.status_code == 200, dec.text
        dec = dec.json()
        # 50 (Nov-28 card, due Dec) + 999 (Pix on card) + 300 (Pix) + 400 (boleto).
        assert dec["total_expenses"] == 1749.00
        assert dec["total_income"] == 5000.00
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_transaction_list_month_membership_follows_display_month():
    client, db, user, checking, headers = _make_client()
    try:
        _, ids = _seed(client, db, user, checking, headers)

        jan = client.get("/transactions?month=2027-01&limit=100", headers=headers)
        assert jan.status_code == 200, jan.text
        jan_ids = {item["id"] for item in jan.json()["items"]}
        assert str(ids["of_card"].id) in jan_ids
        assert str(ids["mirror_card"].id) in jan_ids
        assert str(ids["pix_card"].id) not in jan_ids
        assert str(ids["transfer"].id) not in jan_ids

        dec = client.get("/transactions?month=2026-12&limit=100", headers=headers)
        dec_ids = {item["id"] for item in dec.json()["items"]}
        assert str(ids["pix_card"].id) in dec_ids
        assert str(ids["transfer"].id) in dec_ids
        assert str(ids["of_card"].id) not in dec_ids
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_reports_monthly_summary_and_category_breakdown_use_due_month():
    client, db, user, checking, headers = _make_client()
    try:
        _seed(client, db, user, checking, headers)

        jan = client.get("/reports/monthly-summary?year=2027&month=1", headers=headers)
        assert jan.status_code == 200, jan.text
        assert float(jan.json()["total_expenses"]) == 360.00
        assert float(jan.json()["total_income"]) == 0.00

        dec = client.get("/reports/monthly-summary?year=2026&month=12", headers=headers)
        assert float(dec.json()["total_expenses"]) == 1749.00
        assert float(dec.json()["total_income"]) == 5000.00

        breakdown = client.get("/reports/category-breakdown?year=2027&month=1", headers=headers)
        assert breakdown.status_code == 200, breakdown.text
        items = {i["category_name"]: float(i["total"]) for i in breakdown.json()["items"]}
        assert items.get("Mercado") == 200.00
        assert items.get("Uncategorized") == 160.00  # 70 mirror + 90 installment
        assert float(breakdown.json()["total_expenses"]) == 360.00
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_reports_cashflow_and_annual_use_due_month_across_year_boundary():
    client, db, user, checking, headers = _make_client()
    try:
        _seed(client, db, user, checking, headers)

        cf27 = client.get("/reports/cashflow?year=2027", headers=headers)
        assert cf27.status_code == 200, cf27.text
        jan27 = cf27.json()["months"][0]
        assert jan27["expenses"] == 360.00
        assert jan27["income"] == 0.00

        cf26 = client.get("/reports/cashflow?year=2026", headers=headers)
        dec26 = cf26.json()["months"][11]
        assert dec26["expenses"] == 1749.00
        assert dec26["income"] == 5000.00

        annual27 = client.get("/reports/annual-summary?year=2027", headers=headers)
        assert annual27.status_code == 200, annual27.text
        assert float(annual27.json()["months"][0]["expenses"]) == 360.00
        assert float(annual27.json()["totals"]["expenses"]) == 360.00

        annual26 = client.get("/reports/annual-summary?year=2026", headers=headers)
        assert float(annual26.json()["months"][11]["expenses"]) == 1749.00
        assert float(annual26.json()["totals"]["expenses"]) == 1749.00
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_budget_spent_counts_card_in_due_month_and_pix_in_own_month():
    client, db, user, checking, headers = _make_client()
    try:
        _seed(client, db, user, checking, headers)

        jan_mercado = _calculate_spent(db, user.id, "Mercado", date(2027, 1, 1), date(2027, 2, 1))
        assert jan_mercado == Decimal("200.00")
        dec_mercado = _calculate_spent(db, user.id, "Mercado", date(2026, 12, 1), date(2027, 1, 1))
        assert dec_mercado == Decimal("0.00")
        # The Pix on the card account (Lazer) counts in December, its own month.
        dec_lazer = _calculate_spent(db, user.id, "Lazer", date(2026, 12, 1), date(2027, 1, 1))
        assert dec_lazer == Decimal("999.00")
        jan_lazer = _calculate_spent(db, user.id, "Lazer", date(2027, 1, 1), date(2027, 2, 1))
        assert jan_lazer == Decimal("0.00")
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_installments_projection_records_first_installment_in_due_month():
    client, db, user, checking, headers = _make_client()
    try:
        _seed(client, db, user, checking, headers)

        proj = client.get(
            "/transactions/installments/projection?start_month=2027-01&months=3",
            headers=headers,
        )
        assert proj.status_code == 200, proj.text
        months = proj.json()["months"]
        assert months[0]["month"] == "2027-01"
        assert months[0]["recorded_total"] == 90.00
        assert months[1]["projected_total"] == 90.00
        assert months[2]["projected_total"] == 90.00
    finally:
        app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Agent API: of-accounts transactions_by_month
# ---------------------------------------------------------------------------


def test_agent_of_accounts_buckets_by_display_month(client, db_session):
    from tests.test_agent_api import AGENT_SCOPES, _auth, _make_key

    headers = _auth(client, "due_month_agent@example.com")
    key = _make_key(client, headers, AGENT_SCOPES)
    agent = {"Authorization": f"Bearer {key}"}

    user = db_session.query(User).filter(User.email == "due_month_agent@example.com").first()
    card_acct = Account(
        id=uuid4(), user_id=user.id, name="Visa Infinite",
        type=AccountType.CREDIT_CARD, balance=0,
    )
    checking = Account(
        id=uuid4(), user_id=user.id, name="Corrente",
        type=AccountType.CHECKING, balance=0,
    )
    db_session.add_all([card_acct, checking])
    db_session.add(
        CreditCard(
            id=uuid4(), user_id=user.id, account_id=card_acct.id,
            name="Visa Infinite", brand="visa", last4="4082",
            credit_limit=Decimal("25000.00"), closing_day=29, due_day=10,
        )
    )
    db_session.add_all([
        # OF card purchase stored with purchase month -> due month 2027-01.
        Transaction(user_id=user.id, account_id=card_acct.id, type=TransactionType.EXPENSE,
                    amount=Decimal("200.00"), description="Compra OF",
                    transaction_date=date(2026, 12, 15), statement_month="2026-12",
                    payment_method="credit_card", source="open_finance"),
        # Pix on checking with a foreign statement tag -> own month, and
        # no transaction is left without a month bucket anymore.
        Transaction(user_id=user.id, account_id=checking.id, type=TransactionType.EXPENSE,
                    amount=Decimal("300.00"), description="Pix",
                    transaction_date=date(2026, 12, 5), statement_month="2027-01",
                    payment_method="pix", source="open_finance"),
        Transaction(user_id=user.id, account_id=checking.id, type=TransactionType.INCOME,
                    amount=Decimal("1000.00"), description="Salário",
                    transaction_date=date(2026, 12, 3), statement_month=None,
                    payment_method="pix", source="open_finance"),
    ])
    db_session.commit()

    r = client.get("/agent/v1/open-finance/accounts", headers=agent)
    assert r.status_code == 200, r.text
    accounts = {a["name"]: a for a in r.json()["accounts"]}

    visa_months = accounts["Visa Infinite"]["transactions_by_month"]
    assert visa_months["2027-01"]["expense"] == {"count": 1, "total": 200.00}
    assert "2026-12" not in visa_months

    checking_months = accounts["Corrente"]["transactions_by_month"]
    assert checking_months["2026-12"]["expense"] == {"count": 1, "total": 300.00}
    assert checking_months["2026-12"]["income"] == {"count": 1, "total": 1000.00}
    assert "sem_mes" not in checking_months
    assert "2027-01" not in checking_months
