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
