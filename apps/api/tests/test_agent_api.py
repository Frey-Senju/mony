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
    OFPendingTransaction,
    Transaction,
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
