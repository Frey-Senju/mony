'use client'

import React, { useEffect, useState } from 'react'
import Link from 'next/link'
import {
  Camera,
  ChevronLeft,
  ChevronRight,
  Clock,
  PieChart,
  Plus,
  RefreshCw,
  Wallet,
} from 'lucide-react'
import { Next7DaysWidget } from '@/components/dashboard/Next7DaysWidget'
import { PwaInstallPrompt } from '@/components/pwa/PwaInstallPrompt'
import { AnimatedNumber } from '@/components/ui/VisualPrimitives'
import type { Budget } from '@/hooks/useBudgets'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export interface MobileHomeAccount {
  id: string
  name: string
  balance?: number
}

export interface MobileHomeProps {
  token?: string
  userName?: string
  greeting: string
  monthLabel: string
  onPrevMonth: () => void
  onNextMonth: () => void
  accounts: MobileHomeAccount[]
  currentBalance: number
  bankBalance?: number
  committedTotal?: number
  openFinanceCount?: number
  onSyncBanks?: () => void
  syncingBanks?: boolean
  totalSpent: number
  totalIncome: number
  budgets: Budget[]
  refreshKey?: number
}

function brl(v: number): string {
  return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(v || 0)
}

/**
 * Início mobile enxuto (< lg). Reusa os mesmos dados já carregados pela
 * página do dashboard (contas, resumo do mês, budgets) e o widget de
 * próximos vencimentos; nenhuma lógica de negócio nova.
 */
