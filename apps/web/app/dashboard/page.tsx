'use client'

import React, { useCallback, useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import {
  ArrowUp,
  Calendar,
  ChevronLeft,
  ChevronRight,
  CreditCard,
  FileSpreadsheet,
  Landmark,
  LayoutGrid,
  Plus,
  Share2,
  SlidersHorizontal,
  Wallet,
  X,
} from 'lucide-react'
import { PrivateRoute } from '@/components/auth/PrivateRoute'
import { SummaryCards } from '@/components/dashboard/SummaryCards'
import { EditableSpreadsheetTable } from '@/components/transactions/EditableSpreadsheetTable'
import { FilterBar, PAYMENT_METHOD_LABELS } from '@/components/dashboard/FilterBar'
import { Charts, type AnnualMonthPoint } from '@/components/dashboard/Charts'
import { TransactionModal } from '@/components/dashboard/TransactionModal'
import { StatementImportModal } from '@/components/transactions/StatementImportModal'
import { VoiceQuickEntryButton } from '@/components/transactions/VoiceQuickEntryButton'
import { UniversalEditTransactionModal } from '@/components/transactions/UniversalEditTransactionModal'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { dispatchToast } from '@/components/ui/ToastProvider'
import { BulkActions } from '@/components/dashboard/BulkActions'
import { InstallmentForecast } from '@/components/dashboard/InstallmentForecast'
import { Next7DaysWidget } from '@/components/dashboard/Next7DaysWidget'
import { SetupChecklist } from '@/components/dashboard/SetupChecklist'
import { OnboardingChecklist } from '@/components/dashboard/OnboardingChecklist'
import { useTransactions, type FilterState, type Transaction } from '@/hooks/useTransactions'
import { useFilter } from '@/hooks/useFilter'
import { useCategories } from '@/hooks/useCategories'
import { useBudgets } from '@/hooks/useBudgets'
import { exportToCSV, exportToJSON, exportToHTML } from '@/utils/export'
import { useAuth } from '@/stores/auth/useAuth'
import { MobileHome } from '@/components/mobile/MobileHome'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface Account {
  id: string
  name: string
  balance?: number
}

interface MonthSummaryData {
  month: string
  previous_month: string
  total_income: number
  total_expenses: number
  total_refunds: number
  net: number
  transaction_count: number
  previous_month_income: number
  previous_month_expenses: number
  previous_month_count: number
  installment_expenses: number
  installment_count: number
  by_payment_method: Array<{ payment_method: string; total: number; count: number }>
}

const PT_MONTHS = [
  'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
  'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro',
]

const PT_MONTHS_SHORT = [
  'Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun',
  'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez',
]

function getCurrentYearMonth(): string {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

function shiftYearMonth(ym: string, delta: number): string {
  const [y, m] = ym.split('-').map(Number)
  const total = y * 12 + (m - 1) + delta
  const ny = Math.floor(total / 12)
  const nm = (total % 12) + 1
  return `${ny}-${String(nm).padStart(2, '0')}`
}

function formatYearMonthLabel(ym: string): string {
  const [y, m] = ym.split('-').map(Number)
  return `${PT_MONTHS[(m || 1) - 1] || ''} ${y}`
}

function formatBRL(v: number): string {
  return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(v)
}

export default function DashboardPage() {
  return (
    <PrivateRoute>
      <DashboardContent />
    </PrivateRoute>
  )
}

function DashboardContent() {
  const auth = useAuth()
  const { user } = auth
  const accessToken = auth.tokens?.access_token
  const {
    transactions,
    loading,
    fetchTransactions,
    deleteTransaction,
    reconcileTransaction,
    updateTransaction,
    createTransaction,
    bulkCategorize,
  } = useTransactions(accessToken)
  const { filters, updateMultipleFilters } = useFilter()
  const { categories, updateCategory, fetchCategories } = useCategories(accessToken)
  const { budgets } = useBudgets(accessToken)

  // Billing / competency month switcher (defaults to current month; can toggle to "all months")
  const [selectedMonth, setSelectedMonth] = useState<string>(() => getCurrentYearMonth())
  const [allMonthsMode, setAllMonthsMode] = useState(false)
  const [monthSummary, setMonthSummary] = useState<MonthSummaryData | null>(null)
  const [annualMonths, setAnnualMonths] = useState<AnnualMonthPoint[]>([])
  const [refreshKey, setRefreshKey] = useState(0)
  const [chartCategoryFilter, setChartCategoryFilter] = useState<string | null>(null)
  const [advancedFiltersOpen, setAdvancedFiltersOpen] = useState(false)
  const spreadsheetRef = useRef<HTMLElement | null>(null)

  const [accounts, setAccounts] = useState<Account[]>([])
  const [accountsLoading, setAccountsLoading] = useState(false)
  const [isModalOpen, setIsModalOpen] = useState(false)
  const [selectedTransaction, setSelectedTransaction] = useState<Transaction | undefined>()
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [isBulkLoading, setIsBulkLoading] = useState(false)
  const [bulkCatModalOpen, setBulkCatModalOpen] = useState(false)
  const [bulkMonthModalOpen, setBulkMonthModalOpen] = useState(false)
  const [bulkMonthValue, setBulkMonthValue] = useState(() => getCurrentYearMonth())
  const [confirmState, setConfirmState] = useState<{ mode: 'single' | 'bulk'; id?: string } | null>(null)
  const [showScrollTop, setShowScrollTop] = useState(false)
  const [widgetMenuOpen, setWidgetMenuOpen] = useState(false)
  const [importModalOpen, setImportModalOpen] = useState(false)
  const [visibleWidgets, setVisibleWidgets] = useState({
    summary: true,
    next7d: true,
    installments: true,
    charts: true,
  })

  // Load saved widget visibility & ?month=YYYY-MM deep link (from Ctrl+K)
  useEffect(() => {
    try {
      const saved = localStorage.getItem('mony_dashboard_widgets_v1')
      if (saved) setVisibleWidgets((prev) => ({ ...prev, ...JSON.parse(saved) }))
      const params = new URLSearchParams(window.location.search)
      const qMonth = params.get('month')
      if (qMonth && /^\d{4}-\d{2}$/.test(qMonth)) {
        setSelectedMonth(qMonth)
        setAllMonthsMode(false)
      }
    } catch {
      // ignore
    }
  }, [])

  const toggleWidget = (key: keyof typeof visibleWidgets) => {
    setVisibleWidgets((prev) => {
      const next = { ...prev, [key]: !prev[key] }
      try {
        localStorage.setItem('mony_dashboard_widgets_v1', JSON.stringify(next))
      } catch {
        // ignore
      }
      return next
    })
  }

  // Greeting based on local hour
  const greeting = (() => {
    const h = new Date().getHours()
    if (h < 12) return 'Bom dia'
    if (h < 18) return 'Boa tarde'
    return 'Boa noite'
  })()

  // Dynamic browser tab title
  useEffect(() => {
    document.title = `Mony · ${allMonthsMode ? 'Todos os meses' : formatYearMonthLabel(selectedMonth)}`
  }, [selectedMonth, allMonthsMode])

  // Keyboard shortcuts: 'N' -> New Transaction, Alt+ArrowLeft/Right -> Prev/Next Month
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) {
        return
      }
      if (e.altKey && !e.ctrlKey && !e.metaKey && e.key === 'ArrowLeft') {
        e.preventDefault()
        setAllMonthsMode(false)
        setSelectedMonth((curr) => shiftYearMonth(curr, -1))
        return
      }
      if (e.altKey && !e.ctrlKey && !e.metaKey && e.key === 'ArrowRight') {
        e.preventDefault()
        setAllMonthsMode(false)
        setSelectedMonth((curr) => shiftYearMonth(curr, 1))
        return
      }
      if (!e.ctrlKey && !e.metaKey && !e.altKey && e.key.toLowerCase() === 'n') {
        e.preventDefault()
        setSelectedTransaction(undefined)
        setIsModalOpen(true)
      }
    }
    const onScroll = () => setShowScrollTop(window.scrollY > 450)
    window.addEventListener('keydown', onKey)
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('scroll', onScroll)
    }
  }, [])
  const [bulkCategoryId, setBulkCategoryId] = useState('')

  const fetchAccounts = useCallback(async () => {
    if (!accessToken) return
    setAccountsLoading(true)
    try {
      const response = await fetch(`${API_URL}/accounts`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      })
      if (response.ok) {
        const data = await response.json()
        setAccounts(Array.isArray(data) ? data : data.items || [])
      }
    } catch (error) {
      console.error('Failed to fetch accounts:', error)
    } finally {
      setAccountsLoading(false)
    }
  }, [accessToken])

  const fetchMonthSummary = useCallback(async () => {
    if (!accessToken) return
    try {
      const params = new URLSearchParams({ month: selectedMonth })
      if (filters.accountId) params.set('account_id', filters.accountId)
      const res = await fetch(`${API_URL}/transactions/summary/month?${params.toString()}`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      })
      if (res.ok) {
        setMonthSummary(await res.json())
      }
    } catch {
      // Fallback to client-side calculation below
    }
  }, [accessToken, selectedMonth, filters.accountId])

  const activeYearForApi = Number(selectedMonth.split('-')[0]) || new Date().getFullYear()

  const fetchAnnualSeries = useCallback(async () => {
    if (!accessToken) return
    try {
      const res = await fetch(`${API_URL}/reports/cashflow?year=${activeYearForApi}`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      })
      if (res.ok) {
        const body = await res.json()
        if (Array.isArray(body?.months)) {
          setAnnualMonths(
            body.months.map((m: { ym: string; short_label: string; income: number; expenses: number }) => ({
              ym: m.ym,
              short_label: m.short_label,
              income: Number(m.income) || 0,
              expenses: Number(m.expenses) || 0,
            }))
          )
        }
      }
    } catch {
      // silent fallback to client-side transactions
    }
  }, [accessToken, activeYearForApi])

  useEffect(() => {
    fetchAccounts()
  }, [fetchAccounts])

  useEffect(() => {
    fetchMonthSummary()
  }, [fetchMonthSummary, refreshKey])

  useEffect(() => {
    fetchAnnualSeries()
  }, [fetchAnnualSeries, refreshKey])

  const buildApiFilters = useCallback((): FilterState => {
    const useMonth = !allMonthsMode && !filters.startDate && !filters.endDate
    return {
      accountId: filters.accountId,
      type: filters.type !== 'all' ? (filters.type as 'income' | 'expense') : undefined,
      paymentMethod:
        filters.paymentMethod && filters.paymentMethod !== 'all'
          ? filters.paymentMethod
          : undefined,
      statementMonth: useMonth ? selectedMonth : undefined,
      startDate: filters.startDate,
      endDate: filters.endDate,
      search: filters.search,
      isReconciled:
        filters.isReconciled !== 'all'
          ? (filters.isReconciled as 'reconciled' | 'pending')
          : undefined,
    }
  }, [filters, selectedMonth, allMonthsMode])

  useEffect(() => {
    fetchTransactions(buildApiFilters(), 0, 1000)
  }, [filters, selectedMonth, allMonthsMode, fetchTransactions, buildApiFilters])

  // Auto-refresh when transactions are imported via Mony IA Drawer
  useEffect(() => {
    const onImported = () => {
      fetchTransactions(buildApiFilters(), 0, 1000)
      fetchAccounts()
      setRefreshKey((k) => k + 1)
    }
    window.addEventListener('mony:transactions-updated', onImported)
    return () => window.removeEventListener('mony:transactions-updated', onImported)
  }, [fetchTransactions, fetchAccounts, buildApiFilters])

  // Summary metrics: prefer exact server-side month summary (handles >20 paginated items!)
  const fallbackSpent = transactions
    .filter((t) => t.type === 'expense')
    .reduce((sum, t) => sum + Number(t.amount), 0)
  const fallbackIncome = transactions
    .filter((t) => t.type === 'income')
    .reduce((sum, t) => sum + Number(t.amount), 0)

  const totalSpent = monthSummary ? monthSummary.total_expenses : fallbackSpent
  const totalIncome = monthSummary ? monthSummary.total_income : fallbackIncome
  const currentBalance = accounts.reduce((sum, account) => sum + Number(account.balance || 0), 0)

  // Real budget progress computed from /budgets API
  const budgetsExceeded = budgets.filter((b) => b.alert_level === 'exceeded').length
  const budgetProgress =
    budgets.length > 0
      ? Math.round(
          budgets.reduce((sum, b) => sum + Math.min(100, Number(b.percentage || 0)), 0) /
            budgets.length
        )
      : 0

  const handleModalSave = async (data: Partial<Transaction>) => {
    try {
      if (selectedTransaction) {
        await updateTransaction(selectedTransaction.id, data)
      } else {
        await createTransaction(data as Omit<Transaction, 'id' | 'created_at' | 'updated_at'>)
      }
      setIsModalOpen(false)
      setSelectedTransaction(undefined)
      setRefreshKey((k) => k + 1)
      await Promise.all([fetchTransactions(buildApiFilters(), 0, 1000), fetchAccounts()])
    } catch (error) {
      console.error('Failed to save transaction:', error)
      throw error
    }
  }

  const handleBulkDelete = () => {
    if (selectedIds.size === 0) return
    setConfirmState({ mode: 'bulk' })
  }

  const executeConfirmDelete = async () => {
    if (!confirmState) return
    setIsBulkLoading(true)
    try {
      if (confirmState.mode === 'bulk') {
        const count = selectedIds.size
        for (const id of Array.from(selectedIds)) {
          await deleteTransaction(id)
        }
        setSelectedIds(new Set())
        dispatchToast(`${count} transação(ões) excluída(s).`, 'info')
      } else if (confirmState.id) {
        const deletedTx = transactions.find((t) => t.id === confirmState.id)
        await deleteTransaction(confirmState.id)
        if (deletedTx) {
          dispatchToast(`"${deletedTx.description}" excluído.`, 'info', {
            action: {
              label: 'Desfazer',
              onClick: async () => {
                try {
                  await createTransaction({
                    user_id: deletedTx.user_id,
                    account_id: deletedTx.account_id,
                    type: deletedTx.type,
                    amount: Number(deletedTx.amount) || 0.01,
                    currency: deletedTx.currency || 'BRL',
                    description: deletedTx.description,
                    merchant_name: deletedTx.merchant_name,
                    notes: deletedTx.notes,
                    transaction_date: (deletedTx.transaction_date || '').slice(0, 10),
                    statement_month: deletedTx.statement_month,
                    payment_method: deletedTx.payment_method,
                    category_id: deletedTx.category_id,
                    category_name: deletedTx.category_name,
                    is_recurring: deletedTx.is_recurring,
                    is_reconciled: deletedTx.is_reconciled,
                  })
                  setRefreshKey((k) => k + 1)
                  await Promise.all([fetchTransactions(buildApiFilters(), 0, 1000), fetchAccounts()])
                  dispatchToast(`"${deletedTx.description}" restaurado!`, 'success')
                } catch {
                  dispatchToast('Não foi possível desfazer a exclusão.', 'error')
                }
              },
            },
          })
        } else {
          dispatchToast('Transação excluída.', 'info')
        }
      }
      setRefreshKey((k) => k + 1)
      await fetchAccounts()
    } catch (error) {
      console.error('Failed to delete transactions:', error)
      dispatchToast('Não foi possível excluir a transação.', 'error')
    } finally {
      setIsBulkLoading(false)
      setConfirmState(null)
    }
  }

  const handleBulkCategorize = () => {
    if (selectedIds.size === 0) return
    setBulkCategoryId(categories[0]?.id || '')
    setBulkCatModalOpen(true)
  }

  const confirmBulkCategorize = async () => {
    if (!bulkCategoryId || selectedIds.size === 0) return
    setIsBulkLoading(true)
    try {
      await bulkCategorize(Array.from(selectedIds), bulkCategoryId)
      setBulkCatModalOpen(false)
      setSelectedIds(new Set())
      dispatchToast('Categoria atualizada em lote!', 'success')
      await fetchTransactions(buildApiFilters(), 0, 1000)
    } catch (error) {
      console.error('Failed to bulk categorize:', error)
    } finally {
      setIsBulkLoading(false)
    }
  }

  const confirmBulkChangeMonth = async () => {
    if (!bulkMonthValue || selectedIds.size === 0 || !accessToken) return
    setIsBulkLoading(true)
    try {
      const res = await fetch(`${API_URL}/transactions/bulk-update`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          transaction_ids: Array.from(selectedIds),
          statement_month: bulkMonthValue,
        }),
      })
      if (!res.ok) throw new Error('Erro ao mover mês em lote')
      const count = selectedIds.size
      setBulkMonthModalOpen(false)
      setSelectedIds(new Set())
      setRefreshKey((k) => k + 1)
      dispatchToast(`${count} lançamento(s) movido(s) para ${bulkMonthValue}!`, 'success')
      await fetchTransactions(buildApiFilters(), 0, 1000)
    } catch (err) {
      dispatchToast(err instanceof Error ? err.message : 'Erro ao mover mês', 'error')
    } finally {
      setIsBulkLoading(false)
    }
  }

  const handleBulkExport = (format: 'csv' | 'json' | 'html') => {
    if (selectedIds.size === 0) return
    const selectedTransactions = transactions.filter((t) => selectedIds.has(t.id))
    const dateStr = new Date().toISOString().split('T')[0]

    switch (format) {
      case 'csv':
        exportToCSV(selectedTransactions, `transacoes-${dateStr}.csv`)
        break
      case 'json':
        exportToJSON(selectedTransactions, `transacoes-${dateStr}.json`)
        break
      case 'html':
        exportToHTML(selectedTransactions, `relatorio-${dateStr}.html`)
        break
    }
  }

  const handleBulkArchive = async () => {
    if (selectedIds.size === 0) return
    setIsBulkLoading(true)
    try {
      for (const id of Array.from(selectedIds)) {
        await reconcileTransaction(id, true)
      }
      setSelectedIds(new Set())
    } finally {
      setIsBulkLoading(false)
    }
  }

  const handleDelete = (id: string) => {
    setConfirmState({ mode: 'single', id })
  }

  const handleSelectMonth = (ym: string) => {
    setSelectedMonth(ym)
    setAllMonthsMode(false)
  }

  return (
    <div className="min-h-screen">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4 lg:py-8 space-y-4 lg:space-y-8">
        {/* Início mobile enxuto (< lg): saldo/contas, gasto vs teto, sobra,
            vencimentos, pendências e atalhos — mesmos dados do desktop */}
        <MobileHome
          token={accessToken}
          userName={user?.full_name}
          greeting={greeting}
          monthLabel={allMonthsMode ? 'Todos os meses' : formatYearMonthLabel(selectedMonth)}
          onPrevMonth={() => handleSelectMonth(shiftYearMonth(selectedMonth, -1))}
          onNextMonth={() => handleSelectMonth(shiftYearMonth(selectedMonth, 1))}
          accounts={accounts}
          currentBalance={currentBalance}
          totalSpent={totalSpent}
          totalIncome={totalIncome}
          budgets={budgets}
          refreshKey={refreshKey}
        />

        {/* Glass Hero Header (desktop) */}
        <header className="glass-panel hidden lg:flex flex-col gap-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="flex items-center flex-wrap gap-2.5">
                <h1 className="text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white tracking-tight">
                  Dashboard Financeiro
                </h1>
                {totalIncome > 0 && (() => {
                  const netMonth = totalIncome - totalSpent
                  const rate = Math.round((netMonth / totalIncome) * 100)
                  const healthy = rate >= 10
                  const ok = rate >= 0 && rate < 10
                  return (
                    <Link
                      href="/dashboard/insights"
                      title="Ver diagnóstico completo em Insights & Saúde"
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border transition hover:scale-[1.02] ${
                        healthy
                          ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                          : ok
                            ? 'bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/30'
                            : 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30'
                      }`}
                    >
                      <span
                        className={`w-1.5 h-1.5 rounded-full ${
                          healthy ? 'bg-emerald-500' : ok ? 'bg-amber-500' : 'bg-rose-500'
                        }`}
                        aria-hidden="true"
                      />
                      {rate >= 0
                        ? `Economizando ${rate}% da renda`
                        : `Despesas ${Math.abs(rate)}% acima da renda`}
                    </Link>
                  )
                })()}
              </div>
              <p className="text-slate-600 dark:text-slate-300 mt-1">
                {greeting}, {user?.full_name || 'Usuário'} · <kbd className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-white/60 dark:bg-white/10">N</kbd> lançar · <kbd className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-white/60 dark:bg-white/10">Ctrl+I</kbd> Mony IA · <kbd className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-white/60 dark:bg-white/10">Alt+←/→</kbd> mês
              </p>
            </div>
            <div className="flex items-center gap-2.5 flex-wrap">
              <Link
                href="/settings/connections"
                className="liquid-btn liquid-btn-glass inline-flex items-center gap-2 px-3.5 py-2.5 rounded-xl text-sm font-medium"
              >
                <Landmark className="w-4 h-4 text-blue-600 dark:text-blue-400" aria-hidden="true" />
                Open Finance
              </Link>
              <Link
                href="/dashboard/accounts"
                className="liquid-btn liquid-btn-glass inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium"
              >
                <Wallet className="w-4 h-4" aria-hidden="true" />
                Gerenciar Contas
              </Link>
              <VoiceQuickEntryButton
                token={accessToken}
                onCreated={() => {
                  fetchAccounts()
                  fetchMonthSummary()
                }}
              />
              <button
                type="button"
                onClick={() => setImportModalOpen(true)}
                title="Importar extrato bancário CSV ou OFX instantaneamente"
                className="no-print liquid-btn liquid-btn-glass inline-flex items-center gap-1.5 px-3 py-2.5 rounded-xl text-xs font-semibold text-blue-700 dark:text-blue-300"
              >
                <FileSpreadsheet className="w-4 h-4" aria-hidden="true" />
                <span className="hidden xl:inline">CSV/OFX</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  const netMonth = totalIncome - totalSpent
                  const rate = totalIncome > 0 ? Math.round((netMonth / totalIncome) * 100) : 0
                  const catTotals = new Map<string, number>()
                  transactions
                    .filter((t) => t.type === 'expense')
                    .forEach((t) => {
                      const k = t.category_name || 'Outros'
                      catTotals.set(k, (catTotals.get(k) || 0) + (Number(t.amount) || 0))
                    })
                  const top3 = Array.from(catTotals.entries())
                    .sort((a, b) => b[1] - a[1])
                    .slice(0, 3)
                    .map(([k, v], i) => `${['1️⃣', '2️⃣', '3️⃣'][i]} ${k}: ${formatBRL(v)}`)
                    .join('\n')
                  const text = [
                    `📊 *Mony · ${formatYearMonthLabel(selectedMonth)}*`,
                    `💰 Receitas: ${formatBRL(totalIncome)}`,
                    `💸 Despesas: ${formatBRL(totalSpent)}`,
                    `✨ Saldo: ${formatBRL(netMonth)}${totalIncome > 0 ? ` (${rate}% economia)` : ''}`,
                    top3 ? `\n🏷️ *Top Categorias:*\n${top3}` : '',
                  ]
                    .filter(Boolean)
                    .join('\n')
                  navigator.clipboard?.writeText(text).then(() => {
                    dispatchToast('Resumo do mês copiado para WhatsApp!', 'success')
                  }).catch(() => undefined)
                }}
                title="Copiar resumo formatado do mês para WhatsApp"
                className="no-print liquid-btn liquid-btn-glass inline-flex items-center gap-1.5 px-3 py-2.5 rounded-xl text-xs font-semibold text-emerald-700 dark:text-emerald-300"
              >
                <Share2 className="w-4 h-4" aria-hidden="true" />
                <span className="hidden xl:inline">WhatsApp</span>
              </button>
              <div className="relative no-print">
                <button
                  type="button"
                  onClick={() => setWidgetMenuOpen((v) => !v)}
                  className="liquid-btn liquid-btn-glass inline-flex items-center gap-1.5 px-3 py-2.5 rounded-xl text-xs font-semibold"
                  title="Mostrar ou ocultar blocos do Dashboard"
                >
                  <LayoutGrid className="w-4 h-4" aria-hidden="true" />
                  <span className="hidden sm:inline">Organizar</span>
                </button>
                {widgetMenuOpen && (
                  <div className="absolute right-0 mt-2 w-56 glass-modal p-3 space-y-2 z-30 shadow-xl text-xs">
                    <p className="font-bold text-slate-900 dark:text-white px-1">Blocos do Dashboard</p>
                    {(
                      [
                        ['summary', 'Cards de Resumo'],
                        ['next7d', 'Próximos 7 Dias'],
                        ['installments', 'Projeção de Parcelas'],
                        ['charts', 'Análise Financeira (Gráficos)'],
                      ] as const
                    ).map(([k, lbl]) => (
                      <label key={k} className="flex items-center justify-between px-1.5 py-1 rounded-lg hover:bg-white/50 dark:hover:bg-white/10 cursor-pointer">
                        <span className="text-slate-700 dark:text-slate-200">{lbl}</span>
                        <input
                          type="checkbox"
                          checked={visibleWidgets[k]}
                          onChange={() => toggleWidget(k)}
                        />
                      </label>
                    ))}
                  </div>
                )}
              </div>
              <button
                type="button"
                onClick={() => {
                  setSelectedTransaction(undefined)
                  setIsModalOpen(true)
                }}
                className="liquid-btn liquid-btn-primary inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold"
              >
                <Plus className="w-4 h-4" aria-hidden="true" />
                + Nova Transação
              </button>
            </div>
          </div>

          {/* Billing Competency Month Switcher + 12-Month Quick Pills (Cashflow style) */}
          <div className="pt-3 border-t border-white/40 dark:border-white/10 space-y-3">
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
              <div className="flex items-center gap-2 flex-wrap" data-testid="month-switcher">
                <div className="inline-flex items-center gap-1 p-1 rounded-2xl bg-white/55 dark:bg-white/10 border border-white/70 dark:border-white/15">
                  <button
                    type="button"
                    onClick={() => handleSelectMonth(shiftYearMonth(selectedMonth, -1))}
                    aria-label="Mês anterior"
                    className="p-1.5 rounded-xl hover:bg-white/70 dark:hover:bg-white/15 text-slate-700 dark:text-slate-200 transition"
                  >
                    <ChevronLeft className="w-4 h-4" aria-hidden="true" />
                  </button>
                  <span className="inline-flex items-center gap-1.5 px-2.5 text-sm font-semibold text-slate-900 dark:text-white min-w-[148px] justify-center">
                    <Calendar className="w-3.5 h-3.5 opacity-75" aria-hidden="true" />
                    {formatYearMonthLabel(selectedMonth)}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleSelectMonth(shiftYearMonth(selectedMonth, 1))}
                    aria-label="Próximo mês"
                    className="p-1.5 rounded-xl hover:bg-white/70 dark:hover:bg-white/15 text-slate-700 dark:text-slate-200 transition"
                  >
                    <ChevronRight className="w-4 h-4" aria-hidden="true" />
                  </button>
                </div>

                <button
                  type="button"
                  onClick={() => setAllMonthsMode((v) => !v)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition border ${
                    allMonthsMode
                      ? 'liquid-btn-primary border-transparent'
                      : 'bg-white/45 dark:bg-white/5 border-white/60 dark:border-white/15 text-slate-700 dark:text-slate-200 hover:bg-white/70 dark:hover:bg-white/15'
                  }`}
                >
                  {allMonthsMode ? 'Vendo: Todos os meses' : 'Ver todos os meses'}
                </button>

                {selectedMonth !== getCurrentYearMonth() && (
                  <button
                    type="button"
                    onClick={() => handleSelectMonth(getCurrentYearMonth())}
                    className="text-xs font-semibold hover:underline px-1.5"
                    style={{ color: 'var(--accent)' }}
                  >
                    Voltar ao mês atual
                  </button>
                )}
              </div>

              {/* Clickable Payment Method Breakdown Pills */}
              {monthSummary && monthSummary.by_payment_method.length > 0 && (
                <div className="flex items-center gap-1.5 flex-wrap">
                  {monthSummary.by_payment_method.slice(0, 4).map((row) => {
                    const active = filters.paymentMethod === row.payment_method
                    return (
                      <button
                        key={row.payment_method}
                        type="button"
                        onClick={() =>
                          updateMultipleFilters({
                            paymentMethod: active ? 'all' : row.payment_method,
                          })
                        }
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border transition ${
                          active
                            ? 'liquid-nav-active border-white/80 dark:border-white/25'
                            : 'bg-white/50 dark:bg-white/5 border-white/65 dark:border-white/10 text-slate-700 dark:text-slate-200 hover:bg-white/75 dark:hover:bg-white/15'
                        }`}
                      >
                        <CreditCard className="w-3 h-3 opacity-70" aria-hidden="true" />
                        <span>{PAYMENT_METHOD_LABELS[row.payment_method] || row.payment_method}</span>
                        <span className="font-bold">{formatBRL(row.total)}</span>
                      </button>
                    )
                  })}
                </div>
              )}
            </div>

            {/* 12-Month Quick Picker Pills (matching Cashflow) */}
            {(() => {
              const activeYear = Number(selectedMonth.split('-')[0]) || new Date().getFullYear()
              return (
                <div className="flex items-center gap-1.5 flex-wrap" aria-label="Selecionar mês rapidamente">
                  <div className="inline-flex items-center gap-0.5 mr-1 px-1.5 py-0.5 rounded-full bg-white/55 dark:bg-white/10 border border-white/60 dark:border-white/15 text-xs font-bold text-slate-700 dark:text-slate-200">
                    <button
                      type="button"
                      onClick={() => handleSelectMonth(`${activeYear - 1}-${selectedMonth.slice(5, 7)}`)}
                      aria-label="Ano anterior"
                      className="p-0.5 hover:opacity-75"
                    >
                      <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                    <span className="px-1 tabular-nums">{activeYear}</span>
                    <button
                      type="button"
                      onClick={() => handleSelectMonth(`${activeYear + 1}-${selectedMonth.slice(5, 7)}`)}
                      aria-label="Próximo ano"
                      className="p-0.5 hover:opacity-75"
                    >
                      <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                  </div>
                  {PT_MONTHS_SHORT.map((label, idx) => {
                    const ym = `${activeYear}-${String(idx + 1).padStart(2, '0')}`
                    const isActive = !allMonthsMode && selectedMonth === ym
                    const monthPoint = annualMonths.find((m) => m.ym === ym)
                    const hasData = Boolean(monthPoint && (monthPoint.income > 0 || monthPoint.expenses > 0))
                    const isPositive = Boolean(monthPoint && monthPoint.income >= monthPoint.expenses)
                    const monthTooltip = hasData && monthPoint
                      ? `${PT_MONTHS[idx]} ${activeYear} · Entradas: ${formatBRL(monthPoint.income)} · Saídas: ${formatBRL(monthPoint.expenses)} · Saldo: ${formatBRL(monthPoint.income - monthPoint.expenses)}`
                      : `${PT_MONTHS[idx]} ${activeYear}`
                    return (
                      <button
                        key={ym}
                        type="button"
                        title={monthTooltip}
                        onClick={() => handleSelectMonth(ym)}
                        className={`relative px-2.5 py-1 rounded-full text-xs font-semibold transition border inline-flex items-center gap-1 ${
                          isActive
                            ? 'liquid-btn-primary border-transparent shadow-sm'
                            : 'bg-white/45 dark:bg-white/5 border-white/60 dark:border-white/10 text-slate-700 dark:text-slate-300 hover:bg-white/75 dark:hover:bg-white/15'
                        }`}
                      >
                        <span>{label}</span>
                        {hasData && (
                          <span
                            aria-hidden="true"
                            className={`w-1.5 h-1.5 rounded-full ${
                              isActive
                                ? 'bg-white/90'
                                : isPositive
                                  ? 'bg-emerald-500'
                                  : 'bg-rose-500'
                            }`}
                          />
                        )}
                      </button>
                    )
                  })}
                </div>
              )
            })()}
          </div>
        </header>

        {/* Empty Accounts Onboarding Banner */}
        {!accountsLoading && accounts.length === 0 && (
          <div
            role="status"
            className="glass-card p-5 border-amber-400/50 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
          >
            <div>
              <p className="font-semibold text-slate-900 dark:text-white">
                Crie sua primeira conta bancária ou carteira
              </p>
              <p className="text-sm text-slate-600 dark:text-slate-300 mt-0.5">
                Para registrar transações, você precisa ter pelo menos uma conta cadastrada.
              </p>
            </div>
            <Link
              href="/dashboard/accounts"
              className="liquid-btn liquid-btn-primary px-4 py-2 rounded-xl text-sm font-semibold shrink-0 text-center"
            >
              Criar Conta Agora
            </Link>
          </div>
        )}

        <div className="hidden lg:block space-y-8">
          <SetupChecklist token={accessToken} budgetsCount={budgets.length} />
          {accounts.length > 0 && <OnboardingChecklist token={accessToken} />}
        </div>

        {/* Summary Cards */}
        {visibleWidgets.summary && (
        <section aria-labelledby="summary-heading" className="hidden lg:block">
          <div className="flex items-center justify-between mb-4">
            <h2 id="summary-heading" className="text-lg font-semibold text-slate-900 dark:text-white">
              Resumo de {formatYearMonthLabel(selectedMonth)}
            </h2>
            {monthSummary && monthSummary.installment_count > 0 && (
              <span className="text-xs font-medium text-slate-600 dark:text-slate-300">
                {monthSummary.installment_count} parcela(s) neste mês ({formatBRL(monthSummary.installment_expenses)})
              </span>
            )}
          </div>
          <SummaryCards
            totalSpent={totalSpent}
            totalIncome={totalIncome}
            currentBalance={currentBalance}
            budgetProgress={budgetProgress}
            budgetsExceeded={budgetsExceeded}
            loading={loading}
            previousMonthData={
              monthSummary && monthSummary.previous_month_count > 0
                ? {
                    totalSpent: monthSummary.previous_month_expenses,
                    totalIncome: monthSummary.previous_month_income,
                    currentBalance,
                  }
                : undefined
            }
          />
        </section>
        )}

        {/* Next 7 Days Compact Widget */}
        {visibleWidgets.next7d && (
          <div className="hidden lg:block">
            <Next7DaysWidget token={accessToken} refreshKey={refreshKey} />
          </div>
        )}

        {/* Installment Future Commitment Forecast */}
        {visibleWidgets.installments && (
        <section aria-labelledby="installments-heading" className="hidden lg:block">
          <h2 id="installments-heading" className="sr-only">
            Projeção de Parcelas Futuras
          </h2>
          <InstallmentForecast
            token={accessToken}
            startMonth={selectedMonth}
            refreshKey={refreshKey}
            onSelectMonth={handleSelectMonth}
          />
        </section>
        )}

        {/* Charts (100% Liquid Glass + real 12-month annual series + interactive Donut) */}
        {visibleWidgets.charts && (
        <section aria-labelledby="charts-heading" className="hidden lg:block">
          <h2 id="charts-heading" className="text-lg font-semibold text-slate-900 dark:text-white mb-4">
            Análise Financeira
          </h2>
          <Charts
            transactions={transactions}
            loading={loading}
            annualMonths={annualMonths}
            categories={categories}
            selectedMonth={selectedMonth}
            activeCategory={chartCategoryFilter}
            onSelectCategory={(cat) => {
              setChartCategoryFilter(cat)
              if (cat) {
                spreadsheetRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
              }
            }}
          />
        </section>
        )}

        {/* Transaction Spreadsheet (All rows on 1 page · Separated Income/Expenses · Click-anywhere inline edit) */}
        <section ref={spreadsheetRef} aria-labelledby="transactions-heading" className="hidden lg:block space-y-4">
          {(() => {
            const activeAdvancedCount = [
              filters.accountId,
              filters.type && filters.type !== 'all' ? filters.type : '',
              filters.paymentMethod && filters.paymentMethod !== 'all' ? filters.paymentMethod : '',
              filters.startDate,
              filters.endDate,
              filters.search,
              filters.isReconciled && filters.isReconciled !== 'all' ? filters.isReconciled : '',
            ].filter(Boolean).length

            return (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 id="transactions-heading" className="text-lg font-semibold text-slate-900 dark:text-white flex items-center flex-wrap gap-2">
                    Planilha de Transações {!allMonthsMode ? `· ${formatYearMonthLabel(selectedMonth)}` : '(Todos os meses)'}
                    <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-white/60 dark:bg-white/10 text-slate-700 dark:text-slate-200 border border-white/60 dark:border-white/15">
                      {transactions.length} lançamento(s)
                    </span>
                  </h2>
                  <button
                    type="button"
                    onClick={() => setAdvancedFiltersOpen((v) => !v)}
                    className={`no-print liquid-btn liquid-btn-glass inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold ${
                      activeAdvancedCount > 0 ? 'ring-1 ring-blue-500/60 text-blue-600 dark:text-blue-400' : ''
                    }`}
                  >
                    <SlidersHorizontal className="w-3.5 h-3.5" aria-hidden="true" />
                    Filtros avançados
                    {activeAdvancedCount > 0 && (
                      <span className="px-1.5 py-0.2 rounded-full bg-blue-600 text-white text-[10px] font-bold">
                        {activeAdvancedCount}
                      </span>
                    )}
                  </button>
                </div>

                {advancedFiltersOpen && (
                  <div className="no-print glass-card p-4">
                    <FilterBar
                      onFilterChange={updateMultipleFilters}
                      accounts={accounts}
                      loading={accountsLoading}
                      externalPaymentMethod={filters.paymentMethod}
                    />
                  </div>
                )}
              </>
            )
          })()}

          <div key={allMonthsMode ? 'all' : selectedMonth} className="mony-month-fade">
          <EditableSpreadsheetTable
            token={accessToken || ''}
            transactions={transactions}
            accounts={accounts}
            categories={categories}
            loading={loading}
            defaultMonth={selectedMonth}
            exportFilename={`mony-${selectedMonth}.csv`}
            externalCategoryFilter={chartCategoryFilter}
            onClearExternalCategory={() => setChartCategoryFilter(null)}
            onRefresh={async () => {
              setRefreshKey((k) => k + 1)
              await Promise.all([
                fetchTransactions(buildApiFilters(), 0, 1000),
                fetchAccounts(),
                fetchCategories(),
              ])
            }}
            onUpdateCategory={updateCategory}
            onOpenFullModal={(tx) => {
              const found = transactions.find((t) => t.id === tx.id)
              if (found) {
                setSelectedTransaction(found)
                setIsModalOpen(true)
              }
            }}
            onDelete={handleDelete}
            selectedIds={selectedIds}
            onSelectionChange={setSelectedIds}
          />
          </div>
        </section>
      </div>

      {/* Bulk Actions Toolbar (with instant Excel-like sum & average + Move Month!) */}
      {(() => {
        const selectedItems = transactions.filter((t) => selectedIds.has(t.id))
        const sum = selectedItems.reduce((s, t) => s + (Number(t.amount) || 0), 0)
        const avg = selectedItems.length > 0 ? sum / selectedItems.length : 0
        return (
          <BulkActions
            selectedCount={selectedIds.size}
            selectedSum={sum}
            selectedAvg={avg}
            onDelete={handleBulkDelete}
            onCategorize={handleBulkCategorize}
            onChangeMonth={() => {
              setBulkMonthValue(selectedMonth)
              setBulkMonthModalOpen(true)
            }}
            onExport={handleBulkExport}
            onArchive={handleBulkArchive}
            onClearSelection={() => setSelectedIds(new Set())}
            loading={isBulkLoading}
          />
        )
      })()}

      {/* Bulk Move Statement Month Modal */}
      {bulkMonthModalOpen && (
        <div
          className="fixed inset-0 z-50 bg-slate-950/45 backdrop-blur-sm flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          onClick={() => setBulkMonthModalOpen(false)}
        >
          <div className="glass-modal max-w-sm w-full p-6 space-y-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                <Calendar className="w-4 h-4 text-blue-500" />
                Mover Mês da Fatura ({selectedIds.size})
              </h3>
              <button type="button" onClick={() => setBulkMonthModalOpen(false)} aria-label="Fechar">
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-300">
              Escolha o novo mês de competência/fatura para os {selectedIds.size} lançamentos selecionados:
            </p>
            <input
              type="month"
              value={bulkMonthValue}
              onChange={(e) => setBulkMonthValue(e.target.value)}
              className="input-base text-sm font-semibold"
            />
            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setBulkMonthModalOpen(false)}
                className="liquid-btn liquid-btn-glass px-4 py-2 rounded-xl text-xs font-semibold"
              >
                Cancelar
              </button>
              <button
                type="button"
                disabled={isBulkLoading || !bulkMonthValue}
                onClick={confirmBulkChangeMonth}
                className="liquid-btn liquid-btn-primary px-5 py-2 rounded-xl text-xs font-semibold disabled:opacity-50"
              >
                {isBulkLoading ? 'Movendo...' : 'Mover Lançamentos'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Transaction Modal (Universal Editor with Tags & Split when editing!) */}
      {isModalOpen && selectedTransaction && accessToken ? (
        <UniversalEditTransactionModal
          token={accessToken}
          transaction={selectedTransaction}
          accounts={accounts}
          categories={categories.map((c) => c.name)}
          onClose={() => {
            setIsModalOpen(false)
            setSelectedTransaction(undefined)
          }}
          onSaved={async () => {
            setRefreshKey((k) => k + 1)
            dispatchToast('Transação atualizada com sucesso!', 'success')
            await Promise.all([fetchTransactions(buildApiFilters(), 0, 1000), fetchAccounts()])
          }}
        />
      ) : (
        <TransactionModal
          transaction={selectedTransaction}
          isOpen={isModalOpen}
          onClose={() => {
            setIsModalOpen(false)
            setSelectedTransaction(undefined)
          }}
          onSave={handleModalSave}
          accounts={accounts}
          loading={loading}
          categories={categories}
        />
      )}

      {/* Accessible Liquid Glass Delete Confirmation */}
      <ConfirmDialog
        open={Boolean(confirmState)}
        title={
          confirmState?.mode === 'bulk'
            ? `Excluir ${selectedIds.size} transação(ões)?`
            : 'Excluir esta transação?'
        }
        description="Esta ação remove o lançamento e recalcula o saldo da conta automaticamente."
        confirmLabel="Excluir"
        variant="danger"
        loading={isBulkLoading}
        onConfirm={executeConfirmDelete}
        onCancel={() => setConfirmState(null)}
      />

      {/* Subtle Scroll-to-Top Floating Button */}
      {showScrollTop && (
        <button
          type="button"
          onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
          aria-label="Voltar ao topo"
          className="fixed bottom-[calc(6.75rem+env(safe-area-inset-bottom))] lg:bottom-6 left-4 lg:left-auto lg:right-6 z-30 liquid-btn liquid-btn-glass min-w-[44px] min-h-[44px] grid place-items-center rounded-full shadow-lg no-print"
        >
          <ArrowUp className="w-4 h-4" aria-hidden="true" />
        </button>
      )}

      {/* Bulk Categorize Modal */}
      {bulkCatModalOpen && (
        <div
          className="fixed inset-0 z-50 bg-slate-950/40 backdrop-blur-sm flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="bulk-cat-title"
        >
          <div className="glass-modal max-w-sm w-full p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 id="bulk-cat-title" className="text-lg font-bold text-slate-900 dark:text-white">
                Categorizar {selectedIds.size} transação(ões)
              </h2>
              <button
                type="button"
                onClick={() => setBulkCatModalOpen(false)}
                aria-label="Fechar modal"
                className="p-1 rounded-lg text-slate-500 hover:text-slate-900 dark:hover:text-white"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            </div>

            <div>
              <label htmlFor="bulk-cat-select" className="block text-sm font-medium text-slate-700 dark:text-slate-200 mb-1">
                Escolha a categoria
              </label>
              <select
                id="bulk-cat-select"
                value={bulkCategoryId}
                onChange={(e) => setBulkCategoryId(e.target.value)}
                className="input-base"
              >
                {categories.map((cat) => (
                  <option key={cat.id} value={cat.id}>
                    {cat.icon ? `${cat.icon} ` : ''}
                    {cat.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setBulkCatModalOpen(false)}
                className="liquid-btn liquid-btn-glass px-4 py-2 rounded-xl text-sm font-medium"
              >
                Cancelar
              </button>
              <button
                type="button"
                disabled={isBulkLoading || !bulkCategoryId}
                onClick={confirmBulkCategorize}
                className="liquid-btn liquid-btn-primary px-4 py-2 rounded-xl text-sm font-semibold disabled:opacity-50"
              >
                {isBulkLoading ? 'Aplicando...' : 'Aplicar categoria'}
              </button>
            </div>
          </div>
        </div>
      )}
      <StatementImportModal
        open={importModalOpen}
        token={accessToken}
        accounts={accounts}
        categoryNames={categories.map((c) => c.name)}
        onClose={() => setImportModalOpen(false)}
        onImported={() => {
          fetchAccounts()
          fetchMonthSummary()
        }}
      />
    </div>
  )
}
