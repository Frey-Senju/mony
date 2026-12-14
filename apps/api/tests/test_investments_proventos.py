"""
Proventos / rendimento de renda fixa na aba de investimentos.

Regression for the Sofisa case reported by the user: the tab showed zero
proventos and zero rentabilidade for a portfolio of bank CDBs, because

1. "Proventos" (dividends_12m, monthly chart, dividends tab) only counts
   InvestmentDividend records — which the Pluggy sync never creates; and
2. the fixed-income yield was mathematically invisible: the sync stores
   average_price = balance / quantity (PR #21, so the position is valued
   at its current balance), which made the portfolio's cost basis equal
   the current value and the gain exactly zero.

The fix stores the principal (Pluggy `amountOriginal`) per position and
values fixed-income cost at the principal, so the accrued income is
balance - principal, per asset and in the summary
(`fixed_income_accrued_income`). Cash dividends (dividendos/JCP/FII) stay
in InvestmentDividend — a CDB's accrued yield is not a cash provento and
must not be fabricated into dividend records.
"""

import routes.investments as inv_routes


def _register_headers(client, email: str):
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "SecurePassword123!", "full_name": "Proventos User"},
    )
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _sofisa_positions():
    """Real-shaped Sofisa payload (2026-12-14 production diagnostic):
    code/institution null, quantity in R$1 quotas, amountOriginal = the
    amount originally invested, balance = current net balance."""
    return [
        {
            "id": "pos-sofisa-big",
            "code": None,
            "name": "CDB - BANCO SOFISA S.A.",
            "type": "FIXED_INCOME",
            "subtype": "CDB",
            "quantity": 3062,
            "value": 1.36474544,
            "balance": 4011.36,
            "amountOriginal": 3062.00,
            "amountProfit": None,  # never shared through Open Finance
            "rate": 110,
            "rateType": "CDI",
            "institution": None,
        },
        {
            "id": "pos-sofisa-mid",
            "code": None,
            "name": "CDB - BANCO SOFISA S.A.",
            "type": "FIXED_INCOME",
            "subtype": "CDB",
            "quantity": 1200,
            "value": 1.34273397,
            "balance": 1549.59,
            "amountOriginal": 1200.00,
            "amountProfit": None,
            "rate": 110,
            "rateType": "CDI",
            "institution": None,
        },
        {
            "id": "pos-sofisa-new",
            "code": None,
            "name": "CDB - BANCO SOFISA S.A.",
            "type": "FIXED_INCOME",
            "subtype": "CDB",
            "quantity": 400,
            "value": 1.0,
            "balance": 400.00,
            "amountOriginal": 400.00,
            "amountProfit": None,
            "rate": 105,
            "rateType": "CDI",
            "institution": None,
        },
        {
            # Fully redeemed position: Pluggy still lists it at zero.
            "id": "pos-sofisa-redeemed",
            "code": None,
            "name": "CDB - BANCO SOFISA S.A.",
            "type": "FIXED_INCOME",
            "subtype": "CDB",
            "quantity": 1,
            "value": 0.0,
            "balance": 0.0,
            "amountOriginal": 500.00,
            "amountProfit": None,
            "rate": 105,
            "rateType": "CDI",
            "institution": None,
        },
    ]


def _sync(client, headers, monkeypatch, positions):
    async def fake_fetch(item_id):
        return positions

    monkeypatch.setattr(inv_routes, "fetch_pluggy_investments", fake_fetch)
    sp = client.post("/investments/sync-pluggy", headers=headers, json={"item_id": "item-sofisa"})
    assert sp.status_code == 200, sp.text
    return sp.json()


def test_sofisa_cdb_accrued_income_is_calculated(client, monkeypatch):
    headers = _register_headers(client, "proventos_sofisa@example.com")
    result = _sync(client, headers, monkeypatch, _sofisa_positions())
    # The zeroed/redeemed position is skipped, the other three are stored.
    assert result["positions_synced"] == 3
    assert result["positions_created"] == 3

    port = client.get("/investments/portfolio", headers=headers).json()
    summary = port["summary"]
    assert summary["assets_count"] == 3
    # Value at current net balance; cost at principal originally invested.
    assert abs(summary["total_value"] - (4011.36 + 1549.59 + 400.00)) < 0.50
    assert abs(summary["total_cost"] - (3062.00 + 1200.00 + 400.00)) < 0.01
    # The provento that was invisible before: balance - principal.
    expected_income = (4011.36 - 3062.00) + (1549.59 - 1200.00) + 0.00
    assert abs(summary["fixed_income_accrued_income"] - expected_income) < 0.50
    assert abs(summary["total_gain"] - expected_income) < 0.50
    assert summary["total_gain_pct"] > 20.0
    # Cash dividends remain a separate thing: no fabricated records.
    assert summary["dividends_total"] == 0.0
    divs = client.get("/investments/dividends", headers=headers)
    assert divs.status_code == 200
    assert divs.json() == []

    by_id = {a["id"]: a for a in port["assets"]}
    assert len(by_id) == 3
    incomes = sorted(round(a["accrued_income"], 2) for a in port["assets"])
    assert incomes[0] == 0.0  # brand-new position, no yield yet
    assert abs(incomes[1] - (1549.59 - 1200.00)) < 0.50
    assert abs(incomes[2] - (4011.36 - 3062.00)) < 0.50
    principals = sorted(a["principal_amount"] for a in port["assets"])
    assert principals == [400.00, 1200.00, 3062.00]


