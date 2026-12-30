"""Tests for POST /open-finance/pluggy/refresh-balances."""

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from database.models import (
    Account,
    OFConsent,
    OFInstitution,
    OFLinkedAccount,
    User,
)


def _auth(client: TestClient, email: str) -> dict[str, str]:
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "RefreshPass123!", "full_name": "Refresh User"},
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_account(client: TestClient, headers: dict, name: str, type_: str, balance: float) -> UUID:
    r = client.post("/accounts", headers=headers, json={"name": name, "type": type_, "balance": balance})
    assert r.status_code == 201, r.text
    return UUID(r.json()["id"])


def _link_pluggy(
    db_session,
    user: User,
    account_id: UUID,
    *,
    account_type: str,
    external_account_id: str,
    item_id: str,
) -> OFLinkedAccount:
    inst = OFInstitution(
        id=uuid4(),
        external_id=f"pluggy-{uuid4().hex[:8]}",
        name=f"Banco {item_id}",
        authorization_server_url="https://connect.pluggy.ai",
        token_endpoint="https://api.pluggy.ai/auth",
        accounts_endpoint="https://api.pluggy.ai/accounts",
        is_sandbox=False,
        is_active=True,
    )
    consent = OFConsent(
        id=uuid4(),
        user_id=user.id,
        institution_id=inst.id,
        authorization_url="https://connect.pluggy.ai",
        state_token=f"state-{uuid4().hex[:12]}",
        expires_at=datetime.utcnow() + timedelta(days=365),
    )
    linked = OFLinkedAccount(
        id=uuid4(),
        user_id=user.id,
        consent_id=consent.id,
        institution_id=inst.id,
        external_account_id=external_account_id,
        account_type=account_type,
        provider="pluggy",
        external_item_id=item_id,
        mony_account_id=account_id,
        is_active=True,
    )
    db_session.add_all([inst, consent, linked])
    db_session.commit()
    return linked


def test_refresh_balances_unifies_banks_and_excludes_credit_cards(client, db_session, monkeypatch):
    import routes.open_finance_pluggy as pluggy_routes

    headers = _auth(client, "refresh_multi@example.com")
    user = db_session.query(User).filter(User.email == "refresh_multi@example.com").first()

    nubank_id = _make_account(client, headers, "Nubank Conta", "checking", 100.0)
    inter_id = _make_account(client, headers, "Inter Poupança", "savings", 200.0)
    card_id = _make_account(client, headers, "Nubank Cartão", "credit_card", -1000.0)
    edited_id = _make_account(client, headers, "Manual Editada", "checking", 500.0)

    edited_acct = db_session.query(Account).filter(Account.id == edited_id).first()
    edited_acct.user_edited = True
    db_session.commit()

    _link_pluggy(db_session, user, nubank_id, account_type="checking", external_account_id="ext-nu-chk", item_id="item-nu")
    _link_pluggy(db_session, user, card_id, account_type="credit_card", external_account_id="ext-nu-cc", item_id="item-nu")
    _link_pluggy(db_session, user, inter_id, account_type="savings", external_account_id="ext-in-sav", item_id="item-in")
    _link_pluggy(db_session, user, edited_id, account_type="checking", external_account_id="ext-ed-chk", item_id="item-ed")

    async def fake_fetch_accounts(item_id: str):
        if item_id == "item-nu":
            return [
                {"id": "ext-nu-chk", "balance": 3250.50},
                {"id": "ext-nu-cc", "balance": 4200.00},
            ]
        if item_id == "item-in":
            return [{"id": "ext-in-sav", "balance": 1749.50}]
        if item_id == "item-ed":
            return [{"id": "ext-ed-chk", "balance": 9999.00}]
        raise RuntimeError("Unknown item")

    monkeypatch.setattr(pluggy_routes, "is_pluggy_configured", lambda: True)
    monkeypatch.setattr(pluggy_routes, "fetch_pluggy_accounts", fake_fetch_accounts)

    r = client.post("/open-finance/pluggy/refresh-balances", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()

    assert body["configured"] is True
    assert body["refreshed_accounts"] == 3
    assert body["errors"] == []
    # Liquid bank total = 3250.50 (Nubank) + 1749.50 (Inter) + 500.00 (Manual Editada untouched)
    # Credit card (-4200.00) must NOT be subtracted from bank_balance_total.
    assert body["bank_balance_total"] == 5500.00

    db_session.expire_all()
    nu = db_session.query(Account).filter(Account.id == nubank_id).first()
    cc = db_session.query(Account).filter(Account.id == card_id).first()
    ed = db_session.query(Account).filter(Account.id == edited_id).first()
    assert Decimal(str(nu.balance)) == Decimal("3250.50")
    assert Decimal(str(cc.balance)) == Decimal("-4200.00")
    assert Decimal(str(ed.balance)) == Decimal("500.00")


def test_refresh_balances_isolates_per_item_errors(client, db_session, monkeypatch):
    import routes.open_finance_pluggy as pluggy_routes

    headers = _auth(client, "refresh_err@example.com")
    user = db_session.query(User).filter(User.email == "refresh_err@example.com").first()

    ok_id = _make_account(client, headers, "Banco OK", "checking", 10.0)
    bad_id = _make_account(client, headers, "Banco Falha", "checking", 300.0)
    _link_pluggy(db_session, user, ok_id, account_type="checking", external_account_id="ext-ok", item_id="item-ok")
    _link_pluggy(db_session, user, bad_id, account_type="checking", external_account_id="ext-bad", item_id="item-bad")

    async def fake_fetch_accounts(item_id: str):
        if item_id == "item-bad":
            raise RuntimeError("Pluggy timeout")
        return [{"id": "ext-ok", "balance": 1200.00}]

    monkeypatch.setattr(pluggy_routes, "is_pluggy_configured", lambda: True)
    monkeypatch.setattr(pluggy_routes, "fetch_pluggy_accounts", fake_fetch_accounts)

    r = client.post("/open-finance/pluggy/refresh-balances", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["refreshed_accounts"] == 1
    assert len(body["errors"]) == 1
    assert body["errors"][0]["item_id"] == "item-bad"
    assert body["bank_balance_total"] == 1500.00
