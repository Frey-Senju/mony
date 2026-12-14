"""
Pluggy investments sync service.

Single implementation of the broker/B3 positions sync, shared by:

* the manual ``POST /investments/sync-pluggy`` endpoint ("Sync Corretoras"), and
* the automatic sync coupled to the Open Finance transaction sync
  (Pluggy webhook, daily cron, agent ``of-sync`` and item registration),
  via :func:`auto_sync_investments`.

Positions are matched by the Pluggy position id (``external_id``) with a
ticker+broker fallback, so re-running a sync updates positions in place and
never duplicates them (fixed in PR #21 — do not regress).

The automatic path is best-effort by design: it runs inside a SAVEPOINT so a
failure rolls back only investment rows, never the transaction sync that
triggered it, and it never raises. A per-user debounce window
(``INVESTMENTS_AUTO_SYNC_MIN_INTERVAL_MINUTES``, default 15) recorded in
``investment_sync_states`` keeps webhook bursts from hammering Pluggy.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Awaitable, Callable, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from database.models import InvestmentAsset, InvestmentSyncState, OFLinkedAccount
from services.market_data import classify_b3_ticker, normalize_ticker
from services.pluggy_client import fetch_pluggy_investments as _default_fetch

logger = logging.getLogger(__name__)

FetchInvestments = Callable[[str], Awaitable[list[dict[str, Any]]]]

_schema_ensured = False


def ensure_investments_sync_schema() -> None:
    """Create ``investment_sync_states`` if missing (idempotent, additive).

    Production (Vercel serverless) has no automatic Alembic step, so — like
    the agent API's ``ensure_agent_schema`` — the table is ensured lazily on
    first use. Runs on its own engine connection, never on the caller's
    session, so a DDL failure cannot poison the request transaction.
    """
    global _schema_ensured
    if _schema_ensured:
        return
    try:
        from database.base import engine

        InvestmentSyncState.__table__.create(bind=engine, checkfirst=True)
    except Exception:  # noqa: BLE001 — sync must proceed; state falls back to error status
        logger.exception("Failed to ensure investment_sync_states table")
    _schema_ensured = True

AUTO_SYNC_MIN_INTERVAL = timedelta(
    minutes=int(os.getenv("INVESTMENTS_AUTO_SYNC_MIN_INTERVAL_MINUTES", "15"))
)

_principal_schema_ensured = False


def ensure_investment_principal_schema() -> None:
    """Add ``investment_assets.principal_amount`` if missing (idempotent).

    Same lazy pattern as :func:`ensure_investments_sync_schema`: production
    (Vercel serverless) has no Alembic step, so the additive column is
    ensured on first use, on its own engine connection.
    """
    global _principal_schema_ensured
    if _principal_schema_ensured:
        return
    try:
        import sqlalchemy as sa
        from database.base import engine

        with engine.begin() as conn:
            inspector = sa.inspect(conn)
            columns = {c["name"] for c in inspector.get_columns("investment_assets")}
            if "principal_amount" not in columns:
                conn.execute(
                    sa.text(
                        "ALTER TABLE investment_assets "
                        "ADD COLUMN principal_amount NUMERIC(18, 2)"
                    )
                )
    except Exception:  # noqa: BLE001 — sync must proceed; principal stays unset
        logger.exception("Failed to ensure investment_assets.principal_amount column")
    _principal_schema_ensured = True


def _resolve_principal(
    pos: dict[str, Any],
    existing: Optional[InvestmentAsset],
    *,
    balance: Decimal,
    qty: Decimal,
    old_qty: Decimal = Decimal("0"),
    is_new: bool,
) -> Optional[Decimal]:
    """Principal (valor aplicado) for a synced fixed-income position.

    Source order (Pluggy Investment fields):
    1. ``amountOriginal`` — amount originally invested; wins whenever the
       provider reports it.
    2. ``amountProfit`` — net profit to date; NOT shared through Open
       Finance (always null there), but direct connectors return it, so
       principal = balance - profit.
    3. R$1-quota derivation: bank CDBs shared via Open Finance (Sofisa
       case, verified in production 2026-12-14) return NO amount fields
       at all, but the position is denominated in R$ 1.00 quotas — the
       quantity is the amount invested in reais, the unit ``value`` is
       the gross quota price (>= 1, near 1) and ``balance`` is the net
       balance (<= quantity * value, taxes provisioned). When the shape
       matches tightly, principal = quantity * 1.00.
    4. Previously stored principal, scaled proportionally when the
       quantity changed (partial redemption keeps the same unit cost).
    5. No provider data and no stored principal (new position, or a
       position stored before principal tracking existed): baseline at
       the current balance — yield starts counting from this sync,
       never fabricated retroactively.
    """
    raw_original = pos.get("amountOriginal")
    if raw_original is not None:
        try:
            original = Decimal(str(raw_original))
        except Exception:  # noqa: BLE001 — malformed provider value
            original = Decimal("0")
        if original > 0:
            return original

    raw_profit = pos.get("amountProfit")
    if raw_profit is not None:
        try:
            derived = balance - Decimal(str(raw_profit))
        except Exception:  # noqa: BLE001
            derived = Decimal("0")
        if derived > 0:
            return derived

    unit_val = Decimal(str(pos.get("value") or 0))
    if (
        qty == qty.to_integral_value()
        and Decimal("1") <= unit_val < Decimal("2")
        and qty < balance <= qty * unit_val
    ):
        return qty * Decimal("1.00")

    if existing is not None and existing.principal_amount:
        stored = Decimal(str(existing.principal_amount))
        if old_qty > 0 and qty != old_qty:
            return (stored * qty / old_qty).quantize(Decimal("0.01"))
        return stored

    return balance


def pluggy_item_ids_for_user(db: Session, uid: UUID) -> list[str]:
    """Distinct Pluggy item ids from the user's active linked accounts."""
    linked = (
        db.query(OFLinkedAccount)
        .filter(
            OFLinkedAccount.user_id == uid,
            OFLinkedAccount.provider == "pluggy",
            OFLinkedAccount.is_active.is_(True),
        )
        .all()
    )
    return sorted({a.external_item_id for a in linked if a.external_item_id})


