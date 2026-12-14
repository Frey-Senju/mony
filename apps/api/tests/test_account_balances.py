"""Tests for account balance integrity:

1. Pluggy balance sign normalization (credit cards are liabilities).
2. Balance anchoring on sync (Pluggy accounts take the bank balance;
   approving pendings must not double-count via ledger deltas).
3. Agent account merge (duplicate unification without losing transactions)
   and audited absolute balance adjustment for manual accounts.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from database.models import (
    Account,
    AccountType,
    OFConsent,
    OFInstitution,
    OFLinkedAccount,
    OFPendingTransaction,
    RecurringRule,
    Transaction,
    TransactionType,
    User,
)
from services.pluggy_client import normalize_pluggy_balance

AGENT_SCOPES = ["finance:read", "digest:read", "transactions:propose", "imports:propose"]


def _auth(client: TestClient, email: str) -> dict[str, str]:
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "AgentPass123!", "full_name": "Balance User"},
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_key(client: TestClient, headers: dict, scopes: list[str]) -> str:
    r = client.post("/integrations/api-keys", headers=headers, json={"name": "Frey", "scopes": scopes})
    assert r.status_code == 201, r.text
    return r.json()["api_key"]


def _user(db_session, email: str) -> User:
    return db_session.query(User).filter(User.email == email).first()


def _make_account(client, headers, name, type_, balance):
    r = client.post("/accounts", headers=headers, json={"name": name, "type": type_, "balance": balance})
    assert r.status_code == 201, r.text
    return UUID(r.json()["id"])


def _link_pluggy(db_session, user: User, account_id: UUID, *, account_type="credit_card",
                 external_account_id="ext-acct-1", item_id="item-1", last4="4082"):
    inst = OFInstitution(
        id=uuid4(), external_id=f"pluggy-{uuid4().hex[:8]}", name="MeuPluggy",
        authorization_server_url="https://connect.pluggy.ai",
        token_endpoint="https://api.pluggy.ai/auth",
        accounts_endpoint="https://api.pluggy.ai/accounts",
        is_sandbox=False, is_active=True,
    )
    consent = OFConsent(
        id=uuid4(), user_id=user.id, institution_id=inst.id,
        authorization_url="https://connect.pluggy.ai",
        state_token=f"state-{uuid4().hex[:12]}",
        expires_at=datetime.utcnow() + timedelta(days=365),
    )
    linked = OFLinkedAccount(
        id=uuid4(), user_id=user.id, consent_id=consent.id, institution_id=inst.id,
        external_account_id=external_account_id, account_type=account_type,
        account_number_last4=last4, provider="pluggy", external_item_id=item_id,
        mony_account_id=account_id, is_active=True,
    )
    db_session.add_all([inst, consent, linked])
    db_session.commit()
    return linked


# ---------------------------------------------------------------------------
# 1. Sign normalization
# ---------------------------------------------------------------------------


def test_normalize_pluggy_balance_signs():
    # Pluggy reports the amount owed on a card as a positive number; Mony
    # stores card balances as liabilities (negative).
    assert normalize_pluggy_balance(AccountType.CREDIT_CARD, 32731.51) == Decimal("-32731.51")
    assert normalize_pluggy_balance(AccountType.CREDIT_CARD, -1285.40) == Decimal("-1285.40")
    assert normalize_pluggy_balance("CREDIT", "2500") == Decimal("-2500.00")
    assert normalize_pluggy_balance("credit_card", 0) == Decimal("0.00")
    # Bank accounts keep the bank's signed balance.
    assert normalize_pluggy_balance(AccountType.CHECKING, 5565.77) == Decimal("5565.77")
    assert normalize_pluggy_balance(AccountType.CHECKING, -100.10) == Decimal("-100.10")
    assert normalize_pluggy_balance(AccountType.SAVINGS, None) == Decimal("0.00")


# ---------------------------------------------------------------------------
# 2. Connect flow stores the card balance normalized
# ---------------------------------------------------------------------------


def test_connect_stores_card_balance_as_liability(client, monkeypatch):
    import routes.open_finance_pluggy as pluggy_routes

    async def fake_accounts(item_id):
        return [
            {"id": "sandbox-acct-chk", "type": "BANK", "subtype": "CHECKING_ACCOUNT",
             "name": "Conta Corrente", "number": "0001-2513", "balance": 1000.00,
             "currencyCode": "BRL", "owner": "Titular"},
            {"id": "sandbox-acct-cc", "type": "CREDIT", "subtype": "CREDIT_CARD",
             "name": "VISA INFINITE", "number": "4082", "balance": 2500.00,
             "currencyCode": "BRL", "owner": "Titular",
             "creditData": {"creditLimit": 20000.0, "brand": "VISA"}},
        ]

    monkeypatch.setattr(pluggy_routes, "fetch_pluggy_accounts", fake_accounts)

    headers = _auth(client, "connect_sign@example.com")
    r = client.post(
        "/open-finance/pluggy/items",
        headers=headers,
        json={"item_id": "sandbox-item-sign", "institution_name": "Bradesco"},
    )
    assert r.status_code == 201, r.text

    accounts = client.get("/accounts", headers=headers).json()
    card = next(a for a in accounts if "4082" in a["name"])
    checking = next(a for a in accounts if "2513" in a["name"])
    assert Decimal(str(card["balance"])) == Decimal("-2500.00")
    assert Decimal(str(checking["balance"])) == Decimal("1000.00")


# ---------------------------------------------------------------------------
# 3. Approving pendings: anchored accounts skip the ledger delta
# ---------------------------------------------------------------------------


def _add_pending(db_session, user, account_id, amount="100.00", ext="pend-1"):
    row = OFPendingTransaction(
        id=uuid4(), user_id=user.id, linked_account_id=None,
        mony_account_id=account_id, external_id=ext,
        dedup_hash=f"hash-{ext}", type=TransactionType.EXPENSE,
        amount=Decimal(amount), description="COMPRA TESTE",
        transaction_date=date.today(), status="pending",
        suggested_category_name="Outros",
    )
    db_session.add(row)
    db_session.commit()
    return row


def test_approve_pending_skips_delta_for_anchored_account(client, db_session):
    headers = _auth(client, "anchored@example.com")
    user = _user(db_session, "anchored@example.com")
    anchored_id = _make_account(client, headers, "Pluggy Card", "credit_card", -2500)
    manual_id = _make_account(client, headers, "Manual Card", "credit_card", -500)
    _link_pluggy(db_session, user, anchored_id)

    p1 = _add_pending(db_session, user, anchored_id, ext="pend-anchored")
    p2 = _add_pending(db_session, user, manual_id, ext="pend-manual")

    r = client.post(
        "/open-finance/pluggy/pending/approve",
        headers=headers,
        json={"ids": [str(p1.id), str(p2.id)], "approve_all": False},
    )
    assert r.status_code == 200, r.text
    assert r.json()["approved"] == 2

    db_session.expire_all()
    anchored = db_session.query(Account).filter(Account.id == anchored_id).first()
    manual = db_session.query(Account).filter(Account.id == manual_id).first()
    # Anchored: balance owned by the bank anchor — approving must not move it.
    assert Decimal(str(anchored.balance)) == Decimal("-2500.00")
    # Manual: ledger-driven — the expense increases the amount owed.
    assert Decimal(str(manual.balance)) == Decimal("-600.00")


# ---------------------------------------------------------------------------
# 4. Balance refresh respects user_edited and normalizes the sign
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_refresh_account_balance_anchor_and_user_edited(db_session, monkeypatch):
    import routes.open_finance_pluggy as pluggy_routes

    async def fake_accounts(item_id):
        return [{"id": "ext-acct-1", "balance": 32731.51}]

    monkeypatch.setattr(pluggy_routes, "fetch_pluggy_accounts", fake_accounts)

    user = User(id=uuid4(), email="refresh@example.com", password_hash="x", full_name="R")
    db_session.add(user)
    card = Account(id=uuid4(), user_id=user.id, name="Pluggy Card",
                   type=AccountType.CREDIT_CARD, balance=Decimal("32731.51"),
                   user_edited=False)
    edited = Account(id=uuid4(), user_id=user.id, name="Edited Card",
                     type=AccountType.CREDIT_CARD, balance=Decimal("-10.00"),
                     user_edited=True)
    db_session.add_all([card, edited])
    db_session.commit()
    linked = _link_pluggy(db_session, user, card.id)
    linked_edited = _link_pluggy(db_session, user, edited.id, external_account_id="ext-acct-1")

    ok = await pluggy_routes._refresh_mony_account_balance(
        db_session, linked=linked, mony_account=card, pluggy_account_id="ext-acct-1"
    )
    assert ok is True
    assert Decimal(str(card.balance)) == Decimal("-32731.51")
    assert card.origin_metadata["official_balance_raw"] == 32731.51

    ok2 = await pluggy_routes._refresh_mony_account_balance(
        db_session, linked=linked_edited, mony_account=edited, pluggy_account_id="ext-acct-1"
    )
    assert ok2 is False
    assert Decimal(str(edited.balance)) == Decimal("-10.00")


# ---------------------------------------------------------------------------
# 5. Agent merge + adjust-balance
# ---------------------------------------------------------------------------


def test_agent_merge_unifies_duplicate_without_losing_transactions(client, db_session):
    headers = _auth(client, "merge@example.com")
    user = _user(db_session, "merge@example.com")
    source_id = _make_account(client, headers, "Cartão Bradesco", "credit_card", -44186.86)
    target_id = _make_account(client, headers, "MeuPluggy · VISA INFINITE (4082)", "credit_card", 32731.51)

    # Source is the default account and holds the history.
    src = db_session.query(Account).filter(Account.id == source_id).first()
    src.is_default = True
    for i in range(3):
        db_session.add(Transaction(
            id=uuid4(), user_id=user.id, account_id=source_id,
            type=TransactionType.EXPENSE, amount=Decimal("10.00"),
            description=f"COMPRA {i}", transaction_date=date(2026, 12, 1 + i),
            source="sheet_mirror",
        ))
    db_session.add(RecurringRule(
        id=uuid4(), user_id=user.id, account_id=source_id,
        type=TransactionType.EXPENSE, amount=Decimal("34.90"),
        description="YouTube Premium", day_of_month=5,
    ))
    pending = _add_pending(db_session, user, source_id, ext="pend-merge")
    db_session.commit()
    total_before = db_session.query(Transaction).filter(Transaction.user_id == user.id).count()

    key = _make_key(client, headers, AGENT_SCOPES)
    agent = {"Authorization": f"Bearer {key}", "Idempotency-Key": "merge-1"}
    payload = {
        "source_account_id": str(source_id),
        "target_account_id": str(target_id),
        "target_balance": -2500.00,
    }
    r = client.post("/agent/v1/accounts/merge", headers=agent, json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["moved"]["transactions"] == 3
    assert body["moved"]["recurring_rules"] == 1
    assert body["moved"]["pendings"] == 1
    assert body["source_soft_deleted"] is True

    db_session.expire_all()
    # No transaction lost, all re-pointed.
    assert db_session.query(Transaction).filter(Transaction.user_id == user.id).count() == total_before
    assert db_session.query(Transaction).filter(Transaction.account_id == target_id).count() == 3
    assert db_session.query(Transaction).filter(Transaction.account_id == source_id).count() == 0
    source_after = db_session.query(Account).filter(Account.id == source_id).first()
    target_after = db_session.query(Account).filter(Account.id == target_id).first()
    assert source_after.deleted_at is not None
    assert source_after.is_default is False
    assert target_after.is_default is True
    assert Decimal(str(target_after.balance)) == Decimal("-2500.00")
    pending_after = db_session.query(OFPendingTransaction).filter(OFPendingTransaction.id == pending.id).first()
    assert pending_after.mony_account_id == target_id

    replay = client.post("/agent/v1/accounts/merge", headers=agent, json=payload)
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True


def test_agent_adjust_balance_sets_absolute_value(client, db_session):
    headers = _auth(client, "adjust@example.com")
    account_id = _make_account(client, headers, "Cartão XP", "credit_card", -11133.06)
    key = _make_key(client, headers, AGENT_SCOPES)
    agent = {"Authorization": f"Bearer {key}", "Idempotency-Key": "adj-1"}
    payload = {"account_id": str(account_id), "new_balance": -636.85,
               "reason": "fatura_aberta_real"}
    r = client.post("/agent/v1/accounts/adjust-balance", headers=agent, json=payload)
    assert r.status_code == 200, r.text
    assert r.json()["balance_before"] == -11133.06
    assert r.json()["balance_after"] == -636.85

    state = client.get("/agent/v1/state", headers={"Authorization": f"Bearer {key}"})
    balances = {a["name"]: a["balance"] for a in state.json()["accounts"]}
    assert balances["Cartão XP"] == -636.85

    replay = client.post("/agent/v1/accounts/adjust-balance", headers=agent, json=payload)
    assert replay.json()["idempotent_replay"] is True


# ---------------------------------------------------------------------------
# 6. Relink: split a collided linked account (checking x savings)
# ---------------------------------------------------------------------------


def test_agent_relink_linked_splits_collided_account(client, db_session):
    headers = _auth(client, "relink@example.com")
    user = _user(db_session, "relink@example.com")
    shared_id = _make_account(client, headers, "MeuPluggy · Banco Bradesco (2513)", "checking", 0)
    chk = _link_pluggy(db_session, user, shared_id, account_type="checking",
                       external_account_id="ext-chk-2513")
    sav = _link_pluggy(db_session, user, shared_id, account_type="savings",
                       external_account_id="ext-sav-2513")

    key = _make_key(client, headers, AGENT_SCOPES)
    agent = {"Authorization": f"Bearer {key}", "Idempotency-Key": "relink-1"}
    r = client.post("/agent/v1/accounts/relink-linked", headers=agent,
                    json={"linked_account_id": str(sav.id)})
    assert r.status_code == 200, r.text
    body = r.json()
    new_id = body["target_account"]["id"]
    assert new_id != str(shared_id)
    assert body["previous_mony_account_id"] == str(shared_id)

    db_session.expire_all()
    sav_after = db_session.query(OFLinkedAccount).filter(OFLinkedAccount.id == sav.id).first()
    chk_after = db_session.query(OFLinkedAccount).filter(OFLinkedAccount.id == chk.id).first()
    assert str(sav_after.mony_account_id) == new_id
    assert chk_after.mony_account_id == shared_id
    new_acct = db_session.query(Account).filter(Account.id == UUID(new_id)).first()
    assert new_acct.type == AccountType.SAVINGS

    count_before_replay = db_session.query(Account).filter(Account.user_id == user.id).count()
    replay = client.post("/agent/v1/accounts/relink-linked", headers=agent,
                         json={"linked_account_id": str(sav.id)})
    assert replay.json()["idempotent_replay"] is True
    # Replay must not create a second account.
    db_session.expire_all()
    assert db_session.query(Account).filter(Account.user_id == user.id).count() == count_before_replay


# ---------------------------------------------------------------------------
# 7. Connect: same name + last4, different subtypes -> separate accounts
# ---------------------------------------------------------------------------


def test_connect_separates_checking_and_savings_with_same_name(client, monkeypatch):
    import routes.open_finance_pluggy as pluggy_routes

    async def fake_accounts(item_id):
        return [
            {"id": "acct-chk-2513", "type": "BANK", "subtype": "CHECKING_ACCOUNT",
             "name": "Banco Bradesco", "number": "0001-2513", "balance": 5000.00,
             "currencyCode": "BRL", "owner": "Titular"},
            {"id": "acct-sav-2513", "type": "BANK", "subtype": "SAVINGS_ACCOUNT",
             "name": "Banco Bradesco", "number": "0001-2513", "balance": 700.00,
             "currencyCode": "BRL", "owner": "Titular"},
        ]

    monkeypatch.setattr(pluggy_routes, "fetch_pluggy_accounts", fake_accounts)
    headers = _auth(client, "split2513@example.com")
    r = client.post(
        "/open-finance/pluggy/items",
        headers=headers,
        json={"item_id": "item-2513", "institution_name": "MeuPluggy"},
    )
    assert r.status_code == 201, r.text

    accounts = [a for a in client.get("/accounts", headers=headers).json()
                if a["name"] != "Conta Principal"]
    balances = sorted(Decimal(str(a["balance"])) for a in accounts)
    assert balances == [Decimal("700.00"), Decimal("5000.00")], accounts
    names = {a["name"] for a in accounts}
    assert len(names) == 2  # disambiguated by subtype label


# ---------------------------------------------------------------------------
# 8. Projection: income rules in, forecast x real dedupe, card double-count
# ---------------------------------------------------------------------------


def _occurrences(day_of_month: int, start: date, end: date) -> int:
    import calendar as _cal
    n = 0
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        d = date(y, m, min(day_of_month, _cal.monthrange(y, m)[1]))
        if start <= d <= end:
            n += 1
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return n


def test_projection_dedupes_forecast_real_and_card_invoice(client, db_session):
    from database.models import CreditCard

    headers = _auth(client, "projection@example.com")
    user = _user(db_session, "projection@example.com")
    today = date.today()
    horizon_end = today + timedelta(days=90)
    dom = today.day

    checking_id = _make_account(client, headers, "Conta Projeção", "checking", 1000)
    card_acct_id = _make_account(client, headers, "Cartão Projeção", "credit_card", -1000)

    def _rule(payload):
        r = client.post("/recurring", headers=headers, json=payload)
        assert r.status_code in (200, 201), r.text

    _rule({"account_id": str(checking_id), "type": "income", "description": "Salário Global",
           "amount": 4500.0, "category_name": "Trabalho", "payment_method": "pix",
           "frequency": "monthly", "day_of_month": dom})
    _rule({"account_id": str(checking_id), "type": "expense", "description": "Claro",
           "amount": 45.89, "category_name": "Casa", "payment_method": "pix",
           "frequency": "monthly", "day_of_month": dom})
    _rule({"account_id": str(card_acct_id), "type": "expense", "description": "Streaming",
           "amount": 100.0, "category_name": "Diversão", "payment_method": "credit_card",
           "frequency": "monthly", "day_of_month": dom})

    # Real Claro charge already posted this month (slightly different value).
    r = client.post("/transactions", headers=headers, json={
        "account_id": str(checking_id), "type": "expense", "amount": 45.38,
        "description": "CONTA DE TELEFONE - CLARO S/A", "merchant_name": "Claro",
        "transaction_date": today.isoformat(), "payment_method": "pix",
    })
    assert r.status_code == 201, r.text
    # A card purchase this month (feeds the manual profile fallback if the
    # same-account profiles were not deduped).
    r = client.post("/transactions", headers=headers, json={
        "account_id": str(card_acct_id), "type": "expense", "amount": 300.0,
        "description": "Compra Loja", "merchant_name": "Loja",
        "transaction_date": today.isoformat(), "payment_method": "credit_card",
    })
    assert r.status_code == 201, r.text

    # Two profiles for the SAME card account: manual + Pluggy (owes 1000).
    db_session.add_all([
        CreditCard(id=uuid4(), user_id=user.id, account_id=card_acct_id,
                   name="Cartão Projeção", due_day=dom, is_active=True),
        CreditCard(id=uuid4(), user_id=user.id, account_id=card_acct_id,
                   name="Cartão Projeção", due_day=dom, is_active=True,
                   external_account_id="ext-card-1", pluggy_balance=Decimal("1000.00")),
    ])
    db_session.commit()

    r = client.get("/calendar/projection?days=90", headers=headers)
    assert r.status_code == 200, r.text
    cal = r.json()

    # The real Claro expense already moved the manual checking balance.
    base = 1000.0 - 45.38
    assert cal["current_liquid_balance"] == base
    occ = _occurrences(dom, today, horizon_end)
    future_occ = occ - 1  # occurrences strictly after today (same dom, monthly)
    assert cal["projected_income_total"] == round(4500.0 * occ, 2)
    # Card invoice billed once (1000, not 1000+300); Claro and Streaming
    # current-month forecasts suppressed (real charge / inside the invoice);
    # their future-month occurrences remain.
    expected_out = 1000.0 + 100.0 * future_occ + 45.89 * future_occ
    assert cal["projected_expense_total"] == round(expected_out, 2)
    assert cal["projected_end_balance"] == round(
        base + cal["projected_income_total"] - cal["projected_expense_total"], 2
    )

    # Agenda of today: the Claro FORECAST is gone, the real charge remains.
    today_block = next(d for d in cal["calendar_days"] if d["date"] == today.isoformat())
    titles = [e["title"] for e in today_block["events"]]
    assert "Claro" not in titles
    assert any("CLARO" in t.upper() for t in titles)


def test_mirror_income_rule_and_yearly_anchor(client, db_session):
    headers = _auth(client, "mirror_income@example.com")
    user = _user(db_session, "mirror_income@example.com")
    acct_id = _make_account(client, headers, "Conta Mirror", "checking", 0)
    key = _make_key(client, headers, AGENT_SCOPES)
    agent = {"Authorization": f"Bearer {key}", "Idempotency-Key": "mirror-inc-1"}
    payload = {
        "source": "test",
        "recurring": [
            {"description": "Salário Teste", "amount": 4500.0, "type": "income",
             "day_of_month": 5, "frequency": "monthly", "account_name": "Conta Mirror"},
            {"description": "Anuidade Teste", "amount": 384.0, "type": "expense",
             "day_of_month": 25, "frequency": "yearly", "account_name": "Conta Mirror",
             "last_generated_month": "2026-06"},
        ],
    }
    r = client.post("/agent/v1/sync/sheet-mirror", headers=agent, json=payload)
    assert r.status_code == 200, r.text
    assert r.json()["recurring_upserted"] == 2
    db_session.expire_all()
    rules = {r.description: r for r in db_session.query(RecurringRule).filter(RecurringRule.user_id == user.id).all()}
    assert rules["Salário Teste"].type == TransactionType.INCOME
    assert rules["Anuidade Teste"].last_generated_month == "2026-06"
    assert acct_id is not None


def test_agent_merge_requires_mirror_scope(client, db_session):
    headers = _auth(client, "merge_scope@example.com")
    source_id = _make_account(client, headers, "A", "credit_card", 0)
    target_id = _make_account(client, headers, "B", "credit_card", 0)
    read_only = _make_key(client, headers, ["finance:read"])
    r = client.post(
        "/agent/v1/accounts/merge",
        headers={"Authorization": f"Bearer {read_only}", "Idempotency-Key": "merge-ro"},
        json={"source_account_id": str(source_id), "target_account_id": str(target_id)},
    )
    assert r.status_code == 403
