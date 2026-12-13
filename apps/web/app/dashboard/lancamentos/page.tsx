'use client'

import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { Camera, ChevronLeft, ChevronRight, Plus, Search, Trash2 } from 'lucide-react'
import { PrivateRoute } from '@/components/auth/PrivateRoute'
import { TransactionModal } from '@/components/dashboard/TransactionModal'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { dispatchToast } from '@/components/ui/ToastProvider'
import { useTransactions, type Transaction } from '@/hooks/useTransactions'
import { useCategories } from '@/hooks/useCategories'
import { useAuth } from '@/stores/auth/useAuth'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

const PT_MONTHS = [
  'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
  'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro',
]

function currentYearMonth(): string {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

function shiftYearMonth(ym: string, delta: number): string {
  const [y, m] = ym.split('-').map(Number)
  const total = y * 12 + (m - 1) + delta
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`
}

function monthLabel(ym: string): string {
  const [y, m] = ym.split('-').map(Number)
  return `${PT_MONTHS[(m || 1) - 1] || ''} ${y}`
}

function brl(v: number): string {
  return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(v || 0)
}

function formatBRDate(iso?: string | null): string {
  if (!iso) return '—'
  const [y, m, d] = iso.slice(0, 10).split('-')
  return d && m && y ? `${d}/${m}/${y}` : iso
}

interface Account {
  id: string
  name: string
  balance?: number
}

type TypeFilter = 'all' | 'income' | 'expense'

export default function LancamentosPage() {
  return (
    <PrivateRoute>
      <LancamentosContent />
    </PrivateRoute>
  )
}

/**
 * Lançamentos em cartões (mobile-first; no desktop a planilha completa segue
 * no Dashboard). Reusa useTransactions/useCategories e o TransactionModal
 * existentes — mesma API, mesmos dados.
 */
function LancamentosContent() {
  const auth = useAuth()
  const token = auth.tokens?.access_token
  const {
    transactions,
    loading,
    fetchTransactions,
    createTransaction,
    updateTransaction,
    deleteTransaction,
  } = useTransactions(token)
  const { categories } = useCategories(token)

  const [selectedMonth, setSelectedMonth] = useState<string>(() => currentYearMonth())
  const [search, setSearch] = useState('')
  const [typeFilter, setTypeFilter] = useState<TypeFilter>('all')
  const [accounts, setAccounts] = useState<Account[]>([])
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState<Transaction | undefined>()
  const [deleteTarget, setDeleteTarget] = useState<Transaction | null>(null)
  const [deleting, setDeleting] = useState(false)

  const load = useCallback(() => {
    fetchTransactions({ statementMonth: selectedMonth }, 0, 1000)
  }, [fetchTransactions, selectedMonth])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    const onUpdated = () => load()
    window.addEventListener('mony:transactions-updated', onUpdated)
    return () => window.removeEventListener('mony:transactions-updated', onUpdated)
  }, [load])

  useEffect(() => {
    if (!token) return
    fetch(`${API_URL}/accounts`, { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setAccounts(Array.isArray(d) ? d : d.items || [])
      })
      .catch(() => undefined)
  }, [token])

  const accountName = useCallback(
    (id: string) => accounts.find((a) => a.id === id)?.name,
    [accounts]
  )

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase()
    return transactions
      .filter((t) => typeFilter === 'all' || t.type === typeFilter)
      .filter(
        (t) =>
          !q ||
          t.description?.toLowerCase().includes(q) ||
          t.category_name?.toLowerCase().includes(q) ||
          t.merchant_name?.toLowerCase().includes(q)
      )
      .slice()
      .sort((a, b) => (b.transaction_date || '').localeCompare(a.transaction_date || ''))
  }, [transactions, search, typeFilter])

  const totalIn = visible
    .filter((t) => t.type === 'income')
    .reduce((s, t) => s + Number(t.amount || 0), 0)
  const totalOut = visible
    .filter((t) => t.type === 'expense')
    .reduce((s, t) => s + Number(t.amount || 0), 0)

  const handleSave = async (data: Partial<Transaction>) => {
    if (editing) {
      await updateTransaction(editing.id, data)
      dispatchToast('Lançamento atualizado!', 'success')
    } else {
      await createTransaction(data as Omit<Transaction, 'id' | 'created_at' | 'updated_at'>)
      dispatchToast('Lançamento criado!', 'success')
    }
    setModalOpen(false)
    setEditing(undefined)
    load()
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await deleteTransaction(deleteTarget.id)
      dispatchToast(`"${deleteTarget.description}" excluído.`, 'info')
      setDeleteTarget(null)
      load()
    } catch {
      dispatchToast('Não foi possível excluir o lançamento.', 'error')
    } finally {
      setDeleting(false)
    }
  }

  const openScan = () =>
    window.dispatchEvent(new CustomEvent('mony:open-ai', { detail: { tab: 'import' } }))

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4 lg:py-8 space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white tracking-tight">
            Lançamentos
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-300 mt-1">
            {monthLabel(selectedMonth)} · {visible.length} lançamento(s)
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={openScan}
            aria-label="Escanear recibo ou fatura"
            className="liquid-btn liquid-btn-glass inline-flex items-center gap-2 px-3.5 min-h-[44px] rounded-xl text-sm font-medium"
          >
            <Camera className="w-4 h-4" aria-hidden="true" />
            Escanear
          </button>
          <button
            type="button"
            onClick={() => {
              setEditing(undefined)
              setModalOpen(true)
            }}
            className="liquid-btn liquid-btn-primary inline-flex items-center gap-2 px-4 min-h-[44px] rounded-xl text-sm font-semibold"
          >
            <Plus className="w-4 h-4" aria-hidden="true" />
            Novo
          </button>
        </div>
      </header>

      {/* Mês + busca + tipo */}
      <div className="flex flex-col sm:flex-row gap-2 sm:items-center">
        <div className="inline-flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => setSelectedMonth((m) => shiftYearMonth(m, -1))}
            aria-label="Mês anterior"
            className="liquid-btn liquid-btn-glass min-w-[44px] min-h-[44px] grid place-items-center rounded-xl"
          >
            <ChevronLeft className="w-5 h-5" aria-hidden="true" />
          </button>
          <span className="px-2 text-sm font-semibold text-slate-900 dark:text-white min-w-[128px] text-center">
            {monthLabel(selectedMonth)}
          </span>
          <button
            type="button"
            onClick={() => setSelectedMonth((m) => shiftYearMonth(m, 1))}
            aria-label="Próximo mês"
            className="liquid-btn liquid-btn-glass min-w-[44px] min-h-[44px] grid place-items-center rounded-xl"
          >
            <ChevronRight className="w-5 h-5" aria-hidden="true" />
          </button>
        </div>
        <label className="relative flex-1 min-w-0">
          <span className="sr-only">Buscar lançamentos</span>
          <Search
            className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            aria-hidden="true"
          />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar descrição ou categoria"
            className="input-base pl-9 min-h-[44px]"
          />
        </label>
        <div className="inline-flex gap-1.5" role="group" aria-label="Filtrar por tipo">
          {(
            [
              ['all', 'Todos'],
              ['expense', 'Saídas'],
              ['income', 'Entradas'],
            ] as Array<[TypeFilter, string]>
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              onClick={() => setTypeFilter(value)}
              aria-pressed={typeFilter === value}
              className={`px-3.5 min-h-[44px] rounded-xl text-sm font-semibold border transition ${
                typeFilter === value
                  ? 'liquid-btn-primary border-transparent'
                  : 'bg-white/50 dark:bg-white/10 border-white/60 dark:border-white/15 text-slate-700 dark:text-slate-200'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Totais do filtro */}
      <div className="grid grid-cols-3 gap-2 text-center">
        <div className="glass-card p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            Entradas
          </p>
          <p className="text-sm sm:text-base font-bold text-emerald-700 dark:text-emerald-300 money-value">
            {brl(totalIn)}
          </p>
        </div>
        <div className="glass-card p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            Saídas
          </p>
          <p className="text-sm sm:text-base font-bold text-rose-700 dark:text-rose-300 money-value">
            {brl(totalOut)}
          </p>
        </div>
        <div className="glass-card p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            Sobra
          </p>
          <p
            className={`text-sm sm:text-base font-bold money-value ${
              totalIn - totalOut >= 0
                ? 'text-emerald-700 dark:text-emerald-300'
                : 'text-rose-700 dark:text-rose-300'
            }`}
          >
            {brl(totalIn - totalOut)}
          </p>
        </div>
      </div>

      {/* Cartões */}
      {loading && visible.length === 0 ? (
        <div className="space-y-2" aria-busy="true" aria-label="Carregando lançamentos">
          {[1, 2, 3].map((i) => (
            <div key={i} className="glass-card h-20 animate-pulse" />
          ))}
        </div>
      ) : visible.length === 0 ? (
        <div className="glass-card p-6 text-center text-sm text-slate-600 dark:text-slate-300">
          Nenhum lançamento em {monthLabel(selectedMonth)}
          {search ? ` para “${search}”` : ''}. Toque em <strong>Novo</strong> ou{' '}
          <strong>Escanear</strong> para adicionar.
        </div>
      ) : (
        <ul className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {visible.map((t) => (
            <li key={t.id} className="glass-card p-4">
              <div className="flex items-start justify-between gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setEditing(t)
                    setModalOpen(true)
                  }}
                  aria-label={`Editar ${t.description}`}
                  className="flex-1 min-w-0 text-left min-h-[44px]"
                >
                  <p className="font-semibold text-slate-900 dark:text-white truncate">
                    {t.description}
                  </p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 truncate">
                    {formatBRDate(t.transaction_date)}
                    {t.category_name ? ` · ${t.category_name}` : ''}
                    {accountName(t.account_id) ? ` · ${accountName(t.account_id)}` : ''}
                    {t.installment_total
                      ? ` · ${t.installment_number}/${t.installment_total}`
                      : ''}
                  </p>
                </button>
                <div className="text-right shrink-0">
                  <p
                    className={`font-bold tabular-nums money-value ${
                      t.type === 'income'
                        ? 'text-emerald-700 dark:text-emerald-300'
                        : 'text-rose-700 dark:text-rose-300'
                    }`}
                  >
                    {t.type === 'income' ? '+' : '-'} {brl(Number(t.amount))}
                  </p>
                  <button
                    type="button"
                    onClick={() => setDeleteTarget(t)}
                    aria-label={`Excluir ${t.description}`}
                    className="min-w-[44px] min-h-[44px] -mr-2 grid place-items-center rounded-xl text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/30"
                  >
                    <Trash2 className="w-4 h-4" aria-hidden="true" />
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}

      <TransactionModal
        transaction={editing}
        isOpen={modalOpen}
        onClose={() => {
          setModalOpen(false)
          setEditing(undefined)
        }}
        onSave={handleSave}
        accounts={accounts}
        loading={loading}
        categories={categories}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Excluir este lançamento?"
        description={
          deleteTarget
            ? `"${deleteTarget.description}" (${brl(Number(deleteTarget.amount))}) será removido e o saldo da conta recalculado.`
            : ''
        }
        confirmLabel="Excluir"
        variant="danger"
        loading={deleting}
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  )
}
