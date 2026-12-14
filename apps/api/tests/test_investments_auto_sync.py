"""
Automatic investments sync coupled to the Open Finance transaction sync.

Covers:
  1. Connecting a Pluggy item (transaction sync) also syncs investments.
  2. The Pluggy webhook re-syncs investments after the debounce window, and
     is debounced inside the window.
  3. The daily cron syncs investments for users whose transactions synced.
  4. A failure in the investments fetch never breaks the transaction sync
     (webhook still returns 200, accounts synced, pendings staged) and is
     recorded on the per-user sync state.
  5. Idempotency: repeated automatic syncs never duplicate positions.
"""

from datetime import datetime, timedelta

import services.investments_sync as inv_sync_service
from database.models import InvestmentSyncState


def _register_headers(client, email: str):
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "SecurePassword123!", "full_name": "Auto Sync User"},
    )
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _connect_item(client, headers, item_id="sandbox-nubank-item-1"):
    r = client.post(
        "/open-finance/pluggy/items",
        headers=headers,
        json={"item_id": item_id, "institution_name": "Nubank"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _expire_debounce(db_session):
    state = db_session.query(InvestmentSyncState).first()
    assert state is not None
    state.last_synced_at = datetime.utcnow() - timedelta(hours=2)
    db_session.commit()


def _positions_with_petr4_qty(item_id, qty):
    return [
        {
            "id": f"{item_id}-inv-petr4",
            "code": "PETR4",
            "name": "PETROBRAS PN",
            "type": "EQUITY",
            "subtype": "STOCK",
            "quantity": qty,
            "value": 40.00,
            "balance": 40.00 * qty,
            "institution": {"name": "XP Investimentos"},
        },
        {
            "id": f"{item_id}-inv-mxrf11",
            "code": "MXRF11",
            "name": "MAXI RENDA FII",
            "type": "EQUITY",
            "subtype": "REAL_ESTATE_FUND",
            "quantity": 250,
            "value": 9.80,
            "balance": 2450.00,
            "institution": {"name": "XP Investimentos"},
        },
        {
            "id": f"{item_id}-inv-cdb",
            "code": "CDB-110CDI",
            "name": "CDB 110% CDI Liquidez Diária",
            "type": "FIXED_INCOME",
            "subtype": "CDB",
            "quantity": 1,
            "value": 10000.00,
            "balance": 10450.00,
            "rate": 110,
            "rateType": "CDI",
            "institution": {"name": "XP Investimentos"},
        },
    ]


def _portfolio(client, headers):
    r = client.get("/investments/portfolio", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_connect_item_also_syncs_investments(client):
    headers = _register_headers(client, "auto_inv_connect@example.com")
    data = _connect_item(client, headers)
    # The transaction sync on connect must have coupled the investments sync.
    assert data["investments_status"] == "ok"
    assert data["investments_synced"] == 3

    pdata = _portfolio(client, headers)
    assert pdata["summary"]["assets_count"] == 3
    tickers = {a["ticker"] for a in pdata["assets"]}
    assert tickers == {"PETR4", "MXRF11", "CDB-110CDI"}


def test_webhook_syncs_investments_after_debounce_window(client, db_session, monkeypatch):
    headers = _register_headers(client, "auto_inv_webhook@example.com")
    _connect_item(client, headers)

    # Inside the debounce window the webhook must NOT re-sync investments,
    # even though Pluggy positions changed upstream.
    async def fake_fetch_changed(item_id):
        return _positions_with_petr4_qty(item_id, 200)

    monkeypatch.setattr(inv_sync_service, "_default_fetch", fake_fetch_changed)
    r = client.post(
        "/open-finance/pluggy/webhook",
        json={"event": "transactions/created", "itemId": "sandbox-nubank-item-1"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["accounts_synced"] == 2
    assert set(body["investments_sync"].values()) == {"debounced"}
    petr4 = next(a for a in _portfolio(client, headers)["assets"] if a["ticker"] == "PETR4")
    assert float(petr4["quantity"]) == 100.0

    # After the window, the same webhook syncs investments in place.
    _expire_debounce(db_session)
    r2 = client.post(
        "/open-finance/pluggy/webhook",
        json={"event": "transactions/created", "itemId": "sandbox-nubank-item-1"},
    )
    assert r2.status_code == 200, r2.text
    assert set(r2.json()["investments_sync"].values()) == {"ok"}
    pdata = _portfolio(client, headers)
    assert pdata["summary"]["assets_count"] == 3  # updated in place, no duplicates
    petr4 = next(a for a in pdata["assets"] if a["ticker"] == "PETR4")
    assert float(petr4["quantity"]) == 200.0


def test_investments_failure_never_breaks_transaction_sync(client, db_session, monkeypatch):
    headers = _register_headers(client, "auto_inv_failure@example.com")
    _connect_item(client, headers)
    _expire_debounce(db_session)

    async def failing_fetch(item_id):
        raise RuntimeError("pluggy investments exploded")

    monkeypatch.setattr(inv_sync_service, "_default_fetch", failing_fetch)
    r = client.post(
        "/open-finance/pluggy/webhook",
        json={"event": "transactions/created", "itemId": "sandbox-nubank-item-1"},
    )
    # Transaction sync is untouched: webhook succeeds and accounts synced.
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["accounts_synced"] == 2
    assert set(body["investments_sync"].values()) == {"error"}

    # Pendings staged by the transaction sync are still there.
    pending = client.get("/open-finance/pluggy/pending", headers=headers)
    assert pending.status_code == 200
    assert pending.json()["pending_count"] >= 1

    # The failure was recorded for diagnosis, and positions were not wiped.
    state = db_session.query(InvestmentSyncState).first()
    assert state.last_status == "error"
    assert "pluggy investments exploded" in (state.last_error or "")
    assert _portfolio(client, headers)["summary"]["assets_count"] == 3


def test_cron_syncs_investments_with_transactions(client, db_session, monkeypatch):
    import routes.cron as cron_routes

    headers = _register_headers(client, "auto_inv_cron@example.com")
    _connect_item(client, headers)
    _expire_debounce(db_session)

    async def fake_fetch_changed(item_id):
        return _positions_with_petr4_qty(item_id, 300)

    monkeypatch.setattr(inv_sync_service, "_default_fetch", fake_fetch_changed)
    monkeypatch.setattr(cron_routes, "is_pluggy_configured", lambda: True)
    monkeypatch.setenv("CRON_SECRET", "cron-secret-for-tests")

    r = client.get("/cron/daily", headers={"Authorization": "Bearer cron-secret-for-tests"})
    assert r.status_code == 200, r.text
    report = r.json()
    assert report["pluggy_accounts_synced"] >= 2
    assert report["pluggy_investments_users"] == 1
    assert report["pluggy_investments_synced"] == 3

    petr4 = next(a for a in _portfolio(client, headers)["assets"] if a["ticker"] == "PETR4")
    assert float(petr4["quantity"]) == 300.0


def test_auto_sync_failure_preserves_callers_uncommitted_work(client, db_session):
    """Regression (production incident): on Postgres a failed statement
    aborts the whole transaction. The auto sync must confine its failures
    to its savepoint so the caller's uncommitted transaction-sync work
    still commits afterwards."""
    import asyncio
    from uuid import uuid4

    from database.models import Notification, NotificationType

    headers = _register_headers(client, "auto_inv_savepoint@example.com")
    _connect_item(client, headers)
    _expire_debounce(db_session)

    state = db_session.query(InvestmentSyncState).first()
    uid = state.user_id

    # Simulate the transaction sync's uncommitted work in the same session.
    db_session.add(
        Notification(
            id=uuid4(),
            user_id=uid,
            type=NotificationType.CUSTOM,
            title="tx sync marker",
            message="must survive the investments failure",
            is_read=False,
        )
    )
    db_session.flush()

    async def failing_fetch(item_id):
        raise RuntimeError("boom mid auto sync")

    result = asyncio.run(
        inv_sync_service.auto_sync_investments(
            db_session, uid, trigger="webhook", fetch=failing_fetch
        )
    )
    assert result["status"] == "error"

    # The caller's session is still usable and its work commits.
    db_session.commit()
    titles = {n.title for n in db_session.query(Notification).filter(Notification.user_id == uid).all()}
    assert "tx sync marker" in titles
    state = db_session.query(InvestmentSyncState).filter(InvestmentSyncState.user_id == uid).first()
    assert state.last_status == "error"


def test_repeated_auto_syncs_do_not_duplicate_positions(client, db_session):
    headers = _register_headers(client, "auto_inv_idempotent@example.com")
    _connect_item(client, headers)

    for _ in range(2):
        _expire_debounce(db_session)
        r = client.post(
            "/open-finance/pluggy/webhook",
            json={"event": "item/updated", "itemId": "sandbox-nubank-item-1"},
        )
        assert r.status_code == 200, r.text
        assert set(r.json()["investments_sync"].values()) == {"ok"}

    pdata = _portfolio(client, headers)
    assert pdata["summary"]["assets_count"] == 3
    assert pdata["summary"]["total_value"] == 3650.00 + 2450.00 + 10450.00
