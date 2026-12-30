'use client'

import React, { useMemo, useState } from 'react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useAppearance } from '@/app/_theme/provider'
import { PAYMENT_METHOD_LABELS } from '@/components/dashboard/FilterBar'
import type { AnnualMonthPoint, ChartCategoryMeta } from '@/components/dashboard/Charts'
import {
  EmptyAnalyticsIllustration,
  LiquidityMoodIllustration,
} from '@/components/dashboard/DashboardIllustrations'
import type {
  CommittedSummary,
  InstallmentProjectionPayload,
  MonthSummaryLike,
  UnifiedBankSummary,
} from '@/lib/dashboard/unifiedMetrics'

interface TransactionLike {
  id: string
  amount: number
  type: 'income' | 'expense' | 'transfer' | 'investment' | 'refund'
  transaction_date: string
  category_id?: string
  category_name?: string
  category_color?: string | null
  category_icon?: string | null
}

export interface DashboardChartsShowcaseProps {
  bankSummary: UnifiedBankSummary
  committedSummary: CommittedSummary
  monthSummary?: MonthSummaryLike | null
  transactions: TransactionLike[]
  annualMonths: AnnualMonthPoint[]
  categories: ChartCategoryMeta[]
  installmentProjection?: InstallmentProjectionPayload | null
  selectedMonth: string
  monthLabel: string
  loading?: boolean
  activeCategory?: string | null
  activePaymentMethod?: string
  onSelectCategory?: (categoryName: string | null) => void
  onSelectPaymentMethod?: (method: string) => void
  onSelectMonth?: (ym: string) => void
}

function formatBRL(v: number): string {
  return new Intl.NumberFormat('pt-BR', {
    style: 'currency',
    currency: 'BRL',
  }).format(v || 0)
}

function formatCompactBRL(v: number): string {
  if (Math.abs(v) >= 1000) {
    return `R$ ${(v / 1000).toFixed(1).replace('.', ',')}k`
  }
  return `R$ ${Math.round(v)}`
}

function GlassTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean
  payload?: Array<{ name?: string; value?: number; color?: string }>
  label?: string
}) {
  if (!active || !payload || payload.length === 0) return null
  return (
    <div className="glass-modal p-3 text-xs space-y-1 shadow-xl">
      {label && <p className="font-bold text-slate-900 dark:text-slate-100">{label}</p>}
      {payload.map((entry, idx) => (
        <p
          key={idx}
          style={{ color: entry.color || '#0071E3' }}
          className="font-semibold tabular-nums money-value"
        >
          {entry.name}: {formatBRL(Number(entry.value || 0))}
        </p>
      ))}
    </div>
  )
}

function SemiCircleGauge({
  pct,
  status,
}: {
  pct: number
  status: CommittedSummary['healthStatus']
}) {
  const clamped = Math.max(0, Math.min(100, pct))
  const radius = 58
  const circumference = Math.PI * radius
  const dashOffset = circumference - (clamped / 100) * circumference
  const strokeColor =
    status === 'healthy' ? '#10B981' : status === 'tight' ? '#F59E0B' : '#F43F5E'

  return (
    <div className="relative w-[156px] h-[94px] flex items-end justify-center shrink-0">
      <svg viewBox="0 0 144 84" className="w-full h-full overflow-visible" aria-hidden="true">
        <path
          d="M 14 72 A 58 58 0 0 1 130 72"
          fill="none"
          stroke="currentColor"
          className="text-slate-200/80 dark:text-white/10"
          strokeWidth="12"
          strokeLinecap="round"
        />
        <path
          d="M 14 72 A 58 58 0 0 1 130 72"
          fill="none"
          stroke={strokeColor}
          strokeWidth="12"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          style={{ transition: 'stroke-dashoffset 600ms cubic-bezier(0.22, 1, 0.36, 1)' }}
        />
      </svg>
      <div className="absolute bottom-1 flex flex-col items-center text-center">
        <span className="text-2xl font-extrabold tabular-nums text-slate-900 dark:text-white leading-none">
          {pct}%
        </span>
        <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mt-1">
          comprometido
        </span>
      </div>
    </div>
  )
}

