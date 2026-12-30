'use client'

import React, { useRef, useState } from 'react'
import { FileText, Upload, CheckCircle2, X, Sparkles, AlertTriangle } from 'lucide-react'
import { dispatchToast } from '@/components/ui/ToastProvider'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

const SAMPLE_SINACOR = `NOTA DE CORRETAGEM
XP INVESTIMENTOS CCTVM S/A
Nr. nota: 984512   Data pregão: 15/05/2026

Negócios realizados
1-BOVESPA C VISTA BBAS3 ON NM 100 27,40 2.740,00 D
1-BOVESPA C FRACIONARIO PETR4F PN N2 50 36,80 1.840,00 D
1-BOVESPA C VISTA HGLG11 FII 10 156,50 1.565,00 D

Resumo Financeiro
Taxa de liquidação 1,53
Emolumentos 0,31
Corretagem 4,90
I.R.R.F. s/ operações, base R$ 0,00 0,00`

interface SinacorParsedTrade {
  operation: 'buy' | 'sell'
  ticker: string
  name: string
  asset_class: string
  quantity: number
  unit_price: number
  gross_total: number
  fees: number
  is_duplicate?: boolean
}

interface SinacorParsedPayload {
  broker: string
  note_number?: string | null
  trade_date: string
  gross_volume: number
  fees_breakdown: {
    taxa_liquidacao: number
    emolumentos: number
    corretagem: number
    total_fees: number
    irrf_dedo_duro: number
  }
  trades: SinacorParsedTrade[]
}

function brl(v: number): string {
  return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(v || 0)
}