async def sync_pluggy_investments_core(
    db: Session,
    uid: UUID,
    item_ids: list[str],
    fetch: Optional[FetchInvestments] = None,
) -> dict[str, int]:
    """Fetch and upsert Pluggy investment positions for the given items.

    Flushes but never commits — the caller owns the transaction boundary.
    Raises on fetch failure; callers that need isolation (the automatic
    paths) must wrap this in a savepoint, as :func:`auto_sync_investments`
    does.
    """
    ensure_investment_principal_schema()
    fetch_fn = fetch or _default_fetch
    synced = 0
    created = 0
    for item_id in item_ids:
        positions = await fetch_fn(item_id)
        for pos in positions:
            raw_code = pos.get("code") or pos.get("isin") or pos.get("name") or "ATIVO"
            ticker = normalize_ticker(str(raw_code))
            if not ticker:
                continue
            p_type = str(pos.get("type") or "").upper()
            p_sub = str(pos.get("subtype") or "").upper()
            if p_type == "FIXED_INCOME" or p_sub in ("CDB", "LCI", "LCA", "TREASURY"):
                cls = "fixed_income"
            elif "REAL_ESTATE" in p_sub or "FII" in p_sub:
                cls = "fii"
            elif "ETF" in p_sub:
                cls = "etf"
            elif "BDR" in p_sub:
                cls = "bdr"
            else:
                cls = classify_b3_ticker(ticker)

            broker = ((pos.get("institution") or {}).get("name")) or "Pluggy / B3"
            qty = Decimal(str(pos.get("quantity") or 1))
            # Pluggy semantics: `value` is the unit price and `balance` is the
            # position's current total value. Never value a position by unit
            # price alone, and never drop a position that only has a balance.
            unit_val = Decimal(str(pos.get("value") or 0))
            balance = Decimal(str(pos.get("balance") or 0))
            if balance <= 0 and unit_val > 0 and qty > 0:
                balance = unit_val * qty
            if qty <= 0 or balance <= 0:
                continue
            unit_price = unit_val if unit_val > 0 else (balance / qty)

            # Match by the Pluggy position id first: several distinct
            # positions (multiple CDBs, Tesouro titles, funds, or the same
            # ticker at two brokers) share a normalized ticker, and matching
            # by ticker alone made each sync overwrite the previous position.
            ext_id = str(pos.get("id") or "")
            existing = None
            if ext_id:
                existing = (
                    db.query(InvestmentAsset)
                    .filter(
                        InvestmentAsset.user_id == uid,
                        InvestmentAsset.external_id == ext_id,
                        InvestmentAsset.deleted_at.is_(None),
                    )
                    .first()
                )
            if existing is None:
                existing = (
                    db.query(InvestmentAsset)
                    .filter(
                        InvestmentAsset.user_id == uid,
                        InvestmentAsset.ticker == ticker,
                        InvestmentAsset.broker == broker,
                        InvestmentAsset.deleted_at.is_(None),
                    )
                    .first()
                )
                if (
                    existing is not None
                    and ext_id
                    and existing.external_id
                    and existing.external_id != ext_id
                ):
                    # The ticker+broker fallback is only safe for legacy
                    # assets that were never synced (no external_id). Bank
                    # fixed-income positions (e.g. Sofisa CDBs via Open
                    # Finance) all share the same name-derived ticker and
                    # broker, so the fallback hijacked the asset created
                    # for a sibling position and overwrote it — dozens of
                    # positions collapsed into a single stored asset.
                    # (Guard from PR #24, preserved in the shared core.)
                    existing = None
            is_new_asset = existing is None
            if is_new_asset:
                existing = InvestmentAsset(
                    user_id=uid,
                    ticker=ticker,
                    name=str(pos.get("name") or ticker)[:200],
                    asset_class=cls,
                    broker=broker[:100],
                    quantity=Decimal("0"),
                    average_price=Decimal("0"),
                )
                db.add(existing)
                db.flush()
                created += 1

            old_qty = Decimal(str(existing.quantity or 0))
            existing.quantity = qty
            if cls == "fixed_income":
                # The portfolio values fixed income at quantity * average_price
                # (no live quote), so track the current balance per unit or the
                # tab permanently shows the stale application cost.
                existing.average_price = balance / qty
                # Principal is what turns balance into yield: without it the
                # portfolio's cost basis equals the balance and the accrued
                # income ("proventos" of a CDB) computes to zero forever.
                principal = _resolve_principal(
                    pos,
                    existing if not is_new_asset else None,
                    balance=balance,
                    qty=qty,
                    old_qty=old_qty,
                    is_new=is_new_asset,
                )
                if principal is not None:
                    existing.principal_amount = principal
                due = pos.get("dueDate")
                if due and existing.maturity_date is None:
                    try:
                        existing.maturity_date = datetime.fromisoformat(
                            str(due).replace("Z", "+00:00")
                        ).date()
                    except ValueError:
                        pass
            elif float(existing.average_price or 0) == 0:
                existing.average_price = unit_price
            if ext_id:
                existing.external_id = ext_id
            existing.indexer = pos.get("rateType") or existing.indexer
            if pos.get("rate"):
                existing.indexer_rate = Decimal(str(pos["rate"]))
            existing.updated_at = datetime.utcnow()
            synced += 1

    db.flush()
    return {
        "items_synced": len(item_ids),
        "positions_synced": synced,
        "positions_created": created,
    }


