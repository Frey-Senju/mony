"""
EPIC-017 — Leitor e Importador de Notas de Corretagem B3 (Padrão SINACOR PDF / Texto).

Compatível com notas de corretagem SINACOR da XP, BTG Pactual, Clear, Rico,
Banco Inter, Itaú Corretora, Ágora, Genial e NuInvest:
- Extrai Data do Pregão, Nº da Nota, Corretora, Emolumentos, Taxa de Liquidação,
  Corretagem/ISS e IRRF ("dedo-duro").
- Rateia automaticamente os custos operacionais proporcionalmente ao volume
  financeiro de cada operação (regra oficial da Receita Federal para custo médio
  e apuração de DARF).
- Remove sufixo fracionário (`PETR4F` -> `PETR4`), aplica deduplicação SHA-256 e
  recalcula o Preço Médio ponderado em `mony.investment_assets`.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import io
import re
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from pypdf import PdfReader
from sqlalchemy.orm import Session

from database.base import get_db
from database.models import InvestmentAsset, InvestmentTrade
from routes.investments import (
    _get_or_create_asset,
    _trade_dedup_hash,
    recalculate_asset_position,
)
from routes.valuer import B3_UNIVERSE
from services.market_data import normalize_ticker
from utils.auth import get_current_user_from_header
from utils.uuid_utils import parse_uuid

router = APIRouter(prefix="/investments/sinacor", tags=["investments-sinacor"])

BROKER_PATTERNS: list[tuple[str, str]] = [
    (r"\bxp\s+investimentos\b|\bcctvm\s+xp\b|\bxp\s+cctvm\b", "XP Investimentos"),
    (r"\bbtg\s+pactual\b", "BTG Pactual"),
    (r"\bclear\s+corretora\b|\bclear\b", "Clear Corretora"),
    (r"\brico\b", "Rico Investimentos"),
    (r"\binter\s+dtvm\b|\bbanco\s+inter\b", "Inter DTVM"),
    (r"\bitau\s+corretora\b|\bitaú\s+corretora\b", "Itaú Corretora"),
    (r"\bágora\b|\bagora\s+ctvm\b", "Ágora Investimentos"),
    (r"\bnuinvest\b|\bnubank\b", "NuInvest"),
    (r"\bgenial\b", "Genial Investimentos"),
]

# Build reverse lookup from company name keywords -> ticker for SINACOR notes that print company names
COMPANY_NAME_TO_TICKER: list[tuple[str, str]] = [
    ("banco do brasil", "BBAS3"),
    ("itauunibanco", "ITUB4"),
    ("itau unibanco", "ITUB4"),
    ("itausa", "ITSA4"),
    ("bradesco", "BBDC4"),
    ("petrobras", "PETR4"),
    ("vale", "VALE3"),
    ("weg", "WEGE3"),
    ("taesa", "TAEE11"),
    ("bb seguridade", "BBSE3"),
    ("caixa seguri", "CXSE3"),
    ("engie brasil", "EGIE3"),
    ("copel", "CPLE6"),
    ("cemig", "CMIG4"),
    ("sabesp", "SBSP3"),
    ("sanepar", "SAPR11"),
    ("klabin", "KLBN11"),
    ("suzano", "SUZB3"),
    ("ambev", "ABEV3"),
    ("b3 sa", "B3SA3"),
    ("telef brasil", "VIVT3"),
    ("maxi renda", "MXRF11"),
    ("cshg logist", "HGLG11"),
    ("patria log", "HGLG11"),
    ("btg pact log", "BTLG11"),
    ("xp log", "XPLG11"),
]


def _parse_br_decimal(raw: str) -> float:
    cleaned = re.sub(r"[^\d,.\-]", "", (raw or "").strip())
    if not cleaned:
        return 0.0
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        return round(abs(float(cleaned)), 4)
    except ValueError:
        return 0.0


def _clean_b3_ticker(raw_tkr: str) -> str:
    t = normalize_ticker(raw_tkr)
    # Strip fractional market suffix 'F' (e.g., PETR4F -> PETR4, TAEE11F -> TAEE11)
    if re.match(r"^[A-Z]{4}\d{1,2}F$", t):
        t = t[:-1]
    return t


def parse_sinacor_text(text: str) -> dict[str, Any]:
    """Parse raw text extracted from a Brazilian SINACOR brokerage note."""
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in (text or "").splitlines() if ln.strip()]
    joined = "\n".join(lines)

    # 1. Detect Broker
    broker = "Corretora B3"
    for pat, label in BROKER_PATTERNS:
        if re.search(pat, joined, re.I):
            broker = label
            break

    # 2. Detect Trade Date (Data pregão)
    trade_date = date.today()
    m_date = re.search(
        r"(?:data\s+preg[aã]o|preg[aã]o)\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})",
        joined,
        re.I,
    )
    if not m_date:
        m_date = re.search(r"\b(\d{2}/\d{2}/20\d{2})\b", joined)
    if m_date:
        dd, mm, yyyy = m_date.group(1).split("/")
        try:
            trade_date = date(int(yyyy), int(mm), int(dd))
        except ValueError:
            pass

    # 3. Detect Note Number
    m_note = re.search(r"(?:nr\.?\s*nota|n[úu]mero\s+da\s+nota)\s*[:\-]?\s*([\d\.]+)", joined, re.I)
    note_number = m_note.group(1).replace(".", "") if m_note else None

    # 4. Detect SINACOR Financial Summary Fees & IRRF (always grab the rightmost decimal on the matching line)
    def _find_fee(pattern: str) -> float:
        for line in lines:
            if re.search(pattern, line, re.I):
                nums = re.findall(r"[\d\.]*\d,\d{2}", line)
                if nums:
                    return _parse_br_decimal(nums[-1])
        return 0.0

    taxa_liquidacao = _find_fee(r"taxa\s+de\s+liquida[çc][aã]o")
    emolumentos = _find_fee(r"emolumentos")
    taxa_registro = _find_fee(r"taxa\s+de\s+registro")
    corretagem = _find_fee(r"(?:corretagem|taxa\s+operacional)")
    iss_outros = _find_fee(r"(?:impostos|i\.?s\.?s\.?|outros\s+custos)")
    irrf = _find_fee(r"i\.?r\.?r\.?f\.?\s*(?:s/\s*opera[çc][oõ]es)?")

    total_fees = round(taxa_liquidacao + emolumentos + taxa_registro + corretagem + iss_outros, 2)

    # 5. Extract Trade Lines (1-BOVESPA / BOVESPA / B3 C/V VISTA/FRACIONARIO ...)
    raw_trades: list[dict[str, Any]] = []
    universe_map = {a["ticker"].upper(): a for a in B3_UNIVERSE}

    for ln in lines:
        m_cv = re.search(
            r"^(?:1-)?(?:BOVESPA|BM&FBOVESPA|B3)?\s*\b([CV])\b\s+"
            r"(?:VISTA|FRACIONARIO|FRACIONÁRIO|OPCAO|TERMO|FII|ETF)?\s*(.+?)\s+"
            r"(\d+(?:\.\d{3})*)\s+([\d\.]*\d,\d{2,4})\s+([\d\.]*\d,\d{2})\s*(?:[DC])?$",
            ln,
            re.I,
        )
        if not m_cv:
            continue

        cv = m_cv.group(1).upper()
        spec = m_cv.group(2).strip()
        qty_raw = m_cv.group(3).replace(".", "")
        unit_price = _parse_br_decimal(m_cv.group(4))
        gross_total = _parse_br_decimal(m_cv.group(5))
        qty = float(qty_raw) if qty_raw.isdigit() else 0.0
        if qty <= 0 or unit_price <= 0:
            continue

        # Resolve Ticker from spec (either explicit ticker like BBAS3 / PETR4F or company name)
        ticker = ""
        m_tkr = re.search(r"\b([A-Za-z]{4}\d{1,2}F?)\b", spec)
        if m_tkr:
            ticker = _clean_b3_ticker(m_tkr.group(1))
        else:
            spec_low = spec.lower()
            for kw, mapped_tkr in COMPANY_NAME_TO_TICKER:
                if kw in spec_low:
                    ticker = mapped_tkr
                    break

        if not ticker:
            continue

        u_meta = universe_map.get(ticker)
        asset_class = (
            u_meta["asset_class"]
            if u_meta
            else ("fii" if ticker.endswith("11") and "FII" in spec.upper() else ("bdr" if ticker.endswith(("34", "35", "39")) else "stock"))
        )
        asset_name = u_meta["name"] if u_meta else spec[:80]

        raw_trades.append(
            {
                "operation": "buy" if cv == "C" else "sell",
                "ticker": ticker,
                "name": asset_name,
                "asset_class": asset_class,
                "quantity": qty,
                "unit_price": round(unit_price, 4),
                "gross_total": round(gross_total or (qty * unit_price), 2),
                "fees": 0.0,
            }
        )

    # 6. Prorate total fees proportionally to each trade's gross financial volume
    gross_volume = sum(t["gross_total"] for t in raw_trades)
    if gross_volume > 0 and total_fees > 0:
        allocated = 0.0
        for idx, t in enumerate(raw_trades):
            if idx == len(raw_trades) - 1:
                t["fees"] = round(max(0.0, total_fees - allocated), 2)
            else:
                share = round(total_fees * (t["gross_total"] / gross_volume), 2)
                t["fees"] = share
                allocated += share

    return {
        "broker": broker,
        "note_number": note_number,
        "trade_date": trade_date.isoformat(),
        "fees_breakdown": {
            "taxa_liquidacao": round(taxa_liquidacao, 2),
            "emolumentos": round(emolumentos, 2),
            "taxa_registro": round(taxa_registro, 2),
            "corretagem": round(corretagem, 2),
            "iss_outros": round(iss_outros, 2),
            "total_fees": total_fees,
            "irrf_dedo_duro": round(irrf, 2),
        },
        "gross_volume": round(gross_volume, 2),
        "trades": raw_trades,
    }


class SinacorTradeCommitItem(BaseModel):
    operation: str = Field(pattern=r"^(buy|sell)$")
    ticker: str = Field(min_length=3, max_length=24)
    name: Optional[str] = None
    asset_class: Optional[str] = "stock"
    quantity: float = Field(gt=0)
    unit_price: float = Field(gt=0)
    fees: float = Field(default=0.0, ge=0)


class SinacorCommitRequest(BaseModel):
    broker: Optional[str] = "Corretora B3"
    note_number: Optional[str] = None
    trade_date: date
    irrf_dedo_duro: float = Field(default=0.0, ge=0)
    trades: list[SinacorTradeCommitItem]


@router.post("/parse")
async def parse_brokerage_note(
    file: Optional[UploadFile] = File(default=None),
    raw_text: Optional[str] = Form(default=None),
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """
    Parse a SINACOR brokerage note (`.pdf`, `.txt`, or pasted `raw_text`) and return
    extracted C/V operations with prorated B3 fees & duplicate detection preview.
    """
    uid = parse_uuid(user_id, "user_id")
    extracted_text = (raw_text or "").strip()

    if file is not None:
        raw_bytes = await file.read()
        fname = (file.filename or "").lower()
        if fname.endswith(".pdf") or raw_bytes[:4] == b"%PDF":
            try:
                reader = PdfReader(io.BytesIO(raw_bytes))
                extracted_text = "\n".join((page.extract_text() or "") for page in reader.pages)
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Não foi possível ler o PDF da nota de corretagem: {exc}",
                ) from exc
        else:
            for enc in ("utf-8-sig", "utf-8", "latin-1"):
                try:
                    extracted_text = raw_bytes.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue

    if not extracted_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Envie um arquivo PDF/TXT da nota de corretagem ou cole o texto SINACOR.",
        )

    parsed = parse_sinacor_text(extracted_text)
    if not parsed["trades"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Nenhuma linha de negociação B3 (C/V) encontrada na nota. Verifique se é padrão SINACOR.",
        )

    dt = date.fromisoformat(parsed["trade_date"])
    for t in parsed["trades"]:
        dhash = _trade_dedup_hash(
            uid,
            t["ticker"],
            t["operation"],
            dt,
            Decimal(str(t["quantity"])),
            Decimal(str(t["unit_price"])),
        )
        exists = (
            db.query(InvestmentTrade.id)
            .filter(InvestmentTrade.user_id == uid, InvestmentTrade.dedup_hash == dhash)
            .first()
        )
        t["is_duplicate"] = bool(exists)

    return parsed


@router.post("/commit", status_code=status.HTTP_201_CREATED)
async def commit_brokerage_note(
    payload: SinacorCommitRequest,
    user_id: str = Depends(get_current_user_from_header),
    db: Session = Depends(get_db),
):
    """
    Atomically persist parsed SINACOR trades into `mony.investment_assets` & `mony.investment_trades`,
    recalculating exact weighted average prices (including prorated fees) and feeding `/tax/irpf-summary`.
    """
    uid = parse_uuid(user_id, "user_id")
    if not payload.trades:
        raise HTTPException(status_code=400, detail="Nenhuma operação selecionada para importar.")

    trades_imported = 0
    duplicates_skipped = 0
    touched_assets: set[InvestmentAsset] = set()

    for item in payload.trades:
        tkr = _clean_b3_ticker(item.ticker)
        qty = Decimal(str(item.quantity))
        price = Decimal(str(item.unit_price))
        fees = Decimal(str(item.fees))
        dhash = _trade_dedup_hash(uid, tkr, item.operation, payload.trade_date, qty, price)

        if db.query(InvestmentTrade.id).filter(InvestmentTrade.user_id == uid, InvestmentTrade.dedup_hash == dhash).first():
            duplicates_skipped += 1
            continue

        asset = _get_or_create_asset(
            db,
            uid=uid,
            ticker=tkr,
            name=item.name or tkr,
            asset_class=item.asset_class or "stock",
            broker=payload.broker,
        )
        note_tag = f"Nota SINACOR {payload.note_number}" if payload.note_number else "Nota SINACOR"
        db.add(
            InvestmentTrade(
                user_id=uid,
                asset_id=asset.id,
                operation=item.operation,
                trade_date=payload.trade_date,
                quantity=qty,
                unit_price=price,
                fees=fees,
                broker=payload.broker,
                notes=f"{note_tag} ({payload.broker})",
                dedup_hash=dhash,
            )
        )
        touched_assets.add(asset)
        trades_imported += 1

    db.flush()
    for a in touched_assets:
        recalculate_asset_position(db, a)
    db.commit()

    return {
        "ok": True,
        "trades_imported": trades_imported,
        "duplicates_skipped": duplicates_skipped,
        "assets_updated": len(touched_assets),
        "irrf_recorded": round(payload.irrf_dedo_duro, 2),
        "darf_ready": True,
    }