export function SinacorNoteImporterModal({
  open,
  token,
  onClose,
  onImported,
}: {
  open: boolean
  token?: string
  onClose: () => void
  onImported: () => void
}) {
  const fileRef = useRef<HTMLInputElement>(null)
  const [rawText, setRawText] = useState('')
  const [parsing, setParsing] = useState(false)
  const [committing, setCommitting] = useState(false)
  const [parsed, setParsed] = useState<SinacorParsedPayload | null>(null)
  const [err, setErr] = useState<string | null>(null)

  if (!open) return null

  const runParse = async (file?: File, textOverride?: string) => {
    if (!token) return
    setParsing(true)
    setErr(null)
    try {
      const fd = new FormData()
      if (file) {
        fd.append('file', file)
      } else {
        fd.append('raw_text', textOverride ?? rawText)
      }
      const res = await fetch(`${API_URL}/investments/sinacor/parse`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: fd,
      })
      const body = await res.json().catch(() => ({}))
      if (!res.ok) {
        throw new Error(body.detail || 'Não foi possível ler a nota SINACOR.')
      }
      setParsed(body)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Erro ao processar nota de corretagem')
    } finally {
      setParsing(false)
    }
  }

  const handleCommit = async () => {
    if (!token || !parsed) return
    setCommitting(true)
    setErr(null)
    try {
      const res = await fetch(`${API_URL}/investments/sinacor/commit`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          broker: parsed.broker,
          note_number: parsed.note_number,
          trade_date: parsed.trade_date,
          irrf_dedo_duro: parsed.fees_breakdown.irrf_dedo_duro,
          trades: parsed.trades,
        }),
      })
      const body = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(body.detail || 'Erro ao gravar operações SINACOR')
      dispatchToast(
        `Nota SINACOR importada! ${body.trades_imported} operação(ões) gravada(s) · Preço médio e DARF atualizados!`,
        'success'
      )
      setParsed(null)
      setRawText('')
      onImported()
      onClose()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Erro ao confirmar nota')
    } finally {
      setCommitting(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-[60] bg-slate-950/50 backdrop-blur-sm flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Importar Nota de Corretagem SINACOR B3"
    >
      <div className="glass-modal w-full max-w-2xl max-h-[90vh] overflow-y-auto p-6 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span
              className="w-10 h-10 rounded-2xl flex items-center justify-center text-white shrink-0"
              style={{ background: 'var(--accent)' }}
            >
              <FileText className="w-5 h-5" />
            </span>
            <div>
              <h2 className="text-base sm:text-lg font-bold text-slate-900 dark:text-white">
                Leitor de Nota de Corretagem B3 (Padrão SINACOR)
              </h2>
              <p className="text-xs text-slate-500">
                XP, BTG, Clear, Rico, Inter, Itaú, Ágora e NuInvest — rateio automático de emolumentos no preço médio e DARF
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar leitor SINACOR"
            className="p-2 rounded-xl text-slate-500 hover:bg-white/40 dark:hover:bg-white/10"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {err && (
          <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-400/40 text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{err}</span>
          </div>
        )}

        {!parsed ? (
          <div className="space-y-3">
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.txt"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) runParse(f)
                e.target.value = ''
              }}
            />

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                disabled={parsing}
                className="liquid-btn liquid-btn-primary px-4 py-2.5 rounded-xl text-xs font-semibold inline-flex items-center gap-1.5"
              >
                <Upload className="w-4 h-4" />
                {parsing ? 'Lendo PDF...' : 'Enviar PDF / TXT da Nota SINACOR'}
              </button>
              <button
                type="button"
                onClick={() => {
                  setRawText(SAMPLE_SINACOR)
                  runParse(undefined, SAMPLE_SINACOR)
                }}
                disabled={parsing}
                className="liquid-btn liquid-btn-glass px-3.5 py-2.5 rounded-xl text-xs font-semibold inline-flex items-center gap-1.5"
              >
                <Sparkles className="w-3.5 h-3.5" />
                Testar com Nota Exemplo (XP)
              </button>
            </div>

            <div className="space-y-1.5">
              <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300">
                Ou cole o texto copiado da nota de corretagem SINACOR:
              </label>
              <textarea
                rows={6}
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
                placeholder="Cole aqui o conteúdo da nota (1-BOVESPA C VISTA BBAS3 ...)"
                className="liquid-input w-full text-xs font-mono"
              />
              <div className="flex justify-end">
                <button
                  type="button"
                  disabled={!rawText.trim() || parsing}
                  onClick={() => runParse()}
                  className="liquid-btn liquid-btn-primary px-4 py-2 rounded-xl text-xs font-semibold disabled:opacity-50"
                >
                  {parsing ? 'Extraindo...' : 'Analisar Nota e Ratear Taxas'}
                </button>
              </div>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
              <div className="glass-card p-3">
                <span className="text-[10px] text-slate-500 block">Corretora / Nota</span>
                <strong className="text-slate-900 dark:text-white">
                  {parsed.broker} {parsed.note_number ? `#${parsed.note_number}` : ''}
                </strong>
              </div>
              <div className="glass-card p-3">
                <span className="text-[10px] text-slate-500 block">Data do Pregão</span>
                <strong className="text-slate-900 dark:text-white">{parsed.trade_date}</strong>
              </div>
              <div className="glass-card p-3">
                <span className="text-[10px] text-slate-500 block">Taxas Rateadas (B3+Corr.)</span>
                <strong className="text-amber-600 dark:text-amber-400">{brl(parsed.fees_breakdown.total_fees)}</strong>
              </div>
              <div className="glass-card p-3">
                <span className="text-[10px] text-slate-500 block">IRRF Dedo-Duro</span>
                <strong className="text-slate-900 dark:text-white">{brl(parsed.fees_breakdown.irrf_dedo_duro)}</strong>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-left text-slate-500 border-b border-slate-200/70 dark:border-white/10">
                    <th className="py-2 pr-2">Op</th>
                    <th className="py-2 pr-2">Ticker</th>
                    <th className="py-2 pr-2">Qtd</th>
                    <th className="py-2 pr-2">Preço</th>
                    <th className="py-2 pr-2">Taxas Rateadas</th>
                    <th className="py-2 text-right">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {parsed.trades.map((t, i) => (
                    <tr key={i} className="border-b border-slate-100/70 dark:border-white/5">
                      <td className="py-2 pr-2">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                            t.operation === 'buy'
                              ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                              : 'bg-rose-500/15 text-rose-700 dark:text-rose-300'
                          }`}
                        >
                          {t.operation === 'buy' ? 'Compra' : 'Venda'}
                        </span>
                      </td>
                      <td className="py-2 pr-2 font-bold text-slate-900 dark:text-white">{t.ticker}</td>
                      <td className="py-2 pr-2">{t.quantity}</td>
                      <td className="py-2 pr-2 tabular-nums money-value">{brl(t.unit_price)}</td>
                      <td className="py-2 pr-2 text-amber-600 dark:text-amber-400 tabular-nums money-value">{brl(t.fees)}</td>
                      <td className="py-2 text-right">
                        {t.is_duplicate ? (
                          <span className="text-[10px] font-semibold text-amber-600 dark:text-amber-400">Já importada</span>
                        ) : (
                          <span className="text-[10px] font-semibold text-emerald-600 dark:text-emerald-400 inline-flex items-center gap-0.5">
                            <CheckCircle2 className="w-3 h-3" /> Pronta
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between gap-2 pt-2">
              <button
                type="button"
                onClick={() => setParsed(null)}
                className="liquid-btn liquid-btn-glass px-4 py-2 rounded-xl text-xs font-semibold"
              >
                ← Trocar Nota
              </button>
              <button
                type="button"
                onClick={handleCommit}
                disabled={committing}
                className="liquid-btn liquid-btn-primary px-5 py-2.5 rounded-xl text-xs font-bold disabled:opacity-50"
              >
                {committing ? 'Importando...' : 'Confirmar e Atualizar Carteira + DARF'}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