def _get_or_create_state(db: Session, uid: UUID) -> InvestmentSyncState:
    state = (
        db.query(InvestmentSyncState)
        .filter(InvestmentSyncState.user_id == uid)
        .first()
    )
    if state is None:
        state = InvestmentSyncState(user_id=uid)
        db.add(state)
        db.flush()
    return state


def record_sync_state(
    db: Session,
    uid: UUID,
    *,
    status: str,
    trigger: str,
    positions_synced: int = 0,
    error: Optional[str] = None,
) -> None:
    """Persist the latest sync outcome for a user (flush only, no commit)."""
    state = _get_or_create_state(db, uid)
    state.last_status = status
    state.last_trigger = trigger
    state.last_error = error[:500] if error else None
    if status == "ok":
        state.last_synced_at = datetime.utcnow()
        state.positions_synced = positions_synced
    state.updated_at = datetime.utcnow()
    db.flush()


async def auto_sync_investments(
    db: Session,
    uid: UUID,
    *,
    trigger: str,
    force: bool = False,
    fetch: Optional[FetchInvestments] = None,
) -> dict[str, Any]:
    """Best-effort automatic investments sync coupled to a transaction sync.

    Never raises and never touches the caller's transaction-sync changes:
    the position upserts run inside a SAVEPOINT, so an investments failure
    rolls back only investment rows. Returns a small report dict with
    ``status`` in {ok, debounced, no_items, error}.
    """
    ensure_investments_sync_schema()
    try:
        # EVERY investments-related statement runs inside this savepoint: on
        # Postgres any failed statement aborts the whole transaction, and
        # only a savepoint rollback restores the caller's transaction sync
        # work untouched.
        with db.begin_nested():
            state = _get_or_create_state(db, uid)
            if (
                not force
                and state.last_synced_at is not None
                and datetime.utcnow() - state.last_synced_at < AUTO_SYNC_MIN_INTERVAL
            ):
                return {"status": "debounced", "positions_synced": 0, "positions_created": 0}

            item_ids = pluggy_item_ids_for_user(db, uid)
            if not item_ids:
                record_sync_state(db, uid, status="no_items", trigger=trigger)
                return {"status": "no_items", "positions_synced": 0, "positions_created": 0}

            result = await sync_pluggy_investments_core(db, uid, item_ids, fetch=fetch)
            record_sync_state(
                db, uid, status="ok", trigger=trigger,
                positions_synced=result["positions_synced"],
            )
            return {"status": "ok", **result}
    except Exception as exc:  # noqa: BLE001 — isolation: never break tx sync
        logger.exception("Auto investments sync failed for user %s (trigger=%s)", uid, trigger)
        try:
            # The savepoint above already rolled back, so the session is
            # usable again; record the failure in a fresh savepoint.
            with db.begin_nested():
                record_sync_state(
                    db, uid, status="error", trigger=trigger,
                    error=f"{type(exc).__name__}: {exc}",
                )
        except Exception:  # noqa: BLE001 — state bookkeeping must not raise either
            logger.exception("Failed to record investments sync error state for user %s", uid)
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}",
                "positions_synced": 0, "positions_created": 0}
