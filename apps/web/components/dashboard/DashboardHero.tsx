'use client'

import React, { useState } from 'react'
import Link from 'next/link'
import {
  CalendarClock,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Copy,
  CreditCard,
  Landmark,
  Link2,
  Receipt,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react'
import { dispatchToast } from '@/components/ui/ToastProvider'
import { AnimatedNumber } from '@/components/ui/VisualPrimitives'
import {
  BankVaultIllustration,
  CommitmentShieldIllustration,
} from '@/components/dashboard/DashboardIllustrations'
import {
  accountTypeShortLabel,
  type CommittedSummary,
  type UnifiedBankSummary,
} from '@/lib/dashboard/unifiedMetrics'

export interface DashboardHeroProps {
  bankSummary: UnifiedBankSummary
  committedSummary: CommittedSummary
  monthLabel: string
  loading?: boolean
  syncingBanks?: boolean
  onSyncBanks?: () => void
  onOpenInstallments?: () => void
}

function formatBRL(v: number): string {
  return new Intl.NumberFormat('pt-BR', {
    style: 'currency',
    currency: 'BRL',
  }).format(v || 0)
}

function formatRelativeSync(iso: string | null): string | null {
  if (!iso) return null
  const ts = Date.parse(iso)
  if (Number.isNaN(ts)) return null
  const diffMin = Math.max(0, Math.round((Date.now() - ts) / 60000))
  if (diffMin < 1) return 'agora'
  if (diffMin < 60) return `há ${diffMin} min`
  const diffHours = Math.round(diffMin / 60)
  if (diffHours < 24) return `há ${diffHours}h`
  const diffDays = Math.round(diffHours / 24)
  return `há ${diffDays}d`
}

export function DashboardHero({
  bankSummary,
  committedSummary,
  monthLabel,
  loading = false,
  syncingBanks = false,
  onSyncBanks,
  onOpenInstallments,
}: DashboardHeroProps) {
  const [showAllBanks, setShowAllBanks] = useState(false)
  const [hoveredBankId, setHoveredBankId] = useState<string | null>(null)
  const [showFormula, setShowFormula] = useState(false)

  if (loading) {
    return (
      <section
        aria-busy="true"
        aria-label="Carregando resumo principal"
        className="grid grid-cols-1 lg:grid-cols-2 gap-6"
      >
        <div className="glass-panel h-[330px] animate-pulse" />
        <div className="glass-panel h-[330px] animate-pulse" />
      </section>
    )
  }

  const visibleBanks = showAllBanks
    ? bankSummary.bankAccounts
    : bankSummary.bankAccounts.slice(0, 4)
  const hiddenBanksCount = Math.max(0, bankSummary.bankAccounts.length - 4)
  const positiveBanks = bankSummary.bankAccounts.filter((b) => b.balance > 0)
  const lastSyncLabel = formatRelativeSync(bankSummary.lastSyncAt)

  const clampedRatio = Math.max(0, Math.min(100, committedSummary.committedRatioPct))
  const isHealthy = committedSummary.healthStatus === 'healthy'
  const isTight = committedSummary.healthStatus === 'tight'

  const copyMoney = (label: string, value: number) => {
    const formatted = formatBRL(value)
    navigator.clipboard
      ?.writeText(formatted)
      .then(() => {
        dispatchToast(`${label} copiado: ${formatted}`, 'info', { durationMs: 2500 })
      })
      .catch(() => undefined)
  }

  return (
    <section
      aria-label="Dinheiro no banco e compromissos"
      data-testid="dashboard-hero"
      className="grid grid-cols-1 lg:grid-cols-2 gap-6"
    >
      {/* ─── CARD 1: DINHEIRO NO BANCO (OPEN FINANCE UNIFICADO) ─── */}
      <div className="group glass-panel relative overflow-hidden flex flex-col justify-between gap-5 p-6">
        {/* Decorative Illustration */}
        <div className="pointer-events-none hidden sm:block absolute -top-1 -right-1 opacity-90 mony-hover-float">
          <BankVaultIllustration className="w-28 h-24" />
        </div>

        <div className="space-y-4 relative z-10">
          {/* Header Row */}
          <div className="flex items-start justify-between gap-3 sm:pr-24">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="w-8 h-8 rounded-xl bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border border-emerald-500/25 flex items-center justify-center shrink-0">
                  <Landmark className="w-4 h-4" aria-hidden="true" />
                </span>
                <h2 className="text-sm font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300">
                  Dinheiro no Banco
                </h2>
              </div>

              <div className="flex items-center gap-2 flex-wrap">
                {bankSummary.openFinanceCount > 0 ? (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/25">
                    <span className="relative flex h-2 w-2" aria-hidden="true">
                      <span className="mony-live-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                      <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
                    </span>
                    Open Finance · {bankSummary.openFinanceCount}{' '}
                    {bankSummary.openFinanceCount === 1 ? 'banco' : 'bancos'}
                    {lastSyncLabel ? ` · ${lastSyncLabel}` : ''}
                  </span>
                ) : (
                  <Link
                    href="/settings/connections"
                    className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-blue-500/10 text-blue-700 dark:text-blue-300 border border-blue-500/25 hover:bg-blue-500/20 transition"
                  >
                    <Link2 className="w-3 h-3" aria-hidden="true" />
                    Conectar Open Finance
                  </Link>
                )}

                {onSyncBanks && (
                  <button
                    type="button"
                    onClick={onSyncBanks}
                    disabled={syncingBanks}
                    data-testid="sync-open-finance-btn"
                    className="no-print inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-white/65 dark:bg-white/10 text-slate-700 dark:text-slate-200 border border-white/70 dark:border-white/15 hover:bg-white/90 dark:hover:bg-white/20 transition disabled:opacity-60"
                    title="Puxar saldo atualizado de todos os bancos conectados via Open Finance"
                  >
                    <RefreshCw
                      className={`w-3 h-3 ${syncingBanks ? 'animate-spin' : ''}`}
                      aria-hidden="true"
                    />
                    {syncingBanks ? 'Atualizando...' : 'Sincronizar'}
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Main Unified Balance KPI */}
          <div className="flex items-baseline gap-2 flex-wrap group">
            <p
              data-testid="hero-bank-balance"
              className={`text-3xl sm:text-4xl font-extrabold tracking-tight tabular-nums money-value ${
                bankSummary.totalBankCash >= 0
                  ? 'text-slate-900 dark:text-white'
                  : 'text-rose-600 dark:text-rose-400'
              }`}
            >
              <AnimatedNumber value={bankSummary.totalBankCash} formatter={formatBRL} />
            </p>
            <button
              type="button"
              onClick={() => copyMoney('Dinheiro no Banco', bankSummary.totalBankCash)}
              aria-label="Copiar dinheiro no banco"
              title="Copiar valor"
              className="no-print p-1.5 rounded-lg text-slate-400 opacity-0 group-hover:opacity-100 focus:opacity-100 hover:text-slate-900 dark:hover:text-white transition"
            >
              <Copy className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>

          {/* Multi-Bank Proportional Bar */}
          {positiveBanks.length > 0 && (
            <div className="space-y-1.5">
              <div
                className="flex h-2.5 w-full rounded-full overflow-hidden bg-slate-200/75 dark:bg-white/10 gap-0.5"
                role="img"
                aria-label="Distribuição do saldo entre bancos"
              >
                {positiveBanks.map((bank) => (
                  <div
                    key={bank.id}
                    title={`${bank.name}: ${formatBRL(bank.balance)} (${bank.sharePct.toFixed(1)}%)`}
                    onMouseEnter={() => setHoveredBankId(bank.id)}
                    onMouseLeave={() => setHoveredBankId(null)}
                    className={`h-full first:rounded-l-full last:rounded-r-full transition-all duration-300 cursor-pointer ${
                      hoveredBankId && hoveredBankId !== bank.id ? 'opacity-45' : 'opacity-100'
                    }`}
                    style={{
                      width: `${Math.max(3, bank.sharePct)}%`,
                      backgroundColor: bank.color,
                    }}
                  />
                ))}
              </div>
              {hoveredBankId && (() => {
                const hb = positiveBanks.find((b) => b.id === hoveredBankId)
                if (!hb) return null
                return (
                  <p className="text-[11px] font-semibold text-slate-600 dark:text-slate-300 flex items-center gap-1.5">
                    <span className="w-2 h-2 rounded-full" style={{ backgroundColor: hb.color }} />
                    <span>{hb.name}:</span>
                    <strong className="money-value">{formatBRL(hb.balance)}</strong>
                    <span className="text-slate-400">({hb.sharePct.toFixed(1)}%)</span>
                  </p>
                )
              })()}
            </div>
          )}

          {/* Unified Per-Bank List */}
          {bankSummary.bankAccounts.length === 0 ? (
            <div className="rounded-2xl bg-white/45 dark:bg-white/5 border border-white/60 dark:border-white/10 p-4 flex items-center justify-between gap-3">
              <p className="text-xs text-slate-600 dark:text-slate-300">
                Conecte seus bancos no Open Finance ou cadastre uma conta para unificar seu saldo aqui.
              </p>
              <Link
                href="/settings/connections"
                className="liquid-btn liquid-btn-primary px-3 py-1.5 rounded-xl text-xs font-semibold shrink-0"
              >
                Conectar
              </Link>
            </div>
          ) : (
            <div className="space-y-1.5">
              {visibleBanks.map((bank) => (
                <Link
                  key={bank.id}
                  href="/dashboard/accounts"
                  className="flex items-center justify-between gap-3 px-3 py-2 rounded-xl bg-white/50 dark:bg-white/5 border border-white/65 dark:border-white/10 hover:bg-white/80 dark:hover:bg-white/10 transition"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span
                      className="w-7 h-7 rounded-lg flex items-center justify-center text-sm shrink-0"
                      style={{
                        backgroundColor: `${bank.color}20`,
                        border: `1px solid ${bank.color}40`,
                      }}
                      aria-hidden="true"
                    >
                      {bank.icon}
                    </span>
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <p className="text-xs font-semibold text-slate-900 dark:text-white truncate">
                          {bank.name}
                        </p>
                        {bank.isOpenFinance && (
                          <span
                            title="Sincronizado via Open Finance"
                            className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0"
                          />
                        )}
                      </div>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        {accountTypeShortLabel(bank.type)}
                        {bank.sharePct > 0 ? ` · ${bank.sharePct.toFixed(0)}%` : ''}
                      </p>
                    </div>
                  </div>
                  <span
                    className={`text-sm font-bold tabular-nums whitespace-nowrap money-value ${
                      bank.balance >= 0
                        ? 'text-slate-900 dark:text-white'
                        : 'text-rose-600 dark:text-rose-400'
                    }`}
                  >
                    {formatBRL(bank.balance)}
                  </span>
                </Link>
              ))}

              {hiddenBanksCount > 0 && (
                <button
                  type="button"
                  onClick={() => setShowAllBanks((v) => !v)}
                  className="w-full py-1.5 text-xs font-semibold text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white inline-flex items-center justify-center gap-1 transition"
                >
                  {showAllBanks ? (
                    <>
                      Mostrar menos <ChevronUp className="w-3.5 h-3.5" aria-hidden="true" />
                    </>
                  ) : (
                    <>
                      Ver mais {hiddenBanksCount} conta(s) <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
                    </>
                  )}
                </button>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="pt-3 border-t border-white/45 dark:border-white/10 flex items-center justify-between gap-2 flex-wrap text-xs">
          {bankSummary.totalInvestments > 0 ? (
            <Link
              href="/dashboard/investments"
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border border-indigo-500/20 font-semibold hover:bg-indigo-500/20 transition money-value"
            >
              <TrendingUp className="w-3.5 h-3.5" aria-hidden="true" />
              + {formatBRL(bankSummary.totalInvestments)} em Investimentos
            </Link>
          ) : (
            <span className="text-slate-500 dark:text-slate-400">
              Contas correntes, poupança e carteira
            </span>
          )}
          <Link
            href="/dashboard/accounts"
            className="font-semibold text-blue-600 dark:text-blue-400 hover:underline inline-flex items-center gap-0.5"
          >
            Gerenciar contas
            <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
          </Link>
        </div>
      </div>

      {/* ─── CARD 2: COMPROMETIDO (FATURAS, CONTAS FIXAS & PARCELAS) ─── */}
      <div className="group glass-panel relative overflow-hidden flex flex-col justify-between gap-5 p-6">
        {/* Decorative Illustration */}
        <div className="pointer-events-none hidden sm:block absolute -top-1 -right-1 opacity-90 mony-hover-float">
          <CommitmentShieldIllustration className="w-28 h-24" />
        </div>

        <div className="space-y-4 relative z-10">
          {/* Header Row */}
          <div className="flex items-start justify-between gap-3 sm:pr-24">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="w-8 h-8 rounded-xl bg-rose-500/15 text-rose-600 dark:text-rose-400 border border-rose-500/25 flex items-center justify-center shrink-0">
                  <Receipt className="w-4 h-4" aria-hidden="true" />
                </span>
                <h2 className="text-sm font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300">
                  Comprometido
                </h2>
              </div>

              <div className="flex items-center gap-2 flex-wrap">
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-white/60 dark:bg-white/10 text-slate-700 dark:text-slate-200 border border-white/70 dark:border-white/15">
                  {monthLabel}
                </span>
                <span
                  className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                    isHealthy
                      ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/25'
                      : isTight
                        ? 'bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/25'
                        : 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/25'
                  }`}
                >
                  {isHealthy ? (
                    <ShieldCheck className="w-3 h-3" aria-hidden="true" />
                  ) : (
                    <ShieldAlert className="w-3 h-3" aria-hidden="true" />
                  )}
                  {isHealthy ? 'Coberto pelo banco' : isTight ? 'Atenção à margem' : 'Acima do saldo'}
                </span>
              </div>
            </div>
          </div>

          {/* Main Committed KPI */}
          <div className="flex items-baseline gap-2 flex-wrap group">
            <p
              data-testid="hero-committed-total"
              className="text-3xl sm:text-4xl font-extrabold tracking-tight tabular-nums text-slate-900 dark:text-white money-value"
            >
              <AnimatedNumber value={committedSummary.totalCommitted} formatter={formatBRL} />
            </p>
            <button
              type="button"
              onClick={() => copyMoney('Total Comprometido', committedSummary.totalCommitted)}
              aria-label="Copiar total comprometido"
              title="Copiar valor"
              className="no-print p-1.5 rounded-lg text-slate-400 opacity-0 group-hover:opacity-100 focus:opacity-100 hover:text-slate-900 dark:hover:text-white transition"
            >
              <Copy className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>

          {/* Coverage Bridge Meter */}
          <div className="rounded-2xl bg-white/50 dark:bg-white/5 border border-white/65 dark:border-white/10 p-3.5 space-y-2">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="inline-flex items-center gap-1.5 font-semibold text-slate-700 dark:text-slate-200">
                {committedSummary.freeAfterCommitted >= 0
                  ? 'Livre após compromissos'
                  : 'Faltam para cobrir'}
                <button
                  type="button"
                  onClick={() => setShowFormula((v) => !v)}
                  aria-expanded={showFormula}
                  aria-label="Como este valor é calculado"
                  title="Ver fórmula do cálculo"
                  className="w-4 h-4 rounded-full bg-slate-200/80 dark:bg-white/15 text-[10px] font-bold text-slate-600 dark:text-slate-300 inline-flex items-center justify-center hover:bg-blue-500/20 hover:text-blue-600 transition-colors"
                >
                  ?
                </button>
              </span>
              <span
                data-testid="hero-free-balance"
                className={`font-extrabold tabular-nums money-value ${
                  committedSummary.freeAfterCommitted >= 0
                    ? 'text-emerald-600 dark:text-emerald-400'
                    : 'text-rose-600 dark:text-rose-400'
                }`}
              >
                {formatBRL(Math.abs(committedSummary.freeAfterCommitted))}
              </span>
            </div>
            {showFormula && (
              <p className="text-[11px] px-2.5 py-1.5 rounded-xl bg-white/70 dark:bg-slate-900/50 border border-white/70 dark:border-white/10 text-slate-600 dark:text-slate-300 money-value">
                Bancos ({formatBRL(bankSummary.totalBankCash)}) − Comprometido ({formatBRL(committedSummary.totalCommitted)}) ={' '}
                <strong>{formatBRL(committedSummary.freeAfterCommitted)}</strong>
              </p>
            )}
            <div
              className="h-2.5 w-full rounded-full bg-slate-200/75 dark:bg-white/10 overflow-hidden"
              role="progressbar"
              aria-valuenow={clampedRatio}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label={`${committedSummary.committedRatioPct}% do dinheiro no banco está comprometido`}
            >
              <div
                className={`h-full rounded-full transition-all duration-500 ${
                  isHealthy
                    ? 'bg-gradient-to-r from-emerald-500 to-sky-500'
                    : isTight
                      ? 'bg-gradient-to-r from-amber-500 to-orange-500'
                      : 'bg-gradient-to-r from-rose-500 to-red-600'
                }`}
                style={{ width: `${Math.min(100, Math.max(committedSummary.totalCommitted > 0 ? 4 : 0, clampedRatio))}%` }}
              />
            </div>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              {bankSummary.totalBankCash > 0
                ? `${committedSummary.committedRatioPct}% do saldo em banco comprometido neste mês`
                : 'Conecte ou cadastre suas contas bancárias para comparar com o saldo'}
            </p>
          </div>

          {/* Clean Breakdown Rows */}
          <div className="space-y-1.5">
            <Link
              href="/dashboard/cards"
              className="group/row flex items-center justify-between gap-3 px-3 py-2 rounded-xl bg-white/50 dark:bg-white/5 border border-white/65 dark:border-white/10 hover:bg-white/85 dark:hover:bg-white/10 transition-all hover:translate-x-0.5"
            >
              <span className="inline-flex items-center gap-2.5 text-xs font-semibold text-slate-800 dark:text-slate-100">
                <span className="w-7 h-7 rounded-lg bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center shrink-0">
                  <CreditCard className="w-3.5 h-3.5" aria-hidden="true" />
                </span>
                Faturas de Cartão
              </span>
              <span className="inline-flex items-center gap-1 text-sm font-bold tabular-nums text-slate-900 dark:text-white money-value">
                {formatBRL(committedSummary.cardsCommitted)}
                <ChevronRight className="w-3.5 h-3.5 text-slate-400 opacity-60 group-hover/row:opacity-100 group-hover/row:translate-x-0.5 transition" aria-hidden="true" />
              </span>
            </Link>

            <Link
              href="/dashboard/recurring"
              className="group/row flex items-center justify-between gap-3 px-3 py-2 rounded-xl bg-white/50 dark:bg-white/5 border border-white/65 dark:border-white/10 hover:bg-white/85 dark:hover:bg-white/10 transition-all hover:translate-x-0.5"
            >
              <span className="inline-flex items-center gap-2.5 text-xs font-semibold text-slate-800 dark:text-slate-100">
                <span className="w-7 h-7 rounded-lg bg-amber-500/15 text-amber-600 dark:text-amber-400 flex items-center justify-center shrink-0">
                  <CalendarClock className="w-3.5 h-3.5" aria-hidden="true" />
                </span>
                {committedSummary.usedExpenseFallback
                  ? 'Despesas do Mês'
                  : 'Contas Fixas & Boletos'}
              </span>
              <span className="inline-flex items-center gap-1 text-sm font-bold tabular-nums text-slate-900 dark:text-white money-value">
                {formatBRL(
                  committedSummary.usedExpenseFallback
                    ? committedSummary.totalCommitted
                    : committedSummary.fixedAndBoletosCommitted
                )}
                <ChevronRight className="w-3.5 h-3.5 text-slate-400 opacity-60 group-hover/row:opacity-100 group-hover/row:translate-x-0.5 transition" aria-hidden="true" />
              </span>
            </Link>
          </div>
        </div>

        {/* Footer — Installments context (non-double-counted) */}
        <div className="pt-3 border-t border-white/45 dark:border-white/10 flex items-center justify-between gap-2 flex-wrap text-xs">
          <span className="text-slate-600 dark:text-slate-300 money-value">
            {committedSummary.installmentsCountThisMonth > 0
              ? `Inclui ${committedSummary.installmentsCountThisMonth} parcela(s) (${formatBRL(committedSummary.installmentsThisMonth)})`
              : 'Sem parcelas ativas neste mês'}
            {committedSummary.futureInstallmentsCommitted > 0
              ? ` · Próx. meses: ${formatBRL(committedSummary.futureInstallmentsCommitted)}`
              : ''}
          </span>
          {onOpenInstallments ? (
            <button
              type="button"
              onClick={onOpenInstallments}
              className="font-semibold text-blue-600 dark:text-blue-400 hover:underline inline-flex items-center gap-0.5"
            >
              Ver parcelas
              <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          ) : (
            <Link
              href="/dashboard/cards"
              className="font-semibold text-blue-600 dark:text-blue-400 hover:underline inline-flex items-center gap-0.5"
            >
              Ver faturas
              <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
            </Link>
          )}
        </div>
      </div>
    </section>
  )
}
