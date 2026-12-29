"""Tests for Agent API Fase 1 (propose-only) + Pluggy webhook signature."""

import hashlib
import hmac
import json
import time
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from database.models import (
    AgentProposal,
    AuditLog,
    Category,
    OFPendingTransaction,
    Transaction,
    TransactionCategory,
    TransactionType,
    User,
)
from routes.open_finance_pluggy import _verify_pluggy_signature


def _auth(client: TestClient, email: str) -> dict[str, str]:
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "AgentPass123!", "full_name": "Agent User"},
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_key(client: TestClient, headers: dict, scopes: list[str], name: str = "Frey") -> str:
    r = client.post("/integrations/api-keys", headers=headers, json={"name": name, "scopes": scopes})
    assert r.status_code == 201, r.text
    return r.json()["api_key"]


AGENT_SCOPES = ["finance:read", "digest:read", "transactions:propose", "imports:propose"]


def test_agent_propose_is_propose_only_and_idempotent(client: TestClient, db_session):
    headers = _auth(client, "agent_propose@example.com")
    acc = client.post("/accounts", headers=headers, json={"name": "Nubank", "type": "checking", "balance": 1000})
    assert acc.status_code == 201
    key = _make_key(client, headers, AGENT_SCOPES)
    agent = {"Authorization": f"Bearer {key}", "Idempotency-Key": "prop-1"}
    payload = {
        "description": "Fatura internet",
        "amount": 119.9,
        "type": "expense",
        "transaction_date": date.today().isoformat(),
        "category_name": "Moradia",
        "source": "gmail_invoice",
        "confidence": 0.9,
    }
    r = client.post("/agent/v1/transactions/propose", headers=agent, json=payload)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pending"
    assert body["created_transaction"] is False
    # Propose-only: no Transaction was created.
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(AgentProposal).count() == 1

    # Replay with same key + payload returns the original result, no duplicate.
    replay = client.post("/agent/v1/transactions/propose", headers=agent, json=payload)
    assert replay.status_code == 201
    assert replay.json()["proposal_id"] == body["proposal_id"]
    assert replay.json()["idempotent_replay"] is True
    assert db_session.query(AgentProposal).count() == 1

    # Same key, different payload -> 409.
    conflict = client.post(
        "/agent/v1/transactions/propose", headers=agent, json={**payload, "amount": 999}
    )
    assert conflict.status_code == 409

    # Missing idempotency key -> 400.
    missing = client.post(
        "/agent/v1/transactions/propose",
        headers={"Authorization": f"Bearer {key}"},
        json=payload,
    )
    assert missing.status_code == 400

    # Audit trail records the agent write.
    audit = client.get("/agent/v1/audit?actor=agent", headers={"Authorization": f"Bearer {key}"})
    assert audit.status_code == 200
    items = audit.json()["items"]
    assert any(i["action"] == "propose_transaction" and i["idempotency_key"] == "prop-1" for i in items)
    assert db_session.query(AuditLog).filter(AuditLog.actor_type == "agent").count() >= 1

    # Proposal shows up in the unified pending queue.
    pending = client.get("/agent/v1/pending", headers={"Authorization": f"Bearer {key}"})
    assert pending.status_code == 200
    assert pending.json()["counts"]["agent_proposals"] == 1


def test_agent_scopes_and_legacy_expansion(client: TestClient):
    headers = _auth(client, "agent_scopes@example.com")
    read_only = _make_key(client, headers, ["finance:read"], name="ReadOnly")
    r = client.post(
        "/agent/v1/transactions/propose",
        headers={"Authorization": f"Bearer {read_only}", "Idempotency-Key": "x1"},
        json={"description": "X", "amount": 10, "transaction_date": date.today().isoformat()},
    )
    assert r.status_code == 403
    # digest requires digest:read, not just finance:read
    assert client.get("/agent/v1/digest", headers={"Authorization": f"Bearer {read_only}"}).status_code == 403

    # Legacy read/write scopes expand to read/propose (never direct write).
    legacy = _make_key(client, headers, ["read", "write"], name="Legacy")
    assert client.get("/agent/v1/digest", headers={"Authorization": f"Bearer {legacy}"}).status_code == 200
    r = client.post(
        "/agent/v1/transactions/propose",
        headers={"Authorization": f"Bearer {legacy}", "Idempotency-Key": "legacy-1"},
        json={"description": "Legado", "amount": 10, "transaction_date": date.today().isoformat()},
    )
    assert r.status_code == 201

    # Unknown / dangerous scopes are rejected at key creation.
    for scopes in (["pay"], ["transfer"], ["transactions:write"], ["delete"]):
        bad = client.post(
            "/integrations/api-keys", headers=headers, json={"name": "Bad", "scopes": scopes}
        )
        assert bad.status_code == 422, scopes

    # No auth / bad key.
    assert client.get("/agent/v1/pending").status_code == 401
    assert (
        client.get("/agent/v1/pending", headers={"Authorization": "Bearer mony_live_invalid"}).status_code
        == 401
    )


