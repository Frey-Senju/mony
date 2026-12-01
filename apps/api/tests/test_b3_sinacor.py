"""Tests for EPIC-017: SINACOR B3 Brokerage Note Parser, Fee Proration, Dedup & IRPF/DARF Integration."""

from fastapi.testclient import TestClient


SAMPLE_SINACOR_NOTE = """
NOTA DE CORRETAGEM
XP INVESTIMENTOS CCTVM S/A
Nr. nota: 984512   Data pregão: 15/05/2026

Negócios realizados
Q Negociação C/V Tipo mercado Especificação do título Qtde Preço / Ajuste Valor Operação / Ajuste D/C
1-BOVESPA C VISTA BBAS3 ON NM 100 27,00 2.700,00 D
1-BOVESPA C FRACIONARIO PETR4F PN N2 50 36,00 1.800,00 D
1-BOVESPA V VISTA BBAS3 ON NM 20 30,00 600,00 C

Resumo Financeiro
Taxa de liquidação 1,28
Emolumentos 0,25
Corretagem 4,90
I.R.R.F. s/ operações, base R$ 600,00 0,03
"""


def _auth(client: TestClient, email: str = "sinacor_test@example.com") -> dict[str, str]:
    r = client.post(
        "/auth/register",
        json={"email": email, "password": "Sinacor123!", "full_name": "Investidor SINACOR"},
    )
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_sinacor_parse_fee_proration_commit_and_irpf_sync(client: TestClient):
    headers = _auth(client)

    # 1. Parse SINACOR brokerage note
    parse_res = client.post(
        "/investments/sinacor/parse",
        headers=headers,
        data={"raw_text": SAMPLE_SINACOR_NOTE},
    )
    assert parse_res.status_code == 200
    parsed = parse_res.json()
    assert parsed["broker"] == "XP Investimentos"
    assert parsed["note_number"] == "984512"
    assert parsed["trade_date"] == "2026-05-15"
    assert parsed["fees_breakdown"]["total_fees"] == 6.43
    assert parsed["fees_breakdown"]["irrf_dedo_duro"] == 0.03
    assert len(parsed["trades"]) == 3
    # Fractional suffix stripped: PETR4F -> PETR4
    assert parsed["trades"][1]["ticker"] == "PETR4"
    # Total prorated fees equal exact note fees (6.43)
    assert round(sum(t["fees"] for t in parsed["trades"]), 2) == 6.43

    # 2. Commit SINACOR trades -> updates portfolio & average price
    commit_res = client.post(
        "/investments/sinacor/commit",
        headers=headers,
        json={
            "broker": parsed["broker"],
            "note_number": parsed["note_number"],
            "trade_date": parsed["trade_date"],
            "irrf_dedo_duro": parsed["fees_breakdown"]["irrf_dedo_duro"],
            "trades": parsed["trades"],
        },
    )
    assert commit_res.status_code == 201
    cdata = commit_res.json()
    assert cdata["trades_imported"] == 3
    assert cdata["assets_updated"] == 2

    # 3. Re-committing same note skips all 3 via SHA-256 dedup
    dup_res = client.post(
        "/investments/sinacor/commit",
        headers=headers,
        json={
            "broker": parsed["broker"],
            "note_number": parsed["note_number"],
            "trade_date": parsed["trade_date"],
            "trades": parsed["trades"],
        },
    )
    assert dup_res.status_code == 201
    assert dup_res.json()["duplicates_skipped"] == 3
    assert dup_res.json()["trades_imported"] == 0

    # 4. Verify IRPF Bens e Direitos & Monthly DARF automatically reflect the SINACOR note!
    irpf = client.get("/tax/irpf-summary?year=2026", headers=headers)
    assert irpf.status_code == 200
    idata = irpf.json()
    tickers_in_bens = {b["ticker"] for b in idata["bens_e_direitos"]}
    assert "BBAS3" in tickers_in_bens
    assert "PETR4" in tickers_in_bens
    # Monthly DARF recorded the May BBAS3 sale (600 <= 20k -> exempt!)
    assert len(idata["monthly_darf"]) == 1
    assert idata["monthly_darf"][0]["is_exempt"] is True