def test_sofisa_resync_keeps_principal_and_income_stable(client, monkeypatch):
    headers = _register_headers(client, "proventos_resync@example.com")
    _sync(client, headers, monkeypatch, _sofisa_positions())
    first = client.get("/investments/portfolio", headers=headers).json()

    # Second sync: same positions, balance of the big CDB grew a little.
    positions = _sofisa_positions()
    positions[0] = {**positions[0], "balance": 4020.00, "value": 1.3676}
    result = _sync(client, headers, monkeypatch, positions)
    assert result["positions_created"] == 0

    second = client.get("/investments/portfolio", headers=headers).json()
    assert second["summary"]["assets_count"] == 3
    # Principal does not drift with the balance; income grows by the delta.
    assert abs(second["summary"]["total_cost"] - first["summary"]["total_cost"]) < 0.01
    delta = second["summary"]["fixed_income_accrued_income"] - first["summary"]["fixed_income_accrued_income"]
    assert abs(delta - (4020.00 - 4011.36)) < 0.50


def test_sofisa_quota_derivation_without_amount_fields(client, monkeypatch):
    """Production reality (2026-12-14 diagnostic): via Open Finance the
    Sofisa CDBs return amountOriginal/amount/amountProfit ALL null. The
    positions are R$1 quotas: quantity is the invested amount, `value`
    the gross quota price, `balance` the net balance. Principal must be
    derived as quantity x R$ 1.00 so the accrued income appears."""
    headers = _register_headers(client, "proventos_quota@example.com")
    positions = _sofisa_positions()
    for p in positions:
        p.pop("amountOriginal", None)  # exactly what production returns
    result = _sync(client, headers, monkeypatch, positions)
    assert result["positions_synced"] == 3

    port = client.get("/investments/portfolio", headers=headers).json()
    summary = port["summary"]
    assert abs(summary["total_cost"] - (3062.00 + 1200.00 + 400.00)) < 0.01
    expected_income = (4011.36 - 3062.00) + (1549.59 - 1200.00)
    assert abs(summary["fixed_income_accrued_income"] - expected_income) < 0.50
    principals = sorted(a["principal_amount"] for a in port["assets"])
    assert principals == [400.00, 1200.00, 3062.00]


def test_legacy_position_without_principal_gets_baseline_then_accrues(client, monkeypatch):
    """A position stored before principal tracking (or whose provider
    sends no principal data in any form) must baseline at the current
    balance on the next sync — never stay principal-less forever — and
    accrue yield from then on."""
    headers = _register_headers(client, "proventos_legacy@example.com")
    base = {
        "id": "pos-legacy",
        "code": "CDB-Z",
        "name": "CDB Banco Z 100% CDI",
        "type": "FIXED_INCOME",
        "subtype": "CDB",
        "quantity": 1,
        "value": 8000.00,
        "balance": 8300.00,
        "institution": {"name": "Banco Z"},
    }
    _sync(client, headers, monkeypatch, [base])
    port = client.get("/investments/portfolio", headers=headers).json()
    asset = port["assets"][0]
    assert asset["principal_amount"] == 8300.00  # baseline, no retroactive yield
    assert asset["accrued_income"] == 0.0

    grown = {**base, "balance": 8450.00, "value": 8150.00}
    _sync(client, headers, monkeypatch, [grown])
    port2 = client.get("/investments/portfolio", headers=headers).json()
    asset2 = port2["assets"][0]
    assert asset2["principal_amount"] == 8300.00  # principal does not drift
    assert abs(asset2["accrued_income"] - 150.00) < 0.01


def test_principal_falls_back_to_amount_profit_and_first_sight_baseline(client, monkeypatch):
    """Direct connectors may omit amountOriginal: amountProfit derives the
    principal; with neither field, the first-sight balance is the baseline
    (yield counts from then on, never fabricated retroactively)."""
    headers = _register_headers(client, "proventos_fallback@example.com")
    positions = [
        {
            "id": "pos-profit",
            "code": "CDB-X",
            "name": "CDB Banco X 110% CDI",
            "type": "FIXED_INCOME",
            "subtype": "CDB",
            "quantity": 1,
            "value": 10000.00,
            "balance": 10450.00,
            "amountProfit": 450.00,
            "institution": {"name": "Banco X"},
        },
        {
            "id": "pos-baseline",
            "code": "CDB-Y",
            "name": "CDB Banco Y 100% CDI",
            "type": "FIXED_INCOME",
            "subtype": "CDB",
            "quantity": 1,
            "value": 5000.00,
            "balance": 5300.00,
            "institution": {"name": "Banco Y"},
        },
    ]
    _sync(client, headers, monkeypatch, positions)
    port = client.get("/investments/portfolio", headers=headers).json()
    by_ticker = {a["ticker"]: a for a in port["assets"]}
    assert by_ticker["CDB-X"]["principal_amount"] == 10000.00
    assert abs(by_ticker["CDB-X"]["accrued_income"] - 450.00) < 0.01
    # No provider principal data: baseline at first sight, zero yield.
    assert by_ticker["CDB-Y"]["principal_amount"] == 5300.00
    assert by_ticker["CDB-Y"]["accrued_income"] == 0.0