def test_agent_isolation_between_users(client: TestClient, db_session):
    headers_a = _auth(client, "agent_a@example.com")
    headers_b = _auth(client, "agent_b@example.com")
    key_a = _make_key(client, headers_a, AGENT_SCOPES, name="Agente A")
    key_b = _make_key(client, headers_b, AGENT_SCOPES, name="Agente B")

    r = client.post(
        "/agent/v1/transactions/propose",
        headers={"Authorization": f"Bearer {key_a}", "Idempotency-Key": "iso-1"},
        json={"description": "Só do A", "amount": 50, "transaction_date": date.today().isoformat()},
    )
    assert r.status_code == 201

    pending_b = client.get("/agent/v1/pending", headers={"Authorization": f"Bearer {key_b}"})
    assert pending_b.json()["counts"]["agent_proposals"] == 0
    audit_b = client.get("/agent/v1/audit?actor=agent", headers={"Authorization": f"Bearer {key_b}"})
    assert audit_b.json()["items"] == []

    # Same idempotency key under another user is independent.
    r_b = client.post(
        "/agent/v1/transactions/propose",
        headers={"Authorization": f"Bearer {key_b}", "Idempotency-Key": "iso-1"},
        json={"description": "Do B", "amount": 60, "transaction_date": date.today().isoformat()},
    )
    assert r_b.status_code == 201
    assert r_b.json()["proposal_id"] != r.json()["proposal_id"]


def test_agent_digest_and_pending_expose_open_finance(client: TestClient, db_session):
    headers = _auth(client, "agent_digest@example.com")
    acc = client.post("/accounts", headers=headers, json={"name": "Cartão Nubank", "type": "credit_card", "balance": 0})
    assert acc.status_code == 201
    account_id = UUID(acc.json()["id"])
    user = db_session.query(User).filter(User.email == "agent_digest@example.com").first()

    db_session.add(
        OFPendingTransaction(
            id=uuid4(),
            user_id=user.id,
            linked_account_id=None,
            mony_account_id=account_id,
            external_id="tx-1",
            dedup_hash="hash-1",
            type=TransactionType.EXPENSE,
            amount=Decimal("89.90"),
            description="MERCADO LIVRE",
            transaction_date=date.today(),
            suggested_category_name="Compras",
            status="pending",
            origin_metadata={"provider": "pluggy", "category_source": "user_rule", "category_confidence": 0.95},
        )
    )
    # Existing transaction for duplicate/uncategorized detection.
    db_session.add(
        Transaction(
            id=uuid4(),
            user_id=user.id,
            account_id=account_id,
            type=TransactionType.EXPENSE,
            amount=Decimal("89.90"),
            description="Mercado Livre",
            transaction_date=date.today(),
        )
    )
    db_session.commit()

    key = _make_key(client, headers, AGENT_SCOPES)
    agent = {"Authorization": f"Bearer {key}"}

    pending = client.get("/agent/v1/pending", headers=agent)
    assert pending.status_code == 200
    of_items = pending.json()["open_finance_pending"]
    assert len(of_items) == 1
    assert of_items[0]["suggested_category_name"] == "Compras"
    assert of_items[0]["suggested_account_name"] == "Cartão Nubank"
    assert of_items[0]["category_confidence"] == 0.95

    digest = client.get("/agent/v1/digest", headers=agent)
    assert digest.status_code == 200, digest.text
    body = digest.json()
    assert body["pending_counts"]["open_finance_pending"] == 1
    assert body["open_finance_pending_new"][0]["description"] == "MERCADO LIVRE"
    assert any(i["description"] == "Mercado Livre" for i in body["uncategorized_transactions"])
    assert "due_next_7_days" in body and "budgets" in body and "goals" in body

    # Import preview classifies the duplicate and writes nothing.
    preview = client.post(
        "/agent/v1/imports/preview",
        headers={**agent, "Idempotency-Key": "imp-1"},
        json={
            "source": "ofx",
            "items": [
                {"description": "Mercado Livre", "amount": 89.9, "transaction_date": date.today().isoformat()},
                {"description": "Padaria nova", "amount": 25, "transaction_date": date.today().isoformat()},
                {"description": "Padaria nova", "amount": 25, "transaction_date": date.today().isoformat()},
            ],
        },
    )
    assert preview.status_code == 200, preview.text
    classifications = [i["classification"] for i in preview.json()["items"]]
    assert classifications[0].startswith("duplicate")
    assert classifications[1] == "new"
    assert classifications[2] == "duplicate_in_batch"
    assert preview.json()["created_transaction"] is False
    assert db_session.query(Transaction).count() == 1


