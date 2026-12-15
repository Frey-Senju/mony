"""
Regression tests for the credit-card invoice audit (2026-12-15):

1. Pix/boleto rows posted to a card account must NOT inflate the invoice,
   the forecast or the committed limit — only real card charges count.
2. On/after closing day, the statement that just closed (due next) stays
   visible as `due_invoice_*` instead of the screen jumping straight to
   next month's accumulating invoice.
3. The sheet-mirror account resolver must not resolve a bare bank name
   ("Bradesco") to that bank's credit-card account.
"""

from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.base import Base, get_db
from database.models import Account, AccountType, Transaction, TransactionType, User
from main import app
from routes.agent import _resolve_account
from utils.auth import create_access_token, hash_password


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
        email="cards-audit@mony.test",
        full_name="Cards Audit",
        password_hash=hash_password("TestPass123!"),
    )
    db.add(user)
    acct = Account(
        id=uuid4(),
        user_id=user.id,
        name="Conta Corrente",
        type=AccountType.CHECKING,
        balance=5000.00,
        is_default=True,
    )
    db.add(acct)
    db.commit()
    token = create_access_token(str(user.id))
    return TestClient(app), db, user, acct, {"Authorization": f"Bearer {token}"}, TestingSessionLocal


def _create_card(client, headers, **overrides):
    payload = {
        "name": "Cartão Teste",
        "brand": "visa",
        "last4": "4082",
        "credit_limit": 25000.00,
        "closing_day": 30,
        "due_day": 10,
        "color": "#0f172a",
    }
    payload.update(overrides)
    c = client.post("/credit-cards", headers=headers, json=payload)
    assert c.status_code == 201, c.text
    return c.json()


def _add_tx(db, user, account_id, **kw):
    if isinstance(account_id, str):
        from uuid import UUID as _UUID
        account_id = _UUID(account_id)
    db.add(Transaction(user_id=user.id, account_id=account_id, **kw))
    db.commit()


def test_pix_and_boleto_on_card_account_do_not_inflate_invoice():
    client, db, user, checking, headers, _ = _make_client()
    try:
        card = _create_card(client, headers)
        cc_id = card["account_id"]
        open_ym = card["open_invoice_month"]
        today = date.today()

        # Real card purchase: counts.
        _add_tx(db, user, cc_id, type=TransactionType.EXPENSE, amount=100.00,
                description="Compra no cartão", transaction_date=today,
                statement_month=open_ym, payment_method="credit_card")
        # Pix and boleto that leaked onto the card account: must not count.
        _add_tx(db, user, cc_id, type=TransactionType.EXPENSE, amount=560.00,
                description="BINANCE — COMPRA USDT", transaction_date=today,
                statement_month=open_ym, payment_method="pix")
        _add_tx(db, user, cc_id, type=TransactionType.EXPENSE, amount=2724.91,
                description="IMOBILIÁRIA (aluguel)", transaction_date=today,
                statement_month=open_ym, payment_method="boleto",
                installment_number=26, installment_total=77)

        lst = client.get("/credit-cards", headers=headers)
        assert lst.status_code == 200, lst.text
        fetched = lst.json()["cards"][0]
        assert fetched["open_invoice_total"] == 100.0
        assert fetched["future_installments_total"] == 0.0
        assert fetched["total_committed"] == 100.0
        assert fetched["available_limit"] == 24900.0
        assert fetched["usage_pct"] < 1.0
        assert len(fetched["open_invoice_items"]) == 1
    finally:
        db.close()
        app.dependency_overrides.clear()


def test_due_invoice_stays_visible_on_closing_day():
    client, db, user, checking, headers, _ = _make_client()
    try:
        today = date.today()
        # XP-like profile: closes today, so the accumulating invoice is next
        # month's and the one that closes today must remain as due invoice.
        card = _create_card(
            client, headers, name="Cartão XP", closing_day=today.day, due_day=7,
            credit_limit=9000.00,
        )
        cc_id = card["account_id"]
        current_ym = today.strftime("%Y-%m")
        assert card["open_invoice_month"] != current_ym

        _add_tx(db, user, cc_id, type=TransactionType.EXPENSE, amount=636.85,
                description="Fatura do mês", transaction_date=today,
                statement_month=current_ym, payment_method="credit_card")
        _add_tx(db, user, cc_id, type=TransactionType.EXPENSE, amount=164.46,
                description="Parcela 2/2", transaction_date=today,
                statement_month=card["open_invoice_month"], payment_method="credit_card",
                installment_number=2, installment_total=2)

        lst = client.get("/credit-cards", headers=headers)
        assert lst.status_code == 200, lst.text
        fetched = lst.json()["cards"][0]
        assert fetched["due_invoice_month"] == current_ym
        assert fetched["due_invoice_total"] == 636.85
        assert len(fetched["due_invoice_items"]) == 1
        assert fetched["open_invoice_total"] == 164.46
        # Committed includes the invoice awaiting payment.
        assert fetched["total_committed"] == 801.31
        assert fetched["available_limit"] == 8198.69
    finally:
        db.close()
        app.dependency_overrides.clear()


def test_resolve_account_bare_bank_name_prefers_checking_over_card():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()
    try:
        user = User(
            id=uuid4(), email="resolve@mony.test", full_name="Resolve",
            password_hash=hash_password("TestPass123!"),
        )
        db.add(user)
        card_acct = Account(id=uuid4(), user_id=user.id, name="Cartão Bradesco",
                            type=AccountType.CREDIT_CARD, balance=0)
        checking_acct = Account(id=uuid4(), user_id=user.id,
                                name="MeuPluggy · Banco Bradesco (2513)",
                                type=AccountType.CHECKING, balance=0)
        db.add_all([card_acct, checking_acct])
        db.commit()

        resolved = _resolve_account(db, user.id, "Bradesco")
        assert resolved.id == checking_acct.id
        resolved_card = _resolve_account(db, user.id, "Cartão Bradesco")
        assert resolved_card.id == card_acct.id
    finally:
        db.close()