export function DashboardChartsShowcase({
  bankSummary,
  committedSummary,
  monthSummary,
  transactions,
  annualMonths,
  categories,
  installmentProjection,
  selectedMonth,
  monthLabel,
  loading = false,
  activeCategory,
  activePaymentMethod,
  onSelectCategory,
  onSelectPaymentMethod,
  onSelectMonth,
}: DashboardChartsShowcaseProps) {
  const { chartPalette } = useAppearance()
  const [allocationTab, setAllocationTab] = useState<'banks' | 'methods'>('banks')

  const catMetaByName = useMemo(() => {
    const map: Record<string, ChartCategoryMeta> = {}
    for (const c of categories) {
      map[c.name.toLowerCase()] = c
    }
    return map
  }, [categories])

  const annualSeries = useMemo(() => {
    if (annualMonths && annualMonths.length > 0) {
      return annualMonths.map((m) => ({
        month: m.short_label,
        ym: m.ym,
        Receitas: Math.max(0, Number(m.income) || 0),
        Despesas: Math.abs(Number(m.expenses) || 0),
      }))
    }
    return []
  }, [annualMonths])

  const categoryBreakdown = useMemo(() => {
    const totals: Record<string, { value: number; color?: string; icon?: string }> = {}
    transactions
      .filter((tx) => tx.type === 'expense')
      .forEach((tx) => {
        const name = tx.category_name || 'Sem categoria'
        const meta = catMetaByName[name.toLowerCase()]
        if (!totals[name]) {
          totals[name] = {
            value: 0,
            color: tx.category_color || meta?.color,
            icon: tx.category_icon || meta?.icon,
          }
        }
        totals[name].value += Math.abs(Number(tx.amount) || 0)
      })

    const sorted = Object.entries(totals)
      .filter(([, e]) => e.value > 0)
      .sort((a, b) => b[1].value - a[1].value)

    const grandTotal = sorted.reduce((s, [, e]) => s + e.value, 0) || 1
    return sorted.map(([name, entry], idx) => ({
      name,
      value: Math.round(entry.value * 100) / 100,
      pct: Math.round((entry.value / grandTotal) * 1000) / 10,
      color: entry.color || chartPalette[idx % chartPalette.length],
      icon: entry.icon || '🏷️',
    }))
  }, [transactions, catMetaByName, chartPalette])

  const totalCategoryExpenses = useMemo(
    () => categoryBreakdown.reduce((s, c) => s + c.value, 0),
    [categoryBreakdown]
  )

  const bankChartData = useMemo(
    () =>
      bankSummary.bankAccounts
        .filter((b) => b.balance !== 0)
        .slice(0, 6)
        .map((b) => ({
          name: b.name.length > 18 ? `${b.name.slice(0, 17)}…` : b.name,
          fullName: b.name,
          Valor: b.balance,
          color: b.color,
        })),
    [bankSummary.bankAccounts]
  )

  const paymentMethodChartData = useMemo(() => {
    const rows = monthSummary?.by_payment_method || []
    return rows
      .filter((r) => Number(r.total) > 0)
      .sort((a, b) => Number(b.total) - Number(a.total))
      .slice(0, 6)
      .map((r, idx) => ({
        method: r.payment_method,
        name: PAYMENT_METHOD_LABELS[r.payment_method] || r.payment_method,
        Valor: Math.round(Number(r.total) * 100) / 100,
        color: chartPalette[idx % chartPalette.length],
      }))
  }, [monthSummary, chartPalette])

  const installmentWaveData = useMemo(
    () =>
      (installmentProjection?.months || []).map((m) => ({
        month: m.label,
        ym: m.month,
        'Na fatura': Math.round(Number(m.recorded_total) * 100) / 100,
        Projetado: Math.round(Number(m.projected_total) * 100) / 100,
      })),
    [installmentProjection]
  )

  if (loading) {
    return (
      <div className="space-y-6" aria-busy="true">
        <div className="glass-card h-44 animate-pulse" />
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="glass-card h-80 animate-pulse" />
          <div className="glass-card h-80 animate-pulse" />
        </div>
      </div>
    )
  }

  const totalIncome = Number(monthSummary?.total_income || 0)
  const totalExpenses = Number(monthSummary?.total_expenses || 0)
  const maxComparison = Math.max(
    Math.abs(bankSummary.totalBankCash),
    committedSummary.totalCommitted,
    totalIncome,
    totalExpenses,
    1
  )

  const comparisonRows = [
    {
      label: 'Dinheiro no Banco',
      value: bankSummary.totalBankCash,
      color: 'from-emerald-500 to-teal-400',
    },
    {
      label: 'Comprometido no Mês',
      value: committedSummary.totalCommitted,
      color: 'from-rose-500 to-amber-500',
    },
    {
      label: `Entradas (${monthLabel})`,
      value: totalIncome,
      color: 'from-sky-500 to-blue-500',
    },
    {
      label: `Saídas (${monthLabel})`,
      value: totalExpenses,
      color: 'from-violet-500 to-indigo-500',
    },
  ]

  return (
    <div className="space-y-6" data-testid="dashboard-charts-showcase">
      {/* ─── CARD A: PANORAMA DE LIQUIDEZ (GAUGE + ILLUSTRATION + BARS) ─── */}
      <div className="glass-card p-6">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
          <div className="lg:col-span-5 flex items-center gap-4 flex-wrap sm:flex-nowrap">
            <SemiCircleGauge
              pct={committedSummary.committedRatioPct}
              status={committedSummary.healthStatus}
            />
            <div className="space-y-1.5 min-w-0">
              <div className="flex items-center gap-2">
                <h3 className="text-base font-bold text-slate-900 dark:text-white">
                  Panorama de Liquidez
                </h3>
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                {committedSummary.healthStatus === 'healthy'
                  ? 'Seu saldo unificado nos bancos cobre com folga os compromissos deste mês.'
                  : committedSummary.healthStatus === 'tight'
                    ? 'A maior parte do saldo nos bancos já está comprometida neste mês.'
                    : 'Os compromissos do mês superam o saldo atual em conta. Acompanhe suas entradas.'}
              </p>
              <div className="hidden sm:block pt-1">
                <LiquidityMoodIllustration
                  status={committedSummary.healthStatus}
                  className="w-24 h-16"
                />
              </div>
            </div>
          </div>

          <div className="lg:col-span-7 space-y-3">
            {comparisonRows.map((row) => {
              const widthPct = Math.max(
                row.value !== 0 ? 4 : 0,
                Math.min(100, Math.round((Math.abs(row.value) / maxComparison) * 100))
              )
              return (
                <div key={row.label} className="space-y-1">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-semibold text-slate-700 dark:text-slate-200">
                      {row.label}
                    </span>
                    <span className="font-bold tabular-nums text-slate-900 dark:text-white money-value">
                      {formatBRL(row.value)}
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-200/70 dark:bg-white/10 overflow-hidden">
                    <div
                      className={`h-full rounded-full bg-gradient-to-r ${row.color} transition-all duration-500`}
                      style={{ width: `${widthPct}%` }}
                    />
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>

      {/* ─── ROW 2: FLUXO ANUAL (GRADIENT AREA) + DONUT POR CATEGORIA ─── */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Card B: Gradient Area Chart (12 months) */}
        <div className="glass-card p-6">
          <div className="flex items-center justify-between gap-2 mb-4">
            <div>
              <h3 className="text-base font-bold text-slate-900 dark:text-white">
                Fluxo Anual · Receitas vs. Despesas
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Clique em um mês no gráfico para navegar
              </p>
            </div>
            <span className="text-[11px] font-semibold px-2.5 py-1 rounded-full bg-white/60 dark:bg-white/10 text-slate-700 dark:text-slate-200">
              {selectedMonth.slice(0, 4)}
            </span>
          </div>

          {annualSeries.length === 0 ? (
            <div className="h-[260px] flex flex-col items-center justify-center gap-2 text-center">
              <EmptyAnalyticsIllustration />
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Sem histórico anual suficiente ainda.
              </p>
            </div>
          ) : (
            <ResponsiveContainer width="100%" height={260} minWidth={0}>
              <AreaChart
                data={annualSeries}
                onClick={(state) => {
                  const ym = (state as { activePayload?: Array<{ payload?: { ym?: string } }> })
                    ?.activePayload?.[0]?.payload?.ym
                  if (ym && onSelectMonth) onSelectMonth(ym)
                }}
              >
                <defs>
                  <linearGradient id="monyAreaIncome" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10B981" stopOpacity={0.38} />
                    <stop offset="95%" stopColor="#10B981" stopOpacity={0.02} />
                  </linearGradient>
                  <linearGradient id="monyAreaExpense" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#F43F5E" stopOpacity={0.36} />
                    <stop offset="95%" stopColor="#F43F5E" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" vertical={false} />
                <XAxis dataKey="month" stroke="#64748b" tick={{ fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis
                  stroke="#64748b"
                  tick={{ fontSize: 11 }}
                  tickFormatter={formatCompactBRL}
                  axisLine={false}
                  tickLine={false}
                  width={62}
                />
                <Tooltip content={<GlassTooltip />} />
                <Area
                  type="monotone"
                  dataKey="Receitas"
                  stroke="#10B981"
                  strokeWidth={2.5}
                  fill="url(#monyAreaIncome)"
                  activeDot={{ r: 5 }}
                />
                <Area
                  type="monotone"
                  dataKey="Despesas"
                  stroke="#F43F5E"
                  strokeWidth={2.5}
                  fill="url(#monyAreaExpense)"
                  activeDot={{ r: 5 }}
                />
              </AreaChart>
            </ResponsiveContainer>
          )}
        </div>

        {/* Card C: Interactive Donut + Category Ranking */}
        <div className="glass-card p-6">
          <div className="flex items-center justify-between gap-2 mb-4">
            <div>
              <h3 className="text-base font-bold text-slate-900 dark:text-white">
                Para onde vai o seu dinheiro
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {onSelectCategory ? 'Clique numa categoria para filtrar lançamentos' : monthLabel}
              </p>
            </div>
            {activeCategory && onSelectCategory && (
              <button
                type="button"
                onClick={() => onSelectCategory(null)}
                className="text-[11px] font-semibold px-2.5 py-1 rounded-full bg-blue-500/15 text-blue-700 dark:text-blue-300"
              >
                Limpar: {activeCategory} ×
              </button>
            )}
          </div>

          {categoryBreakdown.length === 0 ? (
            <div className="h-[260px] flex flex-col items-center justify-center gap-2 text-center">
              <EmptyAnalyticsIllustration />
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Nenhuma despesa registrada em {monthLabel}.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-center">
              <div className="relative h-[230px]">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <PieChart>
                    <Pie
                      data={categoryBreakdown}
                      cx="50%"
                      cy="50%"
                      innerRadius={58}
                      outerRadius={90}
                      paddingAngle={2.5}
                      dataKey="value"
                      onClick={(entry) => {
                        if (!onSelectCategory || !entry?.name) return
                        onSelectCategory(activeCategory === entry.name ? null : entry.name)
                      }}
                      className={onSelectCategory ? 'cursor-pointer' : undefined}
                    >
                      {categoryBreakdown.map((entry, idx) => (
                        <Cell
                          key={`cat-${idx}`}
                          fill={entry.color}
                          opacity={activeCategory && activeCategory !== entry.name ? 0.35 : 1}
                          stroke="rgba(255,255,255,0.7)"
                          strokeWidth={1.5}
                        />
                      ))}
                    </Pie>
                    <Tooltip content={<GlassTooltip />} />
                  </PieChart>
                </ResponsiveContainer>
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center px-4">
                  <span className="text-[10px] uppercase tracking-wider font-semibold text-slate-500 dark:text-slate-400">
                    Despesas
                  </span>
                  <span className="text-sm font-extrabold tabular-nums text-slate-900 dark:text-white money-value">
                    {formatBRL(totalCategoryExpenses)}
                  </span>
                </div>
              </div>

              <div className="space-y-1.5 max-h-[230px] overflow-y-auto pr-1">
                {categoryBreakdown.map((cat) => {
                  const isSelected = activeCategory?.toLowerCase() === cat.name.toLowerCase()
                  return (
                    <button
                      key={cat.name}
                      type="button"
                      onClick={() => onSelectCategory?.(isSelected ? null : cat.name)}
                      className={`w-full text-left px-2.5 py-1.5 rounded-xl border transition ${
                        isSelected
                          ? 'bg-white/80 dark:bg-white/15 border-blue-400 shadow-sm'
                          : 'border-transparent hover:bg-white/55 dark:hover:bg-white/5'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="inline-flex items-center gap-1.5 font-semibold text-slate-800 dark:text-slate-100 truncate">
                          <span
                            className="w-2.5 h-2.5 rounded-full shrink-0"
                            style={{ backgroundColor: cat.color }}
                          />
                          <span aria-hidden="true">{cat.icon}</span>
                          <span className="truncate">{cat.name}</span>
                        </span>
                        <span className="font-bold tabular-nums whitespace-nowrap text-slate-900 dark:text-white money-value">
                          {formatBRL(cat.value)}
                        </span>
                      </div>
                      <div className="mt-1 flex items-center gap-2">
                        <div className="flex-1 h-1.5 rounded-full bg-slate-200/70 dark:bg-white/10 overflow-hidden">
                          <div
                            className="h-full rounded-full transition-all duration-500"
                            style={{
                              width: `${Math.min(100, cat.pct)}%`,
                              backgroundColor: cat.color,
                            }}
                          />
                        </div>
                        <span className="text-[10px] tabular-nums text-slate-500 dark:text-slate-400 w-9 text-right">
                          {cat.pct.toFixed(1).replace('.', ',')}%
                        </span>
                      </div>
                    </button>
                  )
                })}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* ─── ROW 3: SALDOS POR BANCO / MEIOS DE PAGAMENTO + ONDA DE PARCELAS ─── */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Card D: Tabbed Horizontal Bar Chart */}
        <div className="glass-card p-6">
          <div className="flex items-center justify-between gap-2 flex-wrap mb-4">
            <h3 className="text-base font-bold text-slate-900 dark:text-white">
              {allocationTab === 'banks' ? 'Saldos por Banco' : 'Gastos por Meio de Pagamento'}
            </h3>
            <div
              className="inline-flex p-0.5 rounded-xl bg-white/55 dark:bg-white/10 border border-white/65 dark:border-white/15 text-xs"
              role="tablist"
            >
              <button
                type="button"
                role="tab"
                aria-selected={allocationTab === 'banks'}
                onClick={() => setAllocationTab('banks')}
                className={`px-2.5 py-1 rounded-lg font-semibold transition ${
                  allocationTab === 'banks'
                    ? 'liquid-nav-active'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                Por Banco
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={allocationTab === 'methods'}
                onClick={() => setAllocationTab('methods')}
                className={`px-2.5 py-1 rounded-lg font-semibold transition ${
                  allocationTab === 'methods'
                    ? 'liquid-nav-active'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                Meios de Pagamento
              </button>
            </div>
          </div>

          {allocationTab === 'banks' ? (
            bankChartData.length === 0 ? (
              <div className="h-[230px] flex flex-col items-center justify-center gap-2 text-center">
                <EmptyAnalyticsIllustration />
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Conecte seus bancos via Open Finance para ver a distribuição de saldos.
                </p>
              </div>
            ) : (
              <ResponsiveContainer width="100%" height={230} minWidth={0}>
                <BarChart data={bankChartData} layout="vertical" margin={{ left: 8, right: 16 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" horizontal={false} />
                  <XAxis
                    type="number"
                    stroke="#64748b"
                    tick={{ fontSize: 11 }}
                    tickFormatter={formatCompactBRL}
                    axisLine={false}
                    tickLine={false}
                  />
                  <YAxis
                    type="category"
                    dataKey="name"
                    stroke="#64748b"
                    tick={{ fontSize: 11 }}
                    width={116}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip content={<GlassTooltip />} />
                  <Bar dataKey="Valor" radius={[0, 8, 8, 0]} barSize={22}>
                    {bankChartData.map((entry, idx) => (
                      <Cell key={`bank-${idx}`} fill={entry.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )
          ) : paymentMethodChartData.length === 0 ? (
            <div className="h-[230px] flex flex-col items-center justify-center gap-2 text-center">
              <EmptyAnalyticsIllustration />
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Sem gastos por meio de pagamento em {monthLabel}.
              </p>
            </div>
          ) : (
            <ResponsiveContainer width="100%" height={230} minWidth={0}>
              <BarChart
                data={paymentMethodChartData}
                layout="vertical"
                margin={{ left: 8, right: 16 }}
                onClick={(state) => {
                  const method = (
                    state as { activePayload?: Array<{ payload?: { method?: string } }> }
                  )?.activePayload?.[0]?.payload?.method
                  if (method && onSelectPaymentMethod) {
                    onSelectPaymentMethod(activePaymentMethod === method ? 'all' : method)
                  }
                }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" horizontal={false} />
                <XAxis
                  type="number"
                  stroke="#64748b"
                  tick={{ fontSize: 11 }}
                  tickFormatter={formatCompactBRL}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  type="category"
                  dataKey="name"
                  stroke="#64748b"
                  tick={{ fontSize: 11 }}
                  width={116}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip content={<GlassTooltip />} />
                <Bar dataKey="Valor" radius={[0, 8, 8, 0]} barSize={22} className="cursor-pointer">
                  {paymentMethodChartData.map((entry, idx) => (
                    <Cell
                      key={`pm-${idx}`}
                      fill={entry.color}
                      opacity={
                        activePaymentMethod &&
                        activePaymentMethod !== 'all' &&
                        activePaymentMethod !== entry.method
                          ? 0.35
                          : 1
                      }
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          )}
        </div>

        {/* Card E: 6-Month Installment Commitment Wave */}
        <div className="glass-card p-6">
          <div className="flex items-center justify-between gap-2 mb-4">
            <div>
              <h3 className="text-base font-bold text-slate-900 dark:text-white">
                Onda de Parcelas (6 meses)
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Comprometimento futuro já contratado no cartão
              </p>
            </div>
            {installmentProjection && installmentProjection.total_future_committed > 0 && (
              <span className="text-xs font-bold px-2.5 py-1 rounded-full bg-purple-500/15 text-purple-700 dark:text-purple-300 money-value">
                {formatBRL(installmentProjection.total_future_committed)}
              </span>
            )}
          </div>

          {installmentWaveData.length === 0 ? (
            <div className="h-[230px] flex flex-col items-center justify-center gap-2 text-center">
              <EmptyAnalyticsIllustration />
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Nenhuma compra parcelada projetada nos próximos 6 meses.
              </p>
            </div>
          ) : (
            <ResponsiveContainer width="100%" height={230} minWidth={0}>
              <BarChart
                data={installmentWaveData}
                onClick={(state) => {
                  const ym = (state as { activePayload?: Array<{ payload?: { ym?: string } }> })
                    ?.activePayload?.[0]?.payload?.ym
                  if (ym && onSelectMonth) onSelectMonth(ym)
                }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" vertical={false} />
                <XAxis dataKey="month" stroke="#64748b" tick={{ fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis
                  stroke="#64748b"
                  tick={{ fontSize: 11 }}
                  tickFormatter={formatCompactBRL}
                  axisLine={false}
                  tickLine={false}
                  width={62}
                />
                <Tooltip content={<GlassTooltip />} />
                <Bar dataKey="Na fatura" stackId="a" fill="#0071E3" radius={[0, 0, 4, 4]} />
                <Bar dataKey="Projetado" stackId="a" fill="#A855F7" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          )}
        </div>
      </div>
    </div>
  )
}