def test_pluggy_webhook_signature_verification(monkeypatch):
    body = json.dumps({"event": "transactions/created", "itemId": "item-1"}).encode()
    secret = "whsec_" + "a" * 64
    ts = str(int(time.time()))
    signature = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    header = f"t={ts},v1={signature}"

    # No secret configured: unsigned deliveries accepted (Pluggy behaviour).
    monkeypatch.delenv("PLUGGY_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("PLUGGY_WEBHOOK_SECRET_OLD", raising=False)
    assert _verify_pluggy_signature(body, None) is True

    # Secret configured: fail-closed.
    monkeypatch.setenv("PLUGGY_WEBHOOK_SECRET", secret)
    assert _verify_pluggy_signature(body, header) is True
    assert _verify_pluggy_signature(body, None) is False
    assert _verify_pluggy_signature(body, f"t={ts},v1={'0' * 64}") is False
    stale_ts = str(int(time.time()) - 3600)
    stale_sig = hmac.new(secret.encode(), f"{stale_ts}.".encode() + body, hashlib.sha256).hexdigest()
    assert _verify_pluggy_signature(body, f"t={stale_ts},v1={stale_sig}") is False
    # Tampered body fails.
    assert _verify_pluggy_signature(body + b" ", header) is False


def test_agent_open_finance_status_diagnosis(client: TestClient, db_session, monkeypatch):
    monkeypatch.delenv("PLUGGY_CLIENT_ID", raising=False)
    monkeypatch.delenv("PLUGGY_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("PLUGGY_WEBHOOK_SECRET", raising=False)
    headers = _auth(client, "agent_of_status@example.com")
    key = _make_key(client, headers, AGENT_SCOPES)
    r = client.get(
        "/agent/v1/open-finance/status", headers={"Authorization": f"Bearer {key}"}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["pluggy_configured"] is False
    assert body["linked_accounts"] == []
    assert "no_linked_accounts" in body["diagnosis"]
    assert "pluggy_credentials_not_configured" in body["diagnosis"]
    assert body["expected_webhook_url"].endswith("/open-finance/pluggy/webhook")
    # Read scope required.
    no_scope = _make_key(client, headers, ["digest:read"], name="DigestOnly")
    assert (
        client.get(
            "/agent/v1/open-finance/status",
            headers={"Authorization": f"Bearer {no_scope}"},
        ).status_code
        == 403
    )


def test_pluggy_webhook_unknown_item_is_reported(client: TestClient, monkeypatch):
    monkeypatch.delenv("PLUGGY_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("PLUGGY_WEBHOOK_SECRET_OLD", raising=False)
    r = client.post(
        "/open-finance/pluggy/webhook",
        json={"event": "transactions/created", "itemId": "item-desconhecido"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["processed"] is False
    assert r.json()["reason"] == "no_active_linked_account_for_item"


def test_sheet_mirror_calibration_idempotent(client: TestClient, db_session):
    headers = _auth(client, "agent_mirror@example.com")
    key = _make_key(client, headers, AGENT_SCOPES + ["mirror:write"])
    agent = {"Authorization": f"Bearer {key}", "Idempotency-Key": "mirror-1"}
    payload = {
        "source": "sheet_mirror_2026_12",
        "budgets": [{"category": "Casa", "limit_amount": 3600}],
        "replace_budgets": True,
        "total_monthly_limit": 8700,
        "goal": {"name": "Reserva de emergência", "target_amount": 30000,
                 "target_date": "2027-06-12"},
        "recurring": [{"description": "SPOTIFY", "amount": 23.90,
                       "category_name": "Diversão", "day_of_month": 6,
                       "payment_method": "credit_card", "account_name": "Cartão XP"}],
        "deactivate_recurring_patterns": ["apple icloud"],
        "category_rules": [{"pattern": "spotify", "category_name": "Diversão"}],
        "transactions": [
            {"external_id": "sheet-2026-12-1", "description": "SPOTIFY", "amount": 23.90,
             "transaction_date": "2026-12-06", "statement_month": "2026-12",
             "category_name": "Diversão", "account_name": "Cartão XP", "paid": False},
            {"external_id": "sheet-2026-12-2", "description": "Pagamento", "amount": 4473.26,
             "type": "income", "transaction_date": "2026-12-05",
             "statement_month": "2026-12", "account_name": "Bradesco", "paid": True},
        ],
        "dismiss_ai_suggestion_modules": ["budgets"],
    }
    r = client.post("/agent/v1/sync/sheet-mirror", headers=agent, json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["budgets_upserted"] == 1 and body["goal_updated"] is True
    assert body["recurring_upserted"] == 1 and body["category_rules_upserted"] == 1
    assert body["transactions_created"] == 2

    # Replay is idempotent; a second run with a new key updates, never duplicates.
    replay = client.post("/agent/v1/sync/sheet-mirror", headers=agent, json=payload)
    assert replay.json()["idempotent_replay"] is True
    again = client.post(
        "/agent/v1/sync/sheet-mirror",
        headers={"Authorization": f"Bearer {key}", "Idempotency-Key": "mirror-2"},
        json=payload,
    )
    assert again.json()["transactions_created"] == 0
    assert again.json()["transactions_updated"] == 2
    assert db_session.query(Transaction).count() == 2

    state = client.get("/agent/v1/state?month=2026-12", headers={"Authorization": f"Bearer {key}"})
    assert state.status_code == 200, state.text
    sbody = state.json()
    assert sbody["budgets"][0]["limit_amount"] == 3600
    assert sbody["goals"][0]["target_amount"] == 30000
    assert sbody["monthly_totals"]["2026-12"]["income"] == 4473.26
    assert len(sbody["month_transactions"]) == 2
    assert sbody["category_rules"][0]["pattern"] == "spotify"

    # A partial-scope key cannot mirror.
    partial = _make_key(client, headers, ["finance:read", "transactions:propose"], name="Partial")
    denied = client.post(
        "/agent/v1/sync/sheet-mirror",
        headers={"Authorization": f"Bearer {partial}", "Idempotency-Key": "mirror-3"},
        json=payload,
    )
    assert denied.status_code == 403


def test_ensure_mony_account_restores_soft_deleted_linked_account(client: TestClient, db_session):
    """Regression: linked OF account pointing at a soft-deleted Mony account.

    Previously _ensure_mony_account read linked.institution_name (not a column)
    and raised AttributeError, returning 500 on agent Open Finance sync.
    """
    from datetime import datetime, timedelta

    from database.models import Account, OFConsent, OFInstitution, OFLinkedAccount
    from routes.open_finance_pluggy import _ensure_mony_account

    headers = _auth(client, "agent_of_restore@example.com")
    acc = client.post("/accounts", headers=headers, json={"name": "MeuPluggy Conta corrente", "type": "checking", "balance": 0})
    assert acc.status_code == 201
    account_id = UUID(acc.json()["id"])
    user = db_session.query(User).filter(User.email == "agent_of_restore@example.com").first()

    inst = OFInstitution(
        id=uuid4(), external_id="pluggy-test", name="MeuPluggy",
        authorization_server_url="https://connect.pluggy.ai",
        token_endpoint="https://api.pluggy.ai/auth",
        accounts_endpoint="https://api.pluggy.ai/accounts",
        is_sandbox=False, is_active=True,
    )
    consent = OFConsent(
        id=uuid4(), user_id=user.id, institution_id=inst.id,
        authorization_url="https://connect.pluggy.ai",
        state_token="test-state-token",
        expires_at=datetime.utcnow() + timedelta(days=365),
    )
    linked = OFLinkedAccount(
        id=uuid4(), user_id=user.id, consent_id=consent.id, institution_id=inst.id,
        external_account_id="ext-1", account_type="checking", account_number_last4="2513",
        provider="pluggy", mony_account_id=account_id, is_active=True,
    )
    db_session.add_all([inst, consent, linked])
    acct = db_session.query(Account).filter(Account.id == account_id).first()
    acct.deleted_at = datetime.utcnow()
    db_session.commit()

    restored = _ensure_mony_account(db_session, linked)
    assert restored.id == account_id
    assert restored.deleted_at is None


def test_agent_pending_pagination_returns_all_items_and_total_counts(client: TestClient, db_session):
    headers = _auth(client, "agent_pending_page@example.com")
    acc = client.post("/accounts", headers=headers, json={"name": "Conta", "type": "checking", "balance": 0})
    assert acc.status_code == 201
    account_id = UUID(acc.json()["id"])
    user = db_session.query(User).filter(User.email == "agent_pending_page@example.com").first()
    for i in range(5):
        db_session.add(
            OFPendingTransaction(
                id=uuid4(), user_id=user.id, linked_account_id=None,
                mony_account_id=account_id, external_id=f"page-{i}",
                dedup_hash=f"page-hash-{i}", type=TransactionType.EXPENSE,
                amount=Decimal("10.00"), description=f"Item {i}",
                transaction_date=date.today(), status="pending",
            )
        )
    db_session.commit()
    key = _make_key(client, headers, AGENT_SCOPES)
    agent = {"Authorization": f"Bearer {key}"}

    page1 = client.get("/agent/v1/pending?limit=2&offset=0", headers=agent)
    assert page1.status_code == 200, page1.text
    assert page1.json()["counts"]["open_finance_pending"] == 5
    assert page1.json()["pagination"] == {"limit": 2, "offset": 0}
    page2 = client.get("/agent/v1/pending?limit=2&offset=2", headers=agent)
    page3 = client.get("/agent/v1/pending?limit=2&offset=4", headers=agent)
    ids = [
        item["id"]
        for page in (page1, page2, page3)
        for item in page.json()["open_finance_pending"]
    ]
    assert len(ids) == 5
    assert len(set(ids)) == 5
    assert client.get("/agent/v1/pending?limit=501", headers=agent).status_code == 422


def test_agent_reconcile_apply_approved_reconciliation(client: TestClient, db_session):
    headers = _auth(client, "agent_reconcile@example.com")
    acc = client.post("/accounts", headers=headers, json={"name": "Bradesco", "type": "checking", "balance": 1000})
    assert acc.status_code == 201
    account_id = UUID(acc.json()["id"])
    user = db_session.query(User).filter(User.email == "agent_reconcile@example.com").first()

    estimate = Transaction(
        id=uuid4(), user_id=user.id, account_id=account_id,
        type=TransactionType.EXPENSE, amount=Decimal("64.90"),
        description="APPLE ONE", transaction_date=date(2026, 12, 1),
        statement_month="2026-12", is_reconciled=False, tags=["previsto"],
    )
    db_session.add(estimate)
    pendings = {}
    for name, amount, desc in [
        ("new", "50.00", "GIASSI"), ("dup", "30.00", "JA LANCADO"),
        ("move", "4575.00", "PAGTO FATURA"), ("est", "64.90", "APPLE.COM/BILL"),
        ("hold", "292.97", "CALCARD"),
    ]:
        row = OFPendingTransaction(
            id=uuid4(), user_id=user.id, linked_account_id=None,
            mony_account_id=account_id, external_id=f"rec-{name}",
            dedup_hash=f"rec-hash-{name}", type=TransactionType.EXPENSE,
            amount=Decimal(amount), description=desc,
            transaction_date=date(2026, 12, 8), status="pending",
            suggested_category_name="Outros",
        )
        pendings[name] = row
        db_session.add(row)
    db_session.commit()

    key = _make_key(client, headers, AGENT_SCOPES)
    agent = {"Authorization": f"Bearer {key}", "Idempotency-Key": "rec-1"}
    payload = {"source": "of_reconciliation_test", "items": [
        {"pending_id": str(pendings["new"].id), "action": "approve",
         "category_name": "Mercado/ Compras", "statement_month": "2027-01",
         "description": "GIASSI SUPERMERCADOS"},
        {"pending_id": str(pendings["dup"].id), "action": "reject", "reason": "ja_lancada"},
        {"pending_id": str(pendings["move"].id), "action": "reject", "reason": "movimentacao"},
        {"pending_id": str(pendings["est"].id), "action": "correct_estimate",
         "match_description": "APPLE ONE", "match_statement_month": "2026-12",
         "match_amount": 64.90},
    ]}
    r = client.post("/agent/v1/open-finance/reconcile-apply", headers=agent, json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["approved_created"] == 1
    assert body["rejected"] == 2
    assert body["estimates_corrected"] == 1
    assert [p["description"] for p in body["remaining_pending"]] == ["CALCARD"]

    txs = db_session.query(Transaction).all()
    assert len(txs) == 2  # estimate + approved new, no duplicates
    created = next(t for t in txs if t.description == "GIASSI SUPERMERCADOS")
    assert created.statement_month == "2027-01" and created.is_reconciled is True
    db_session.refresh(estimate)
    assert estimate.is_reconciled is True and "paid" in estimate.tags

    # Replay and re-apply with a fresh key are both idempotent.
    replay = client.post("/agent/v1/open-finance/reconcile-apply", headers=agent, json=payload)
    assert replay.json()["idempotent_replay"] is True
    again = client.post(
        "/agent/v1/open-finance/reconcile-apply",
        headers={"Authorization": f"Bearer {key}", "Idempotency-Key": "rec-2"},
        json=payload,
    )
    assert again.json()["already_resolved"] == 4
    assert db_session.query(Transaction).count() == 2

    # Partial-scope key cannot apply a reconciliation.
    partial = _make_key(client, headers, ["finance:read"], name="PartialRec")
    denied = client.post(
        "/agent/v1/open-finance/reconcile-apply",
        headers={"Authorization": f"Bearer {partial}", "Idempotency-Key": "rec-3"},
        json=payload,
    )
    assert denied.status_code == 403


def test_agent_reconcile_apply_shared_or_deleted_external_id(client: TestClient, db_session):
    """Regression: unique (user, external_id, source) covers soft-deleted rows
    and distinct pendings can share an external_id; neither may 500 the batch."""
    from datetime import datetime

    headers = _auth(client, "agent_reconcile_ext@example.com")
    acc = client.post("/accounts", headers=headers, json={"name": "Bradesco", "type": "checking", "balance": 0})
    account_id = UUID(acc.json()["id"])
    user = db_session.query(User).filter(User.email == "agent_reconcile_ext@example.com").first()
    db_session.add(Transaction(
        id=uuid4(), user_id=user.id, account_id=account_id,
        type=TransactionType.INCOME, amount=Decimal("0.01"),
        description="RENDIMENTO ANTIGO", transaction_date=date(2026, 11, 1),
        source="open_finance", external_id="shared-ext", deleted_at=datetime.utcnow(),
    ))
    rows = []
    for i in range(2):
        row = OFPendingTransaction(
            id=uuid4(), user_id=user.id, linked_account_id=None,
            mony_account_id=account_id, external_id="shared-ext",
            dedup_hash=f"shared-hash-{i}", type=TransactionType.INCOME,
            amount=Decimal("0.01"), description="RENTAB.INVEST",
            transaction_date=date(2026, 11, 10 + i), status="pending",
        )
        rows.append(row)
        db_session.add(row)
    db_session.commit()
    key = _make_key(client, headers, AGENT_SCOPES)
    r = client.post(
        "/agent/v1/open-finance/reconcile-apply",
        headers={"Authorization": f"Bearer {key}", "Idempotency-Key": "rec-ext-1"},
        json={"items": [{"pending_id": str(r.id), "action": "approve",
                         "category_name": "Economia/ Investimento"} for r in rows]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["approved_created"] == 2
    assert r.json()["remaining_pending"] == []


def test_agent_open_finance_investments_diagnosis(client: TestClient, db_session, monkeypatch):
    """Diagnostic endpoint replays sync-pluggy store/skip rules per position."""
    from datetime import datetime, timedelta

    import routes.agent as agent_routes
    from database.models import (
        InvestmentAsset,
        OFConsent,
        OFInstitution,
        OFLinkedAccount,
    )

    monkeypatch.setenv("PLUGGY_CLIENT_ID", "test-id")
    monkeypatch.setenv("PLUGGY_CLIENT_SECRET", "test-secret")

    async def fake_fetch(item_id: str):
        assert item_id == "item-sofisa-123456"
        return [
            {
                "id": "pos-cdb-1",
                "code": None,
                "name": "CDB Sofisa 110% CDI",
                "type": "FIXED_INCOME",
                "subtype": "CDB",
                "quantity": 1,
                "value": 13500.0,
                "balance": 14000.0,
                "institution": {"name": "Banco Sofisa"},
            },
            {
                "id": "pos-empty-2",
                "code": None,
                "name": "CDB Zerado",
                "type": "FIXED_INCOME",
                "subtype": "CDB",
                "quantity": 0,
                "value": 0,
                "balance": 0,
                "institution": {"name": "Banco Sofisa"},
            },
        ]

    monkeypatch.setattr(agent_routes, "fetch_pluggy_investments", fake_fetch)

    headers = _auth(client, "agent_of_investments@example.com")
    user = db_session.query(User).filter(User.email == "agent_of_investments@example.com").first()
    inst = OFInstitution(
        id=uuid4(), external_id="pluggy-sofisa", name="MeuPluggy",
        authorization_server_url="https://connect.pluggy.ai",
        token_endpoint="https://api.pluggy.ai/auth",
        accounts_endpoint="https://api.pluggy.ai/accounts",
        is_sandbox=False, is_active=True,
    )
    consent = OFConsent(
        id=uuid4(), user_id=user.id, institution_id=inst.id,
        authorization_url="https://connect.pluggy.ai",
        state_token="state-inv", status="AUTHORIZED",
        expires_at=datetime.utcnow() + timedelta(days=365),
    )
    linked = OFLinkedAccount(
        id=uuid4(), user_id=user.id, consent_id=consent.id, institution_id=inst.id,
        external_account_id="ext-sofisa", external_item_id="item-sofisa-123456",
        account_type="checking", account_number_last4="8138",
        provider="pluggy", is_active=True,
    )
    stored = InvestmentAsset(
        id=uuid4(), user_id=user.id, ticker="CDBSOFISA110CDI", name="CDB Sofisa 110% CDI",
        asset_class="fixed_income", broker="Banco Sofisa",
        quantity=Decimal("1"), average_price=Decimal("14000"),
        external_id="pos-cdb-1",
    )
    db_session.add_all([inst, consent, linked, stored])
    db_session.commit()

    key = _make_key(client, headers, AGENT_SCOPES)
    r = client.get(
        "/agent/v1/open-finance/investments", headers={"Authorization": f"Bearer {key}"}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["pluggy_configured"] is True
    (item,) = body["pluggy_items"]
    assert item["item_id_suffix"] == "123456"
    assert item["positions_count"] == 2
    assert item["positions_total_balance"] == 14000.0
    by_id = {p["pluggy_id_suffix"]: p for p in item["positions"]}
    assert by_id["-cdb-1"]["sync_would_store"] is True
    assert by_id["-cdb-1"]["derived_asset_class"] == "fixed_income"
    assert by_id["mpty-2"]["sync_would_store"] is False
    assert by_id["mpty-2"]["sync_skip_reason"] == "non_positive_quantity_or_balance"
    assert body["stored_active_count"] == 1
    assert body["stored_active_total_value"] == 14000.0
    assert body["stored_assets"][0]["broker"] == "Banco Sofisa"
    # Read scope required.
    no_scope = _make_key(client, headers, ["digest:read"], name="DigestOnlyInv")
    assert (
        client.get(
            "/agent/v1/open-finance/investments",
            headers={"Authorization": f"Bearer {no_scope}"},
        ).status_code
        == 403
    )


def _make_category(db_session, user_id, name, is_system=False):
    existing = (
        db_session.query(Category)
        .filter(Category.user_id == user_id, Category.name == name, Category.deleted_at.is_(None))
        .first()
    )
    if existing is not None:
        if is_system:
            existing.is_system = True
            db_session.flush()
        return existing
    cat = Category(id=uuid4(), user_id=user_id, name=name, slug=name.lower().replace(" ", "-"),
                   is_system=is_system)
    db_session.add(cat)
    db_session.flush()
    return cat


def _make_tx_with_category(db_session, user_id, account_id, description, category):
    tx = Transaction(
        id=uuid4(), user_id=user_id, account_id=account_id,
        type=TransactionType.EXPENSE, amount=Decimal("10.00"),
        description=description, transaction_date=date(2026, 12, 29),
        statement_month="2026-12",
    )
    db_session.add(tx)
    db_session.flush()
    db_session.add(TransactionCategory(transaction_id=tx.id, category_id=category.id,
                                       percentage=Decimal("100")))
    db_session.commit()
    return tx


def test_agent_update_transaction_category(client: TestClient, db_session):
    headers = _auth(client, "agent_txcat@example.com")
    acc = client.post("/accounts", headers=headers, json={"name": "Bradesco", "type": "checking", "balance": 1000})
    assert acc.status_code == 201
    account_id = UUID(acc.json()["id"])
    user = db_session.query(User).filter(User.email == "agent_txcat@example.com").first()
    outros = _make_category(db_session, user.id, "Outros")
    casa = _make_category(db_session, user.id, "Casa")
    db_session.commit()
    tx = _make_tx_with_category(db_session, user.id, account_id, "PIX MAIARA", outros)

    key = _make_key(client, headers, AGENT_SCOPES + ["mirror:write"])
    payload = {"source": "test", "reason": "correcao do usuario", "items": [
        {"transaction_id": str(tx.id), "category_name": "Casa"},
    ]}
    agent = {"Authorization": f"Bearer {key}", "Idempotency-Key": "txcat-1"}
    r = client.post("/agent/v1/transactions/update-category", headers=agent, json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["updated"] == 1 and body["already_in_category"] == 0
    assert body["results"][0]["category_before"] == ["Outros"]
    assert body["results"][0]["category_after"] == "Casa"
    links = db_session.query(TransactionCategory).filter(TransactionCategory.transaction_id == tx.id).all()
    assert [link.category_id for link in links] == [casa.id]

    # Replay with the same key returns the stored result.
    replay = client.post("/agent/v1/transactions/update-category", headers=agent, json=payload)
    assert replay.json()["idempotent_replay"] is True

    # Fresh key: already in the target category, no change.
    again = client.post("/agent/v1/transactions/update-category",
                        headers={"Authorization": f"Bearer {key}", "Idempotency-Key": "txcat-2"},
                        json=payload)
    assert again.json()["already_in_category"] == 1

    # Unknown category -> 404 and NO category is created by this endpoint.
    before = db_session.query(Category).count()
    missing = client.post("/agent/v1/transactions/update-category",
                          headers={"Authorization": f"Bearer {key}", "Idempotency-Key": "txcat-3"},
                          json={"items": [{"transaction_id": str(tx.id), "category_name": "NaoExiste"}]})
    assert missing.status_code == 404
    assert db_session.query(Category).count() == before

    # Missing idempotency key -> 400; read-only key -> 403.
    no_key = client.post("/agent/v1/transactions/update-category",
                         headers={"Authorization": f"Bearer {key}"}, json=payload)
    assert no_key.status_code == 400
    partial = _make_key(client, headers, ["finance:read"], name="PartialTxCat")
    denied = client.post("/agent/v1/transactions/update-category",
                         headers={"Authorization": f"Bearer {partial}", "Idempotency-Key": "txcat-4"},
                         json=payload)
    assert denied.status_code == 403


def test_agent_categories_listing_and_remove_guards(client: TestClient, db_session):
    headers = _auth(client, "agent_catremove@example.com")
    acc = client.post("/accounts", headers=headers, json={"name": "Conta", "type": "checking", "balance": 0})
    assert acc.status_code == 201
    account_id = UUID(acc.json()["id"])
    user = db_session.query(User).filter(User.email == "agent_catremove@example.com").first()
    used = _make_category(db_session, user.id, "Alimentação")
    _make_category(db_session, user.id, "Lazer")
    empty = _make_category(db_session, user.id, "Temporaria")
    system = _make_category(db_session, user.id, "Sistema", is_system=True)
    db_session.commit()
    _make_tx_with_category(db_session, user.id, account_id, "BURGER KING", used)

    key = _make_key(client, headers, AGENT_SCOPES + ["mirror:write"])
    agent = {"Authorization": f"Bearer {key}"}

    listing = client.get("/agent/v1/categories", headers=agent)
    assert listing.status_code == 200, listing.text
    by_name = {c["name"]: c for c in listing.json()["categories"]}
    assert by_name["Alimentação"]["transaction_count"] == 1
    assert by_name["Lazer"]["transaction_count"] == 0
    assert by_name["Lazer"]["created_at"] is not None

    # Category still in use -> 409, nothing removed.
    in_use = client.post("/agent/v1/categories/remove",
                         headers={**agent, "Idempotency-Key": "catrm-1"},
                         json={"category_name": "Alimentação", "reason": "teste"})
    assert in_use.status_code == 409
    assert db_session.query(Category).filter(Category.id == used.id, Category.deleted_at.is_(None)).count() == 1

    # System category -> 409.
    sys_r = client.post("/agent/v1/categories/remove",
                        headers={**agent, "Idempotency-Key": "catrm-2"},
                        json={"category_name": "Sistema"})
    assert sys_r.status_code == 409

    # Empty category -> removed (soft delete); fresh-key retry -> already_removed.
    removed = client.post("/agent/v1/categories/remove",
                          headers={**agent, "Idempotency-Key": "catrm-3"},
                          json={"category_name": "Temporaria", "reason": "criada por engano"})
    assert removed.status_code == 200, removed.text
    assert removed.json()["outcome"] == "removed"
    db_session.expire_all()
    assert db_session.query(Category).filter(Category.id == empty.id, Category.deleted_at.isnot(None)).count() == 1
    again = client.post("/agent/v1/categories/remove",
                        headers={**agent, "Idempotency-Key": "catrm-4"},
                        json={"category_name": "Temporaria"})
    assert again.json()["outcome"] == "already_removed"
