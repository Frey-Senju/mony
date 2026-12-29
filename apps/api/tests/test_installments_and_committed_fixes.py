"""
Regression tests for the Dec/2026 dashboard diagnosis fixes:

1. Installments projection: chains must be stitched by installment sequence
   per purchase (label + installment total), NOT keyed by amount. A plan
   whose installment value changes over time (consórcio readjustment) is
   ONE chain; keying by amount split it into 11 chains and projected ~11x.

2. Recurring rules: ``generated_this_month`` must also be true when the
   obligation already materialized as a real boleto launch in the month
   (Open Finance / sheet mirror), otherwise the home "Comprometido" card
   sums the real boleto + the rule projection and counts it twice.
"""

from datetime import date


def _register_and_headers(client, email):
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "SecurePassword123!", "full_name": "Teste Fix"},
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _account(client, headers):
    return client.get("/accounts", headers=headers).json()[0]


def _add_installment(client, headers, account_id, *, description, merchant, amount,
                     statement_month, number, total, tx_date):
    r = client.post(
        "/transactions",
        headers=headers,
        json={
            "account_id": account_id,
            "type": "expense",
            "amount": amount,
            "description": description,
            "merchant_name": merchant,
            "category_name": "Outros",
            "payment_method": "credit_card",
            "transaction_date": tx_date,
            "statement_month": statement_month,
            "installment_number": number,
            "installment_total": total,
            "original_purchase_date": "2026-01-15",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _add_tx(client, headers, account_id, *, description, amount, payment_method, tx_date, statement_month=None):
    body = {
        "account_id": account_id,
        "type": "expense",
        "amount": amount,
        "description": description,
        "category_name": "Outros",
        "payment_method": payment_method,
        "transaction_date": tx_date,
    }
    if statement_month:
        body["statement_month"] = statement_month
    r = client.post("/transactions", headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _add_rule(client, headers, account_id, *, description, amount, payment_method, day=10):
    r = client.post(
        "/recurring",
        headers=headers,
        json={
            "account_id": account_id,
            "type": "expense",
            "amount": amount,
            "description": description,
            "category_name": "Outros",
            "payment_method": payment_method,
            "frequency": "monthly",
            "day_of_month": day,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


# ---------------- Fix 1: installment chains ----------------


def test_projection_single_chain_when_installment_amount_varies(client):
    """Consórcio-style: same purchase, amount readjusted monthly -> ONE chain."""
    headers = _register_and_headers(client, "fix_consorcio@example.com")
    account = _account(client, headers)

    # Installments 24/77, 25/77, 26/77 with a different amount each month.
    _add_installment(client, headers, account["id"], description="CONSÓRCIO CNP (24/77)",
                     merchant="CONSÓRCIO CNP", amount=1048.76, statement_month="2026-09",
                     number=24, total=77, tx_date="2026-09-10")
    _add_installment(client, headers, account["id"], description="CONSÓRCIO CNP (25/77)",
                     merchant="CONSÓRCIO CNP", amount=1048.14, statement_month="2026-10",
                     number=25, total=77, tx_date="2026-10-10")
    _add_installment(client, headers, account["id"], description="CONSÓRCIO CNP (26/77)",
                     merchant="CONSÓRCIO CNP", amount=1047.42, statement_month="2026-11",
                     number=26, total=77, tx_date="2026-11-10")

    proj = client.get(
        "/transactions/installments/projection?start_month=2026-12&months=5",
        headers=headers,
    ).json()

    # One chain only (the amount-keyed grouping produced three).
    assert proj["active_chains_count"] == 1
    # 27/77..31/77 projected at the latest installment value (1047.42).
    assert proj["total_future_committed"] == round(5 * 1047.42, 2)
    assert proj["months"][0]["month"] == "2026-12"
    assert proj["months"][0]["projected_total"] == 1047.42
    assert proj["months"][0]["items"][0]["installment_number"] == 27


def test_projection_parallel_purchases_same_label_stay_separate(client):
    """HBL-style: two parallel purchases, same label/total, different values."""
    headers = _register_and_headers(client, "fix_hbl@example.com")
    account = _account(client, headers)

    for amount in (30.38, 60.66):
        _add_installment(client, headers, account["id"], description="HBL (1/12)",
                         merchant="HBL", amount=amount, statement_month="2026-11",
                         number=1, total=12, tx_date="2026-11-19")

    proj = client.get(
        "/transactions/installments/projection?start_month=2026-12&months=3",
        headers=headers,
    ).json()

    assert proj["active_chains_count"] == 2
    # Each month ahead carries both plans: 30.38 + 60.66 = 91.04.
    assert proj["total_future_committed"] == round(3 * 91.04, 2)
    for month in proj["months"]:
        assert month["projected_total"] == 91.04
        assert month["installments_count"] == 2


def test_projection_recorded_items_use_their_own_amounts(client):
    """Recorded installments keep their real (varying) amounts in the window."""
    headers = _register_and_headers(client, "fix_havan@example.com")
    account = _account(client, headers)

    _add_installment(client, headers, account["id"], description="HAVAN (1/5)",
                     merchant="HAVAN", amount=80.03, statement_month="2026-11",
                     number=1, total=5, tx_date="2026-11-12")
    _add_installment(client, headers, account["id"], description="HAVAN (2/5)",
                     merchant="HAVAN", amount=79.98, statement_month="2026-12",
                     number=2, total=5, tx_date="2026-12-12")

    proj = client.get(
        "/transactions/installments/projection?start_month=2026-11&months=5",
        headers=headers,
    ).json()

    assert proj["active_chains_count"] == 1
    assert proj["months"][0]["recorded_total"] == 80.03
    assert proj["months"][1]["recorded_total"] == 79.98
    # 3/5..5/5 projected at the latest value (79.98): Jan, Feb, Mar 2027.
    assert proj["months"][2]["projected_total"] == 79.98
    assert proj["total_future_committed"] == round(80.03 + 79.98 + 3 * 79.98, 2)


# ---------------- Fix 2: recurring coverage by real boleto ----------------


def test_rule_covered_when_real_boleto_exists_in_month(client):
    headers = _register_and_headers(client, "fix_boleto@example.com")
    account = _account(client, headers)

    rule = _add_rule(client, headers, account["id"],
                     description="Imobiliária Santo Antônio (aluguel)",
                     amount=2724.91, payment_method="boleto", day=7)
    # Real launch arrived via Open Finance/mirror, not via the generator.
    _add_tx(client, headers, account["id"], description="IMOBILIÁRIA SANTO ANTÔNIO",
            amount=2724.91, payment_method="boleto", tx_date="2026-12-07",
            statement_month="2026-12")

    listing = client.get("/recurring?month=2026-12", headers=headers).json()
    item = next(i for i in listing["items"] if i["id"] == rule["id"])
    assert item["generated_this_month"] is True
    assert item["last_generated_month"] is None  # generator itself never ran


def test_rule_not_covered_without_real_boleto(client):
    headers = _register_and_headers(client, "fix_boleto_none@example.com")
    account = _account(client, headers)

    rule = _add_rule(client, headers, account["id"],
                     description="Condomínio Edifício Central",
                     amount=890.00, payment_method="boleto", day=15)

    listing = client.get("/recurring?month=2026-12", headers=headers).json()
    item = next(i for i in listing["items"] if i["id"] == rule["id"])
    assert item["generated_this_month"] is False


def test_rule_not_covered_by_pix_charge(client):
    """Claro case: the real charge materialized via Pix, not boleto -> the
    rule projection remains the bucket's representation of the obligation."""
    headers = _register_and_headers(client, "fix_boleto_pix@example.com")
    account = _account(client, headers)

    rule = _add_rule(client, headers, account["id"], description="Claro",
                     amount=45.89, payment_method="pix", day=14)
    _add_tx(client, headers, account["id"], description="CLARO",
            amount=45.89, payment_method="pix", tx_date="2026-12-14")

    listing = client.get("/recurring?month=2026-12", headers=headers).json()
    item = next(i for i in listing["items"] if i["id"] == rule["id"])
    assert item["generated_this_month"] is False


def test_rule_not_covered_by_unrelated_boleto(client):
    headers = _register_and_headers(client, "fix_boleto_other@example.com")
    account = _account(client, headers)

    rule = _add_rule(client, headers, account["id"], description="Celesc (energia)",
                     amount=281.76, payment_method="boleto", day=7)
    # A boleto of a similar size but a different obligation must not cover it.
    _add_tx(client, headers, account["id"], description="STUDIO Z (CALCARD)",
            amount=292.97, payment_method="boleto", tx_date="2026-12-08",
            statement_month="2026-12")

    listing = client.get("/recurring?month=2026-12", headers=headers).json()
    item = next(i for i in listing["items"] if i["id"] == rule["id"])
    assert item["generated_this_month"] is False