export function MobileHome({
  token,
  userName,
  greeting,
  monthLabel,
  onPrevMonth,
  onNextMonth,
  accounts,
  currentBalance,
  bankBalance,
  committedTotal,
  openFinanceCount = 0,
  onSyncBanks,
  syncingBanks = false,
  totalSpent,
  totalIncome,
  budgets,
  refreshKey = 0,
}: MobileHomeProps) {
  const effectiveBankBalance = bankBalance !== undefined ? bankBalance : currentBalance
  const [pendingCount, setPendingCount] = useState<number | null>(null)

  useEffect(() => {
    if (!token) return
    let active = true
    fetch(`${API_URL}/open-finance/pluggy/pending?status_filter=pending`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (active && d) setPendingCount(Number(d.pending_count ?? 0))
      })
      .catch(() => undefined)
    const onUpdated = () => {
      fetch(`${API_URL}/open-finance/pluggy/pending?status_filter=pending`, {
        headers: { Authorization: `Bearer ${token}` },
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (active && d) setPendingCount(Number(d.pending_count ?? 0))
        })
        .catch(() => undefined)
    }
    window.addEventListener('mony:transactions-updated', onUpdated)
    return () => {
      active = false
      window.removeEventListener('mony:transactions-updated', onUpdated)
    }
  }, [token, refreshKey])

  const teto = budgets.reduce((s, b) => s + (Number(b.limit_amount) || 0), 0)
  const gastoNosLimites = budgets.reduce((s, b) => s + (Number(b.spent_amount) || 0), 0)
  const sobra = totalIncome - totalSpent
  // Gasto vs teto: usa os limites cadastrados; sem limites, compara com a renda do mês.
  const baseTeto = teto > 0 ? teto : totalIncome
  const gastoBase = teto > 0 ? gastoNosLimites : totalSpent
  const pctTeto = baseTeto > 0 ? Math.min(100, Math.round((gastoBase / baseTeto) * 100)) : 0
  const estourou = baseTeto > 0 && gastoBase > baseTeto

  const openQuickAdd = () => window.dispatchEvent(new Event('mony:quick-add'))
  const openScan = () =>
    window.dispatchEvent(new CustomEvent('mony:open-ai', { detail: { tab: 'import' } }))

  return (
    <div className="lg:hidden space-y-4" data-testid="mobile-home">
      {/* Saudação + seletor de mês compacto */}
      <header className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <h1 className="text-xl font-bold text-slate-900 dark:text-white truncate">
            {greeting}
            {userName ? `, ${userName.split(' ')[0]}` : ''}
          </h1>
          <p className="text-xs text-slate-600 dark:text-slate-300">{monthLabel}</p>
        </div>
        <div className="inline-flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={onPrevMonth}
            aria-label="Mês anterior"
            className="liquid-btn liquid-btn-glass min-w-[44px] min-h-[44px] grid place-items-center rounded-xl"
          >
            <ChevronLeft className="w-5 h-5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={onNextMonth}
            aria-label="Próximo mês"
            className="liquid-btn liquid-btn-glass min-w-[44px] min-h-[44px] grid place-items-center rounded-xl"
          >
            <ChevronRight className="w-5 h-5" aria-hidden="true" />
          </button>
        </div>
      </header>

      <PwaInstallPrompt variant="banner" />

      {/* Saldo no banco (Open Finance unificado) + Comprometido */}
      <section className="glass-panel space-y-3" aria-label="Saldo e contas">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 flex-wrap">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Saldo total nos bancos
            </p>
            {openFinanceCount > 0 && (
              <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
                <span className="relative flex h-1.5 w-1.5" aria-hidden="true">
                  <span className="mony-live-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                  <span className="relative inline-flex rounded-full h-1.5 w-1.5 bg-emerald-500" />
                </span>
                Open Finance
              </span>
            )}
          </div>
          <div className="inline-flex items-center gap-2">
            {onSyncBanks && (
              <button
                type="button"
                onClick={onSyncBanks}
                disabled={syncingBanks}
                aria-label="Sincronizar saldos Open Finance"
                className="p-2 rounded-xl bg-white/55 dark:bg-white/10 text-slate-700 dark:text-slate-200 disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${syncingBanks ? 'animate-spin' : ''}`} aria-hidden="true" />
              </button>
            )}
            <Link
              href="/dashboard/accounts"
              className="text-xs font-semibold text-blue-600 dark:text-blue-400 min-h-[44px] inline-flex items-center"
            >
              Ver contas
            </Link>
          </div>
        </div>
        <p className="text-3xl font-extrabold text-slate-900 dark:text-white money-value tabular-nums">
          <AnimatedNumber value={effectiveBankBalance} formatter={brl} />
        </p>
        {committedTotal !== undefined && (
          <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-rose-500/10 border border-rose-500/20 text-xs">
            <span className="font-semibold text-rose-700 dark:text-rose-300">
              Comprometido no mês
            </span>
            <span className="font-bold tabular-nums text-rose-700 dark:text-rose-300 money-value">
              <AnimatedNumber value={committedTotal} formatter={brl} />
            </span>
          </div>
        )}
        {accounts.length > 0 && (
          <ul className="divide-y divide-white/40 dark:divide-white/10">
            {accounts.slice(0, 4).map((a) => (
              <li key={a.id} className="flex items-center justify-between gap-2 py-2 text-sm">
                <span className="inline-flex items-center gap-2 min-w-0 text-slate-700 dark:text-slate-200">
                  <Wallet className="w-4 h-4 shrink-0 opacity-70" aria-hidden="true" />
                  <span className="truncate">{a.name}</span>
                </span>
                <span className="font-semibold tabular-nums money-value text-slate-900 dark:text-white">
                  {brl(Number(a.balance || 0))}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Gasto do mês vs teto + sobra */}
      <section className="glass-panel space-y-3" aria-label="Gasto do mês e sobra">
        <div className="flex items-baseline justify-between gap-2">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            {teto > 0 ? 'Gasto vs teto dos limites' : 'Gasto do mês'}
          </p>
          <Link
            href="/dashboard/budgets"
            className="text-xs font-semibold text-blue-600 dark:text-blue-400 min-h-[44px] inline-flex items-center"
          >
            Limites
          </Link>
        </div>
        <p className="text-2xl font-extrabold text-slate-900 dark:text-white money-value">
          {brl(gastoBase)}
          {baseTeto > 0 && (
            <span className="text-sm font-semibold text-slate-500 dark:text-slate-400">
              {' '}
              de {brl(baseTeto)}
              {teto === 0 ? ' de renda' : ''}
            </span>
          )}
        </p>
        {baseTeto > 0 && (
          <>
            <div
              className="w-full bg-slate-200/75 dark:bg-white/10 rounded-full h-2.5 overflow-hidden"
              role="progressbar"
              aria-valuenow={pctTeto}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label={`${pctTeto}% do teto utilizado`}
            >
              <div
                className={`h-full rounded-full transition-all ${
                  estourou
                    ? 'bg-gradient-to-r from-rose-500 to-red-500'
                    : pctTeto >= 80
                      ? 'bg-gradient-to-r from-amber-500 to-orange-400'
                      : 'bg-gradient-to-r from-emerald-500 to-teal-400'
                }`}
                style={{ width: `${pctTeto}%` }}
              />
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-300">
              {estourou
                ? `Acima do teto em ${brl(gastoBase - baseTeto)}`
                : `Restam ${brl(baseTeto - gastoBase)} do teto (${pctTeto}% usado)`}
            </p>
          </>
        )}
        <div className="grid grid-cols-2 gap-3 pt-1">
          <div className="rounded-2xl bg-white/50 dark:bg-white/5 border border-white/60 dark:border-white/10 p-3">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Entradas
            </p>
            <p className="font-bold text-emerald-700 dark:text-emerald-300 money-value">
              {brl(totalIncome)}
            </p>
          </div>
          <div className="rounded-2xl bg-white/50 dark:bg-white/5 border border-white/60 dark:border-white/10 p-3">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Sobra do mês
            </p>
            <p
              className={`font-bold money-value ${
                sobra >= 0
                  ? 'text-emerald-700 dark:text-emerald-300'
                  : 'text-rose-700 dark:text-rose-300'
              }`}
            >
              {brl(sobra)}
            </p>
          </div>
        </div>
      </section>

      {/* Pendências Open Finance */}
      {pendingCount !== null && pendingCount > 0 && (
        <Link
          href="/dashboard/pendencias"
          className="glass-panel flex items-center justify-between gap-3 border-amber-400/50 min-h-[56px]"
          aria-label={`${pendingCount} pendência(s) do Open Finance aguardando aprovação`}
        >
          <span className="inline-flex items-center gap-2.5 font-semibold text-slate-900 dark:text-white">
            <Clock className="w-5 h-5 text-amber-500 shrink-0" aria-hidden="true" />
            Pendências do banco
          </span>
          <span className="px-2.5 py-1 rounded-full text-xs font-bold bg-amber-500 text-white shrink-0">
            {pendingCount > 99 ? '99+' : pendingCount}
          </span>
        </Link>
      )}

      {/* Atalhos rápidos */}
      <nav className="grid grid-cols-4 gap-2" aria-label="Atalhos rápidos">
        <button
          type="button"
          onClick={openQuickAdd}
          className="glass-card min-h-[64px] flex flex-col items-center justify-center gap-1 text-[11px] font-semibold text-slate-800 dark:text-slate-100"
        >
          <Plus className="w-5 h-5" aria-hidden="true" />
          Lançar
        </button>
        <button
          type="button"
          onClick={openScan}
          aria-label="Escanear recibo ou fatura"
          className="glass-card min-h-[64px] flex flex-col items-center justify-center gap-1 text-[11px] font-semibold text-slate-800 dark:text-slate-100"
        >
          <Camera className="w-5 h-5" aria-hidden="true" />
          Escanear
        </button>
        <Link
          href="/dashboard/pendencias"
          className="glass-card relative min-h-[64px] flex flex-col items-center justify-center gap-1 text-[11px] font-semibold text-slate-800 dark:text-slate-100"
        >
          <Clock className="w-5 h-5" aria-hidden="true" />
          Pendências
          {pendingCount !== null && pendingCount > 0 && (
            <span className="absolute top-1.5 right-1.5 px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-amber-500 text-white">
              {pendingCount > 99 ? '99+' : pendingCount}
            </span>
          )}
        </Link>
        <Link
          href="/dashboard/budgets"
          className="glass-card min-h-[64px] flex flex-col items-center justify-center gap-1 text-[11px] font-semibold text-slate-800 dark:text-slate-100"
        >
          <PieChart className="w-5 h-5" aria-hidden="true" />
          Limites
        </Link>
      </nav>

      {/* Próximos vencimentos (mesmo widget do desktop) */}
      <Next7DaysWidget token={token} refreshKey={refreshKey} />
    </div>
  )
}
