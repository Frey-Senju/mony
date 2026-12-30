'use client'

import React, { useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { PrivateRoute } from '@/components/auth/PrivateRoute'
import { MonthlySummaryCard } from '@/components/reports/MonthlySummaryCard'
import { CategoryBreakdownChart } from '@/components/reports/CategoryBreakdownChart'
import { ReportsAnalyticsPro } from '@/components/reports/ReportsAnalyticsPro'
import { TagsProjectsCenter } from '@/components/reports/TagsProjectsCenter'
import { shiftMonth, useReports } from '@/hooks/useReports'
import { useCategories } from '@/hooks/useCategories'
import { useAuth } from '@/stores/auth/useAuth'
import { exportReportToCSV } from '@/utils/export'
import { localDateISO } from '@/utils/date'

/**
 * /dashboard/reports — monthly financial reports.
 *
 * Renders a month selector, a three-card monthly summary, and a category
 * breakdown pie chart. Both datasets are fetched in parallel via
 * ``useReports`` on mount and on every month change.
 */

const MONTH_LABELS_PT_BR = [
  'Janeiro',
  'Fevereiro',
  'Março',
  'Abril',
  'Maio',
  'Junho',
  'Julho',
  'Agosto',
  'Setembro',
  'Outubro',
  'Novembro',
  'Dezembro',
]

const MONTH_SHORT_PT_BR = [
  'Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun',
  'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez',
]

export default function ReportsPage() {
  return (
    <PrivateRoute>
      <ReportsContent />
    </PrivateRoute>
  )
}

function ReportsContent() {
  const auth = useAuth()
  const { user } = auth
  const token = auth.tokens?.access_token
  const pathname = usePathname()

  const now = useMemo(() => new Date(), [])
  const [year, setYear] = useState<number>(now.getFullYear())
  const [month, setMonth] = useState<number>(now.getMonth() + 1)

  useEffect(() => {
    if (typeof window === 'undefined') return
    const params = new URLSearchParams(window.location.search)
    const yParam = Number(params.get('year'))
    const mParam = Number(params.get('month'))
    if (Number.isInteger(yParam) && yParam >= 2000 && yParam <= 2100) {
      setYear(yParam)
    }
    if (Number.isInteger(mParam) && mParam >= 1 && mParam <= 12) {
      setMonth(mParam)
    }
  }, [])

  // Date range mode
  const [mode, setMode] = useState<'month' | 'range'>('month')
  const todayISO = localDateISO(now)
  const [startDate, setStartDate] = useState<string>(todayISO.slice(0, 8) + '01')
  const [endDate, setEndDate] = useState<string>(todayISO)
  const [pendingStart, setPendingStart] = useState<string>(startDate)
  const [pendingEnd, setPendingEnd] = useState<string>(endDate)
  const [rangeApplied, setRangeApplied] = useState(false)

  const { summary, breakdown, loading, error, fetchReports } = useReports(token)
  const { categories: userCategories } = useCategories(token)

  useEffect(() => {
    document.title = `Mony · Relatórios (${MONTH_LABELS_PT_BR[month - 1]} ${year})`
  }, [year, month])

  useEffect(() => {
    if (mode !== 'month') return
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) {
        return
      }
      if (!e.altKey || e.ctrlKey || e.metaKey) return
      if (e.key === 'ArrowLeft') {
        e.preventDefault()
        const next = shiftMonth(year, month, -1)
        setYear(next.year)
        setMonth(next.month)
      } else if (e.key === 'ArrowRight') {
        e.preventDefault()
        const next = shiftMonth(year, month, 1)
        setYear(next.year)
        setMonth(next.month)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [mode, year, month])

  useEffect(() => {
    if (!token) return
    if (mode === 'month') {
      fetchReports({ year, month })
    } else if (rangeApplied) {
      fetchReports({ start_date: startDate, end_date: endDate })
    }
  }, [token, year, month, mode, startDate, endDate, rangeApplied, fetchReports])

  const applyRange = () => {
    setStartDate(pendingStart)
    setEndDate(pendingEnd)
    setRangeApplied(true)
  }

  const switchMode = (next: 'month' | 'range') => {
    setMode(next)
    setRangeApplied(false)
  }

  const handleMonthInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    // <input type="month"> emits "YYYY-MM".
    const value = e.target.value
    if (!value) return
    const [y, m] = value.split('-').map((v) => parseInt(v, 10))
    if (Number.isFinite(y) && Number.isFinite(m) && m >= 1 && m <= 12) {
      setYear(y)
      setMonth(m)
    }
  }

  const handlePrevMonth = () => {
    const next = shiftMonth(year, month, -1)
    setYear(next.year)
    setMonth(next.month)
  }

  const handleNextMonth = () => {
    const next = shiftMonth(year, month, 1)
    setYear(next.year)
    setMonth(next.month)
  }

  // Format YYYY-MM for <input type="month">
  const monthInputValue = `${year}-${String(month).padStart(2, '0')}`
  const monthLabel = `${MONTH_LABELS_PT_BR[month - 1]} de ${year}`

  return (
    <div className="min-h-screen">
      {/* Header */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-8">
        <div className="glass-panel">
          <div className="flex items-center justify-between flex-wrap gap-4">
            <div>
              <h1
                className="text-3xl font-bold text-slate-900 dark:text-slate-100"
                data-testid="reports-title"
              >
                Relatórios financeiros
              </h1>
              <p className="text-slate-600 dark:text-slate-300 mt-1">
                {user?.full_name
                  ? `${user.full_name} — ${monthLabel}`
                  : monthLabel}
              </p>
            </div>

            <div className="flex items-center gap-4">
              <div className="flex gap-1 bg-white/50 dark:bg-white/10 border border-white/60 dark:border-white/15 rounded-xl p-1" data-testid="report-tabs">
                <Link
                  href="/dashboard/reports"
                  className={`px-4 py-1.5 text-sm rounded-lg font-medium transition ${
                    pathname === '/dashboard/reports'
                      ? 'liquid-nav-active shadow-sm'
                      : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-slate-100'
                  }`}
                >
                  Mensal
                </Link>
                <Link
                  href="/dashboard/reports/annual"
                  className={`px-4 py-1.5 text-sm rounded-lg font-medium transition ${
                    pathname === '/dashboard/reports/annual'
                      ? 'liquid-nav-active shadow-sm'
                      : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-slate-100'
                  }`}
                >
                  Anual
                </Link>
              </div>
              <Link
                href="/dashboard"
                className="text-sm font-medium text-blue-600 dark:text-blue-400 hover:underline"
                data-testid="back-to-dashboard"
              >
                ← Dashboard
              </Link>
            </div>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-8">
        {/* Period Mode Toggle */}
        <section className="glass-panel p-4 space-y-4">
          <div className="flex gap-2" data-testid="mode-toggle">
            <button
              type="button"
              onClick={() => switchMode('month')}
              className={`px-4 py-2 text-sm rounded-md font-medium transition ${
                mode === 'month'
                  ? 'bg-blue-600 text-white'
                  : 'border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
              }`}
              data-testid="mode-month"
            >
              Por Mês
            </button>
            <button
              type="button"
              onClick={() => switchMode('range')}
              className={`px-4 py-2 text-sm rounded-md font-medium transition ${
                mode === 'range'
                  ? 'bg-blue-600 text-white'
                  : 'border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
              }`}
              data-testid="mode-range"
            >
              Período
            </button>
          </div>

          {mode === 'month' && (
            <div className="space-y-3">
              <div className="flex items-center gap-3 flex-wrap" data-testid="month-selector">
                <button
                  type="button"
                  onClick={handlePrevMonth}
                  className="liquid-btn liquid-btn-glass px-3 py-2 text-sm rounded-xl transition"
                  data-testid="month-prev"
                  aria-label="Mês anterior"
                >
                  ← Anterior
                </button>
                <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300">
                  <span>Mês:</span>
                  <input
                    type="month"
                    value={monthInputValue}
                    onChange={handleMonthInputChange}
                    className="input-base py-1.5 w-auto text-sm"
                    data-testid="month-input"
                  />
                </label>
                <button
                  type="button"
                  onClick={handleNextMonth}
                  className="liquid-btn liquid-btn-glass px-3 py-2 text-sm rounded-xl transition"
                  data-testid="month-next"
                  aria-label="Próximo mês"
                >
                  Próximo →
                </button>
                <span className="ml-auto text-sm font-semibold text-slate-600 dark:text-slate-300" data-testid="selected-month-label">
                  {monthLabel}
                </span>
              </div>

              {/* 12-Month Quick Picker Pills */}
              <div className="flex items-center gap-1.5 flex-wrap pt-1" aria-label="Selecionar mês rapidamente">
                {MONTH_SHORT_PT_BR.map((lbl, idx) => {
                  const mNum = idx + 1
                  const active = month === mNum
                  return (
                    <button
                      key={lbl}
                      type="button"
                      onClick={() => setMonth(mNum)}
                      className={`px-2.5 py-1 rounded-full text-xs font-semibold transition border ${
                        active
                          ? 'liquid-btn-primary border-transparent shadow-sm'
                          : 'bg-white/45 dark:bg-white/5 border-white/60 dark:border-white/10 text-slate-700 dark:text-slate-300 hover:bg-white/75 dark:hover:bg-white/15'
                      }`}
                    >
                      {lbl}
                    </button>
                  )
                })}
              </div>
            </div>
          )}

          {mode === 'range' && (
            <div className="flex items-end gap-3 flex-wrap" data-testid="date-range-picker">
              <label className="flex flex-col gap-1 text-sm text-slate-700 dark:text-slate-300">
                <span>De:</span>
                <input
                  type="date"
                  value={pendingStart}
                  onChange={(e) => setPendingStart(e.target.value)}
                  className="px-3 py-2 border border-slate-200 dark:border-slate-700 rounded-md bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  data-testid="range-start"
                />
              </label>
              <label className="flex flex-col gap-1 text-sm text-slate-700 dark:text-slate-300">
                <span>Até:</span>
                <input
                  type="date"
                  value={pendingEnd}
                  onChange={(e) => setPendingEnd(e.target.value)}
                  className="px-3 py-2 border border-slate-200 dark:border-slate-700 rounded-md bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  data-testid="range-end"
                />
              </label>
              <button
                type="button"
                onClick={applyRange}
                disabled={!pendingStart || !pendingEnd || pendingStart > pendingEnd}
                className="px-4 py-2 text-sm rounded-md bg-blue-600 text-white font-medium hover:bg-blue-700 transition disabled:opacity-50 disabled:cursor-not-allowed"
                data-testid="apply-range"
              >
                Aplicar
              </button>
              {rangeApplied && (
                <span className="text-sm text-slate-500 dark:text-slate-400">
                  {startDate} → {endDate}
                </span>
              )}
            </div>
          )}
        </section>

        {/* Export Actions */}
        <section className="flex gap-3 no-print" data-testid="export-actions">
          <button
            type="button"
            onClick={() => {
              exportReportToCSV(
                {
                  total_income: summary?.total_income ?? 0,
                  total_expenses: summary?.total_expenses ?? 0,
                  net_balance: summary?.net_balance ?? 0,
                },
                (breakdown?.items ?? []).map((item) => ({
                  name: item.category_name,
                  amount: item.total,
                  percentage: item.percentage,
                })),
                mode === 'month' ? monthLabel : `${startDate} → ${endDate}`
              )
            }}
            disabled={loading || (!summary && !breakdown)}
            className="flex items-center gap-2 px-4 py-2 text-sm rounded-md border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition disabled:opacity-50 disabled:cursor-not-allowed"
            data-testid="export-csv"
          >
            ↓ Exportar CSV
          </button>
          <button
            type="button"
            onClick={async () => {
              if (!token) return
              const apiUrl = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
              const res = await fetch(`${apiUrl}/reports/export-xlsx?year=${year}`, {
                headers: { Authorization: `Bearer ${token}` },
              })
              if (!res.ok) return
              const blob = await res.blob()
              const url = URL.createObjectURL(blob)
              const a = document.createElement('a')
              a.href = url
              a.download = `mony-relatorio-${year}.xlsx`
              a.click()
              URL.revokeObjectURL(url)
            }}
            disabled={!token}
            className="flex items-center gap-2 px-4 py-2 text-sm rounded-md border border-emerald-300 dark:border-emerald-700 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-50 dark:hover:bg-emerald-950/30 transition disabled:opacity-50"
            data-testid="export-xlsx"
          >
            ↓ Exportar Excel (.xlsx)
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="flex items-center gap-2 px-4 py-2 text-sm rounded-md border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition"
            data-testid="print-pdf"
          >
            🖨 Imprimir / PDF
          </button>
        </section>

        {/* Error banner */}
        {error && (
          <div
            className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-4 text-red-700 dark:text-red-300"
            data-testid="reports-error"
          >
            Erro ao carregar relatórios: {error}
          </div>
        )}

        {/* Monthly Summary */}
        <section>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100 mb-4">
            Resumo do mês
          </h2>
          <MonthlySummaryCard
            totalIncome={summary?.total_income ?? 0}
            totalExpenses={summary?.total_expenses ?? 0}
            netBalance={summary?.net_balance ?? 0}
            loading={loading}
          />
          {/* EPIC-017 Wave 3: Visual Income Flow Bar (Despesas vs Economia) */}
          {!loading && summary && (summary.total_income > 0 || summary.total_expenses > 0) && (() => {
            const totalBase = Math.max(1, summary.total_income, summary.total_expenses)
            const expPct = Math.min(100, Math.round((summary.total_expenses / totalBase) * 100))
            const savePct = Math.max(0, 100 - expPct)
            return (
              <div className="mt-4 glass-card p-4 space-y-2">
                <div className="flex items-center justify-between text-xs font-semibold">
                  <span className="text-slate-700 dark:text-slate-200">
                    Fluxo da Renda no Período
                  </span>
                  <span className={summary.net_balance >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}>
                    {summary.net_balance >= 0
                      ? `${savePct}% economizado · ${expPct}% comprometido`
                      : `Despesas acima da renda (${expPct}%)`}
                  </span>
                </div>
                <div className="h-3 rounded-full bg-slate-200/70 dark:bg-white/10 overflow-hidden flex">
                  <div
                    className="h-full bg-gradient-to-r from-rose-500 to-amber-500 transition-all duration-500"
                    style={{ width: `${expPct}%` }}
                  />
                  {summary.net_balance > 0 && (
                    <div
                      className="h-full bg-gradient-to-r from-emerald-500 to-teal-400 transition-all duration-500"
                      style={{ width: `${savePct}%` }}
                    />
                  )}
                </div>
              </div>
            )
          })()}
          {!loading &&
            summary &&
            summary.total_income === 0 &&
            summary.total_expenses === 0 && (
              <div
                className="mt-4 bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg p-4 text-blue-700 dark:text-blue-300"
                data-testid="reports-empty-state"
              >
                Nenhuma transação encontrada em {monthLabel.toLowerCase()}.
              </div>
            )}
        </section>

        {/* Category Breakdown */}
        <section>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100 mb-4">
            Detalhamento por categoria
          </h2>
          <CategoryBreakdownChart
            items={breakdown?.items ?? []}
            totalExpenses={breakdown?.total_expenses ?? 0}
            categories={userCategories}
            loading={loading}
          />
        </section>

        {/* Reports 2.0 — Accessible Deep Analytics & AI Executive Summary */}
        <ReportsAnalyticsPro token={token} year={year} month={month} />

        {/* EPIC-009: Central de #Tags & Projetos */}
        <TagsProjectsCenter token={token} />
      </div>
    </div>
  )
}
