'use client'

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Link from 'next/link'
import {
  ArrowUp,
  Calendar,
  ChevronLeft,
  ChevronRight,
  FileSpreadsheet,
  Landmark,
  LayoutGrid,
  MoreHorizontal,
  Plus,
  Share2,
  SlidersHorizontal,
  Wallet,
  X,
} from 'lucide-react'
import { PrivateRoute } from '@/components/auth/PrivateRoute'
import { DashboardHero } from '@/components/dashboard/DashboardHero'
import { DashboardChartsShowcase } from '@/components/dashboard/DashboardChartsShowcase'
import { EditableSpreadsheetTable } from '@/components/transactions/EditableSpreadsheetTable'
import { FilterBar } from '@/components/dashboard/FilterBar'
import type { AnnualMonthPoint } from '@/components/dashboard/Charts'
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
import {
  listLinkedAccounts,
  syncPluggyAccount,
  type LinkedAccount,
} from '@/lib/api/open-finance'
import {
  computeCommittedSummary,
  computeUnifiedBankSummary,
  type CreditCardSummaryItem,
  type DashboardAccount,
  type InstallmentProjectionPayload,
  type RecurringRuleItem,
} from '@/lib/dashboard/unifiedMetrics'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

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

  const [selectedMonth, setSelectedMonth] = useState<string>(() => getCurrentYearMonth())
  const [allMonthsMode, setAllMonthsMode] = useState(false)
  const [monthSummary, setMonthSummary] = useState<MonthSummaryData | null>(null)
  const [annualMonths, setAnnualMonths] = useState<AnnualMonthPoint[]>([])
  const [refreshKey, setRefreshKey] = useState(0)
  const [chartCategoryFilter, setChartCategoryFilter] = useState<string | null>(null)
  const [advancedFiltersOpen, setAdvancedFiltersOpen] = useState(false)
  const spreadsheetRef = useRef<HTMLElement | null>(null)
  const installmentsRef = useRef<HTMLElement | null>(null)

  const [accounts, setAccounts] = useState<DashboardAccount[]>([])
  const [accountsLoading, setAccountsLoading] = useState(false)
  const hasLoadedAccountsRef = useRef(false)
  const [linkedAccounts, setLinkedAccounts] = useState<LinkedAccount[]>([])
  const [creditCards, setCreditCards] = useState<CreditCardSummaryItem[]>([])
  const [recurringRules, setRecurringRules] = useState<RecurringRuleItem[]>([])
  const [installmentProjection, setInstallmentProjection] =
    useState<InstallmentProjectionPayload | null>(null)
  const [syncingBanks, setSyncingBanks] = useState(false)

  const [isModalOpen, setIsModalOpen] = useState(false)
  const [selectedTransaction, setSelectedTransaction] = useState<Transaction | undefined>()
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [isBulkLoading, setIsBulkLoading] = useState(false)
  const [bulkCatModalOpen, setBulkCatModalOpen] = useState(false)
  const [bulkMonthModalOpen, setBulkMonthModalOpen] = useState(false)
  const [bulkMonthValue, setBulkMonthValue] = useState(() => getCurrentYearMonth())
  const [confirmState, setConfirmState] = useState<{ mode: 'single' | 'bulk'; id?: string } | null>(null)
  const [showScrollTop, setShowScrollTop] = useState(false)
  const [actionsMenuOpen, setActionsMenuOpen] = useState(false)
  const [importModalOpen, setImportModalOpen] = useState(false)
  const [bulkCategoryId, setBulkCategoryId] = useState('')
  const [visibleWidgets, setVisibleWidgets] = useState({
    hero: true,
    charts: true,
    next7d: true,
    installments: true,
    setup: false,
  })

  // Load saved widget visibility & ?month=YYYY-MM deep link (from Ctrl+K)
  useEffect(() => {
    try {
      const saved = localStorage.getItem('mony_dashboard_widgets_v2')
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
        localStorage.setItem('mony_dashboard_widgets_v2', JSON.stringify(next))
      } catch {
        // ignore
      }
      return next
    })
  }

  const greeting = (() => {
    const h = new Date().getHours()
    if (h < 12) return 'Bom dia'
    if (h < 18) return 'Boa tarde'
    return 'Boa noite'
  })()

  const firstName = user?.full_name ? user.full_name.trim().split(/\s+/)[0] : 'Usuário'
  const activeMonthLabel = allMonthsMode ? 'Todos os meses' : formatYearMonthLabel(selectedMonth)

  useEffect(() => {
    document.title = `Mony · ${activeMonthLabel}`
  }, [activeMonthLabel])

  // Keyboard shortcuts: 'N' -> New Transaction, Alt+ArrowLeft/Right -> Prev/Next Month
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (
        t &&
        (t.tagName === 'INPUT' ||
          t.tagName === 'TEXTAREA' ||
          t.tagName === 'SELECT' ||
          t.isContentEditable)
      ) {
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

  const fetchAccounts = useCallback(async () => {
    if (!accessToken) return
    const showLoading = !hasLoadedAccountsRef.current
    if (showLoading) setAccountsLoading(true)
    try {
      const response = await fetch(`${API_URL}/accounts`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      })
      if (response.ok) {
        const data = await response.json()
        setAccounts(Array.isArray(data) ? data : data.items || [])
        hasLoadedAccountsRef.current = true
      }
    } catch (error) {
      console.error('Failed to fetch accounts:', error)
    } finally {
      if (showLoading) setAccountsLoading(false)
    }
  }, [accessToken])

  const fetchOpenFinanceAccounts = useCallback(async () => {
    if (!accessToken) return
    try {
      const data = await listLinkedAccounts(accessToken)
      setLinkedAccounts(Array.isArray(data) ? data : [])
    } catch {
      // Open Finance optional
    }
  }, [accessToken])

  const fetchCreditCards = useCallback(async () => {
    if (!accessToken) return
    try {
      const res = await fetch(`${API_URL}/credit-cards`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      })
      if (res.ok) {
        const body = await res.json()
        setCreditCards(Array.isArray(body?.cards) ? body.cards : [])
      }
    } catch {
      // silent fallback to monthSummary payment methods
    }
  }, [accessToken])

  const fetchRecurringRules = useCallback(async () => {
    if (!accessToken) return
    try {
      const res = await fetch(
        `${API_URL}/recurring?month=${encodeURIComponent(selectedMonth)}`,
        { headers: { Authorization: `Bearer ${accessToken}` } }
      )
      if (res.ok) {
        const body = await res.json()
        const list = Array.isArray(body) ? body : body?.rules || body?.items || []
        setRecurringRules(list)
      }
    } catch {
      // silent fallback
    }
  }, [accessToken, selectedMonth])

  const fetchInstallmentProjection = useCallback(async () => {
    if (!accessToken) return
    try {
      const res = await fetch(
        `${API_URL}/transactions/installments/projection?start_month=${encodeURIComponent(selectedMonth)}&months=6`,
        { headers: { Authorization: `Bearer ${accessToken}` } }
      )
      if (res.ok) {
        setInstallmentProjection(await res.json())
      }
    } catch {
      // silent fallback
    }
  }, [accessToken, selectedMonth])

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
      // silent fallback
    }
  }, [accessToken, activeYearForApi])

  useEffect(() => {
    fetchAccounts()
    fetchOpenFinanceAccounts()
    fetchCreditCards()
  }, [fetchAccounts, fetchOpenFinanceAccounts, fetchCreditCards, refreshKey])

  useEffect(() => {
    fetchMonthSummary()
    fetchRecurringRules()
    fetchInstallmentProjection()
  }, [fetchMonthSummary, fetchRecurringRules, fetchInstallmentProjection, refreshKey])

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

  useEffect(() => {
    const onImported = () => {
      fetchTransactions(buildApiFilters(), 0, 1000, { silent: true })
      fetchAccounts()
      setRefreshKey((k) => k + 1)
    }
    window.addEventListener('mony:transactions-updated', onImported)
    return () => window.removeEventListener('mony:transactions-updated', onImported)
  }, [fetchTransactions, fetchAccounts, buildApiFilters])

  // Fast Open Finance unified bank balance sync
  const handleSyncOpenFinanceBalances = useCallback(async () => {
    if (!accessToken || syncingBanks) return
    setSyncingBanks(true)
    try {
      const res = await fetch(`${API_URL}/open-finance/pluggy/refresh-balances`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${accessToken}` },
      })
      if (res.ok) {
        const body = await res.json()
        await Promise.all([fetchAccounts(), fetchOpenFinanceAccounts(), fetchCreditCards()])
        const count = Number(body?.refreshed_accounts || 0)
        dispatchToast(
          count > 0
            ? `Saldos atualizados via Open Finance (${count} conta${count > 1 ? 's' : ''})!`
            : 'Saldos bancários verificados!',
          'success'
        )
        return
      }
      // Fallback for older API deployments without /refresh-balances
      const pluggyLinks = linkedAccounts.filter((a) => a.is_active && a.provider === 'pluggy')
      for (const link of pluggyLinks) {
        try {
          await syncPluggyAccount(accessToken, link.id)
        } catch {
          // continue syncing other banks
        }
      }
      await Promise.all([fetchAccounts(), fetchOpenFinanceAccounts(), fetchCreditCards()])
      dispatchToast('Saldos bancários atualizados!', 'success')
    } catch {
      dispatchToast('Não foi possível sincronizar os bancos agora.', 'error')
    } finally {
      setSyncingBanks(false)
    }
  }, [accessToken, syncingBanks, linkedAccounts, fetchAccounts, fetchOpenFinanceAccounts, fetchCreditCards])

  // Derived metrics
  const fallbackSpent = transactions
    .filter((t) => t.type === 'expense')
    .reduce((sum, t) => sum + Number(t.amount), 0)
  const fallbackIncome = transactions
    .filter((t) => t.type === 'income')
    .reduce((sum, t) => sum + Number(t.amount), 0)

  const totalSpent = monthSummary ? monthSummary.total_expenses : fallbackSpent
  const totalIncome = monthSummary ? monthSummary.total_income : fallbackIncome

  const unifiedBank = useMemo(
    () => computeUnifiedBankSummary(accounts, linkedAccounts),
    [accounts, linkedAccounts]
  )

  const committedSummary = useMemo(
    () =>
      computeCommittedSummary({
        selectedMonth,
        totalBankCash: unifiedBank.totalBankCash,
        monthSummary: monthSummary || {
          total_income: fallbackIncome,
          total_expenses: fallbackSpent,
        },
        creditCards,
        recurringRules,
        installmentProjection,
      }),
    [
      selectedMonth,
      unifiedBank.totalBankCash,
      monthSummary,
      fallbackIncome,
      fallbackSpent,
      creditCards,
      recurringRules,
      installmentProjection,
    ]
  )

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
      await Promise.all([fetchTransactions(buildApiFilters(), 0, 1000, { silent: true }), fetchAccounts()])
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
                  await Promise.all([fetchTransactions(buildApiFilters(), 0, 1000, { silent: true }), fetchAccounts()])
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
      await fetchTransactions(buildApiFilters(), 0, 1000, { silent: true })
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
      await fetchTransactions(buildApiFilters(), 0, 1000, { silent: true })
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

  const handleCopyWhatsApp = () => {
    const text = [
      `📊 *Mony · ${formatYearMonthLabel(selectedMonth)}*`,
      `🏦 Dinheiro no Banco: ${formatBRL(unifiedBank.totalBankCash)}`,
      `🧾 Comprometido: ${formatBRL(committedSummary.totalCommitted)}`,
      `✨ Livre após compromissos: ${formatBRL(committedSummary.freeAfterCommitted)}`,
      `💰 Receitas: ${formatBRL(totalIncome)} · 💸 Despesas: ${formatBRL(totalSpent)}`,
    ].join('\n')
    navigator.clipboard
      ?.writeText(text)
      .then(() => dispatchToast('Resumo do mês copiado para WhatsApp!', 'success'))
      .catch(() => undefined)
    setActionsMenuOpen(false)
  }

  return (
    <div className="min-h-screen">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4 lg:py-7 space-y-6 lg:space-y-8">
        {/* Início mobile enxuto (< lg) */}
        <MobileHome
          token={accessToken}
          userName={user?.full_name}
          greeting={greeting}
          monthLabel={activeMonthLabel}
          onPrevMonth={() => handleSelectMonth(shiftYearMonth(selectedMonth, -1))}
          onNextMonth={() => handleSelectMonth(shiftYearMonth(selectedMonth, 1))}
          accounts={unifiedBank.bankAccounts}
          currentBalance={unifiedBank.totalBankCash}
          bankBalance={unifiedBank.totalBankCash}
          committedTotal={committedSummary.totalCommitted}
          openFinanceCount={unifiedBank.openFinanceCount}
          onSyncBanks={handleSyncOpenFinanceBalances}
          syncingBanks={syncingBanks}
          totalSpent={totalSpent}
          totalIncome={totalIncome}
          budgets={budgets}
          refreshKey={refreshKey}
        />

        {/* Minimal, Airy Desktop Top Bar — zero clutter above the fold */}
        <header className="hidden lg:flex items-center justify-between gap-4">
          <div className="min-w-0">
            <h1 className="text-2xl font-bold text-slate-900 dark:text-white tracking-tight truncate">
              {greeting}, {firstName}
            </h1>
            <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
              Visão geral · {activeMonthLabel}
            </p>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            {/* Compact Month Switcher */}
            <div
              className="inline-flex items-center gap-1 p-1 rounded-2xl bg-white/60 dark:bg-white/10 border border-white/75 dark:border-white/15 backdrop-blur-md"
              data-testid="month-switcher"
            >
              <button
                type="button"
                onClick={() => handleSelectMonth(shiftYearMonth(selectedMonth, -1))}
                aria-label="Mês anterior"
                className="p-1.5 rounded-xl hover:bg-white/75 dark:hover:bg-white/15 text-slate-700 dark:text-slate-200 transition"
              >
                <ChevronLeft className="w-4 h-4" aria-hidden="true" />
              </button>
              <span className="inline-flex items-center gap-1.5 px-2.5 text-sm font-semibold text-slate-900 dark:text-white min-w-[144px] justify-center">
                <Calendar className="w-3.5 h-3.5 opacity-70" aria-hidden="true" />
                {formatYearMonthLabel(selectedMonth)}
              </span>
              <button
                type="button"
                onClick={() => handleSelectMonth(shiftYearMonth(selectedMonth, 1))}
                aria-label="Próximo mês"
                className="p-1.5 rounded-xl hover:bg-white/75 dark:hover:bg-white/15 text-slate-700 dark:text-slate-200 transition"
              >
                <ChevronRight className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            {selectedMonth !== getCurrentYearMonth() && (
              <button
                type="button"
                onClick={() => handleSelectMonth(getCurrentYearMonth())}
                className="liquid-btn liquid-btn-glass px-3 py-2 rounded-xl text-xs font-semibold"
                style={{ color: 'var(--accent)' }}
              >
                Hoje
              </button>
            )}

            {/* Primary CTA (fixed single '+') */}
            <button
              type="button"
              onClick={() => {
                setSelectedTransaction(undefined)
                setIsModalOpen(true)
              }}
              className="liquid-btn liquid-btn-primary inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-sm font-semibold"
            >
              <Plus className="w-4 h-4" aria-hidden="true" />
              Nova Transação
            </button>

            {/* Compact "Mais" Actions Popover */}
            <div className="relative no-print">
              <button
                type="button"
                onClick={() => setActionsMenuOpen((v) => !v)}
                aria-label="Mais ações e organização"
                aria-expanded={actionsMenuOpen}
                className="liquid-btn liquid-btn-glass inline-flex items-center gap-1.5 px-3 py-2.5 rounded-xl text-sm font-medium"
              >
                <MoreHorizontal className="w-4 h-4" aria-hidden="true" />
                <span>Mais</span>
              </button>

              {actionsMenuOpen && (
                <div className="absolute right-0 mt-2 w-64 glass-modal p-3 space-y-2 z-30 shadow-xl text-xs">
                  <p className="font-bold text-slate-900 dark:text-white px-1.5">Ações Rápidas</p>
                  <div className="space-y-1">
                    <Link
                      href="/settings/connections"
                      onClick={() => setActionsMenuOpen(false)}
                      className="flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-white/60 dark:hover:bg-white/10 text-slate-700 dark:text-slate-200 font-medium"
                    >
                      <Landmark className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" aria-hidden="true" />
                      Conectar Open Finance
                    </Link>
                    <Link
                      href="/dashboard/accounts"
                      onClick={() => setActionsMenuOpen(false)}
                      className="flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-white/60 dark:hover:bg-white/10 text-slate-700 dark:text-slate-200 font-medium"
                    >
                      <Wallet className="w-3.5 h-3.5" aria-hidden="true" />
                      Gerenciar Contas
                    </Link>
                    <button
                      type="button"
                      onClick={() => {
                        setActionsMenuOpen(false)
                        setImportModalOpen(true)
                      }}
                      className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-white/60 dark:hover:bg-white/10 text-slate-700 dark:text-slate-200 font-medium text-left"
                    >
                      <FileSpreadsheet className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" aria-hidden="true" />
                      Importar Extrato (CSV/OFX)
                    </button>
                    <button
                      type="button"
                      onClick={handleCopyWhatsApp}
                      className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-white/60 dark:hover:bg-white/10 text-slate-700 dark:text-slate-200 font-medium text-left"
                    >
                      <Share2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
                      Copiar resumo p/ WhatsApp
                    </button>
                    <div className="px-1 pt-0.5">
                      <VoiceQuickEntryButton
                        token={accessToken}
                        onCreated={() => {
                          setActionsMenuOpen(false)
                          fetchAccounts()
                          fetchMonthSummary()
                        }}
                      />
                    </div>
                  </div>

                  <div className="border-t border-white/40 dark:border-white/10 pt-2 space-y-1">
                    <button
                      type="button"
                      onClick={() => {
                        setAllMonthsMode((v) => !v)
                        setActionsMenuOpen(false)
                      }}
                      className="w-full flex items-center justify-between px-2 py-1.5 rounded-lg hover:bg-white/60 dark:hover:bg-white/10 text-slate-700 dark:text-slate-200 font-medium"
                    >
                      <span>Ver todos os meses</span>
                      <span className="text-[10px] font-bold text-blue-600 dark:text-blue-400">
                        {allMonthsMode ? 'Ativo' : 'Off'}
                      </span>
                    </button>
                  </div>

                  <div className="border-t border-white/40 dark:border-white/10 pt-2 space-y-1">
                    <p className="font-bold text-slate-900 dark:text-white px-1.5 flex items-center gap-1.5">
                      <LayoutGrid className="w-3.5 h-3.5" aria-hidden="true" />
                      Blocos Visíveis
                    </p>
                    {(
                      [
                        ['hero', 'Dinheiro no Banco & Comprometido'],
                        ['charts', 'Gráficos e Ilustrações'],
                        ['next7d', 'Próximos 7 Dias'],
                        ['installments', 'Projeção de Parcelas'],
                        ['setup', 'Checklist de Setup'],
                      ] as const
                    ).map(([k, lbl]) => (
                      <label
                        key={k}
                        className="flex items-center justify-between px-2 py-1 rounded-lg hover:bg-white/50 dark:hover:bg-white/10 cursor-pointer"
                      >
                        <span className="text-slate-700 dark:text-slate-200">{lbl}</span>
                        <input
                          type="checkbox"
                          checked={visibleWidgets[k]}
                          onChange={() => toggleWidget(k)}
                        />
                      </label>
                    ))}
                  </div>
                </div>
              )}
            </div>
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
                Conecte seu banco via Open Finance ou crie sua primeira conta
              </p>
              <p className="text-sm text-slate-600 dark:text-slate-300 mt-0.5">
                Unifique o saldo de todos os seus bancos automaticamente na tela inicial.
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <Link
                href="/settings/connections"
                className="liquid-btn liquid-btn-primary px-4 py-2 rounded-xl text-sm font-semibold text-center"
              >
                Conectar Open Finance
              </Link>
              <Link
                href="/dashboard/accounts"
                className="liquid-btn liquid-btn-glass px-4 py-2 rounded-xl text-sm font-semibold text-center"
              >
                Criar Conta
              </Link>
            </div>
          </div>
        )}

        {/* ─── ABOVE THE FOLD (DESKTOP): ONLY DINHEIRO NO BANCO + COMPROMETIDO ─── */}
        {visibleWidgets.hero && (
          <div className="hidden lg:block">
            <DashboardHero
              bankSummary={unifiedBank}
              committedSummary={committedSummary}
              monthLabel={activeMonthLabel}
              loading={accountsLoading && accounts.length === 0}
              syncingBanks={syncingBanks}
              onSyncBanks={handleSyncOpenFinanceBalances}
              onOpenInstallments={() =>
                installmentsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
              }
            />
          </div>
        )}

        {/* ─── BELOW THE FOLD: RICH CHARTS & ILLUSTRATIONS SHOWCASE ─── */}
        {visibleWidgets.charts && (
          <section aria-labelledby="charts-heading" className="hidden lg:block space-y-4">
            <h2 id="charts-heading" className="text-lg font-bold text-slate-900 dark:text-white">
              Análise Visual
            </h2>
            <DashboardChartsShowcase
              bankSummary={unifiedBank}
              committedSummary={committedSummary}
              monthSummary={monthSummary}
              transactions={transactions}
              annualMonths={annualMonths}
              categories={categories}
              installmentProjection={installmentProjection}
              selectedMonth={selectedMonth}
              monthLabel={activeMonthLabel}
              loading={loading && transactions.length === 0 && annualMonths.length === 0}
              activeCategory={chartCategoryFilter}
              activePaymentMethod={filters.paymentMethod}
              onSelectCategory={(cat) => {
                setChartCategoryFilter(cat)
                if (cat) {
                  spreadsheetRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                }
              }}
              onSelectPaymentMethod={(method) => {
                updateMultipleFilters({ paymentMethod: method })
                if (method !== 'all') {
                  spreadsheetRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                }
              }}
              onSelectMonth={handleSelectMonth}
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
          <section ref={installmentsRef} aria-labelledby="installments-heading" className="hidden lg:block">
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

        {/* Transaction Spreadsheet */}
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
              loading={loading && transactions.length === 0}
              defaultMonth={selectedMonth}
              exportFilename={`mony-${selectedMonth}.csv`}
              externalCategoryFilter={chartCategoryFilter}
              onClearExternalCategory={() => setChartCategoryFilter(null)}
              onRefresh={async () => {
                setRefreshKey((k) => k + 1)
                await Promise.all([
                  fetchTransactions(buildApiFilters(), 0, 1000, { silent: true }),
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

        {/* Optional Setup Checklists — hidden by default so the initial screen stays clean */}
        {visibleWidgets.setup && (
          <div className="hidden lg:block space-y-6 pt-2">
            <SetupChecklist token={accessToken} budgetsCount={budgets.length} />
            {accounts.length > 0 && <OnboardingChecklist token={accessToken} />}
          </div>
        )}
      </div>

      {/* Bulk Actions Toolbar */}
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

      {/* Transaction Modal */}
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
            await Promise.all([fetchTransactions(buildApiFilters(), 0, 1000, { silent: true }), fetchAccounts()])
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

      {/* Delete Confirmation */}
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

      {/* Scroll-to-Top Floating Button */}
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
