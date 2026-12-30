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

const PAYMENT_LABELS: Record<string, string> = {
  credit_card: 'Cartão de crédito',
  debit_card: 'Cartão de débito',
  pix: 'Pix',
  boleto: 'Boleto',
  cash: 'Dinheiro',
  transfer: 'Transferência',
  ted: 'TED',
  doc: 'DOC',
}

function dayLabel(isoDate: string): string {
  const d = new Date(`${isoDate}T12:00:00`)
  if (Number.isNaN(d.getTime())) return formatBRDate(isoDate)
  const weekday = new Intl.DateTimeFormat('pt-BR', { weekday: 'long' }).format(d)
  return `${weekday.charAt(0).toUpperCase()}${weekday.slice(1)} · ${formatBRDate(isoDate)}`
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
  const [debouncedSearch, setDebouncedSearch] = useState('')

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedSearch(search), 180)
    return () => window.clearTimeout(t)
  }, [search])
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
    const q = debouncedSearch.trim().toLowerCase()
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
  }, [transactions, debouncedSearch, typeFilter])

  const totalIn = visible
    .filter((t) => t.type === 'income')
    .reduce((s, t) => s + Number(t.amount || 0), 0)
  const totalOut = visible
    .filter((t) => t.type === 'expense')
    .reduce((s, t) => s + Number(t.amount || 0), 0)

  // Agrupa por dia (visible já vem ordenado por data desc), com líquido do dia.
  const dayGroups = useMemo(() => {
    const map = new Map<string, Transaction[]>()
    for (const t of visible) {
      const day = (t.transaction_date || '').slice(0, 10) || 'sem-data'
      const arr = map.get(day)
      if (arr) arr.push(t)
      else map.set(day, [t])
    }
    return Array.from(map.entries()).map(([date, items]) => ({
      date,
      items,
      net: items.reduce(
        (s, t) => s + (t.type === 'income' ? Number(t.amount || 0) : -Number(t.amount || 0)),
        0
      ),
    }))
  }, [visible])

  const categoryOf = useCallback(
    (t: Transaction) => categories.find((c) => c.id === t.category_id),
    [categories]
  )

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

      {/* EPIC-018 Wave 2: Quick Top Category Chips */}
      {(() => {
        const counts = new Map<string, { name: string; count: number }>()
        for (const t of transactions) {
          const cat = categoryOf(t)
          const name = cat?.name || t.category_name
          if (!name) continue
          const prev = counts.get(name)
          if (prev) prev.count += 1
          else counts.set(name, { name, count: 1 })
        }
        const topCats = Array.from(counts.values())
          .sort((a, b) => b.count - a.count)
          .slice(0, 5)
        if (topCats.length === 0) return null
        return (
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-1.5 flex-wrap" aria-label="Filtros rápidos por categoria">
              {topCats.map((c) => {
                const active = search.trim().toLowerCase() === c.name.toLowerCase()
                return (
                  <button
                    key={c.name}
                    type="button"
                    onClick={() => setSearch(active ? '' : c.name)}
                    className={`px-2.5 py-1 rounded-full text-xs font-semibold border transition ${
                      active
                        ? 'liquid-btn-primary border-transparent'
                        : 'bg-white/50 dark:bg-white/10 border-white/60 dark:border-white/15 text-slate-600 dark:text-slate-300 hover:bg-white/80 dark:hover:bg-white/15'
                    }`}
                  >
                    {c.name} <span className="opacity-70 tabular-nums">({c.count})</span>
                  </button>
                )
              })}
            </div>
            {(search.trim().length > 0 || typeFilter !== 'all') && (
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-semibold bg-blue-500/12 text-blue-700 dark:text-blue-300 border border-blue-500/25">
                <span className="tabular-nums money-value">
                  {visible.length} filtrado(s) · {brl(visible.reduce((acc, t) => acc + Number(t.amount || 0), 0))}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setSearch('')
                    setTypeFilter('all')
                  }}
                  className="underline hover:opacity-80"
                >
                  Limpar
                </button>
              </div>
            )}
          </div>
        )
      })()}

      {/* Resumo do mês — faixa única integrada + barra visual proporcional */}
      <div
        className="glass-card px-4 sm:px-5 py-3 space-y-2.5"
        aria-label="Resumo do mês"
      >
        <div className="flex items-center justify-between gap-3 overflow-x-auto">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Entradas
            </p>
            <p className="text-base sm:text-lg font-bold text-emerald-700 dark:text-emerald-300 money-value whitespace-nowrap">
              {brl(totalIn)}
            </p>
          </div>
          <div className="w-px self-stretch bg-slate-900/8 dark:bg-white/10 shrink-0" aria-hidden="true" />
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Saídas
            </p>
            <p className="text-base sm:text-lg font-bold text-rose-700 dark:text-rose-300 money-value whitespace-nowrap">
              {brl(totalOut)}
            </p>
          </div>
          <div className="w-px self-stretch bg-slate-900/8 dark:bg-white/10 shrink-0" aria-hidden="true" />
          <div className="min-w-0 text-right">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Sobra
            </p>
            <p
              className={`text-base sm:text-lg font-bold money-value whitespace-nowrap ${
                totalIn - totalOut >= 0
                  ? 'text-emerald-700 dark:text-emerald-300'
                  : 'text-rose-700 dark:text-rose-300'
              }`}
            >
              {brl(totalIn - totalOut)}
            </p>
          </div>
        </div>
        {(totalIn > 0 || totalOut > 0) && (() => {
          const sum = totalIn + totalOut
          const inPct = Math.round((totalIn / sum) * 100)
          const outPct = 100 - inPct
          return (
            <div className="flex h-2 w-full rounded-full overflow-hidden bg-slate-200/70 dark:bg-white/10 gap-0.5" aria-hidden="true">
              {inPct > 0 && (
                <div
                  className="h-full bg-gradient-to-r from-emerald-500 to-teal-400 transition-all duration-500"
                  style={{ width: `${inPct}%` }}
                />
              )}
              {outPct > 0 && (
                <div
                  className="h-full bg-gradient-to-r from-rose-500 to-amber-500 transition-all duration-500"
                  style={{ width: `${outPct}%` }}
                />
              )}
            </div>
          )
        })()}
      </div>

      {/* Lista agrupada por dia — painel único contínuo */}
      {loading && visible.length === 0 ? (
        <div className="glass-card overflow-hidden" aria-busy="true" aria-label="Carregando lançamentos">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-16 animate-pulse border-b border-slate-900/5 dark:border-white/5 last:border-0" />
          ))}
        </div>
      ) : visible.length === 0 ? (
        <div className="glass-card p-6 text-center text-sm text-slate-600 dark:text-slate-300">
          Nenhum lançamento em {monthLabel(selectedMonth)}
          {search ? ` para “${search}”` : ''}. Toque em <strong>Novo</strong> ou{' '}
          <strong>Escanear</strong> para adicionar.
        </div>
      ) : (
        <div className="glass-card overflow-hidden">
          {dayGroups.map((group) => (
            <section key={group.date} aria-label={dayLabel(group.date)}>
              <header className="sticky top-0 z-10 flex items-center justify-between gap-3 px-4 sm:px-5 py-2.5 bg-white/75 dark:bg-slate-900/75 backdrop-blur-md border-b border-slate-900/5 dark:border-white/8">
                <h2 className="text-xs sm:text-[13px] font-semibold uppercase tracking-wide text-slate-600 dark:text-slate-300 truncate">
                  {dayLabel(group.date)}
                </h2>
                <span
                  className={`text-xs sm:text-[13px] font-semibold tabular-nums whitespace-nowrap ${
                    group.net >= 0
                      ? 'text-emerald-700 dark:text-emerald-300'
                      : 'text-slate-500 dark:text-slate-400'
                  }`}
                >
                  {group.net >= 0 ? '+' : '−'} {brl(Math.abs(group.net))}
                </span>
              </header>
              <ul className="divide-y divide-slate-900/5 dark:divide-white/5">
                {group.items.map((t) => {
                  const cat = categoryOf(t)
                  const color = t.category_color || cat?.color || '#64748B'
                  const icon = t.category_icon || cat?.icon
                  const meta = [
                    t.category_name || cat?.name,
                    accountName(t.account_id),
                    t.payment_method ? PAYMENT_LABELS[t.payment_method] || t.payment_method : null,
                    t.installment_total ? `Parcela ${t.installment_number}/${t.installment_total}` : null,
                  ].filter(Boolean) as string[]
                  return (
                    <li key={t.id}>
                      <div className="group flex items-center gap-3 px-4 sm:px-5 py-3 transition-colors hover:bg-slate-900/[0.03] dark:hover:bg-white/[0.04] focus-within:bg-slate-900/[0.03] dark:focus-within:bg-white/[0.04]">
                        <button
                          type="button"
                          onClick={() => {
                            setEditing(t)
                            setModalOpen(true)
                          }}
                          aria-label={`Editar ${t.description}`}
                          className="flex flex-1 min-w-0 items-center gap-3 text-left min-h-[44px] rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
                        >
                          <span
                            aria-hidden="true"
                            className="w-10 h-10 shrink-0 rounded-full grid place-items-center text-base font-semibold text-white shadow-sm"
                            style={{ backgroundColor: color }}
                          >
                            {icon || (t.category_name || t.description || '?').charAt(0).toUpperCase()}
                          </span>
                          <span className="flex-1 min-w-0">
                            <span className="block font-medium text-[15px] leading-snug text-slate-900 dark:text-white truncate">
                              {t.description}
                            </span>
                            <span className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-slate-500 dark:text-slate-400">
                              <span className="truncate">{meta.join(' · ') || 'Sem categoria'}</span>
                              <span
                                className={`inline-flex items-center rounded-full px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide ${
                                  t.is_reconciled
                                    ? 'bg-emerald-100/80 text-emerald-800 dark:bg-emerald-400/15 dark:text-emerald-300'
                                    : 'bg-amber-100/80 text-amber-800 dark:bg-amber-400/15 dark:text-amber-300'
                                }`}
                              >
                                {t.is_reconciled ? 'Pago' : 'Previsto'}
                              </span>
                            </span>
                          </span>
                          <span
                            className={`shrink-0 text-[15px] font-semibold tabular-nums money-value ${
                              t.type === 'income'
                                ? 'text-emerald-700 dark:text-emerald-300'
                                : 'text-slate-900 dark:text-white'
                            }`}
                          >
                            {t.type === 'income' ? '+' : '−'} {brl(Number(t.amount))}
                          </span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(t)}
                          aria-label={`Excluir ${t.description}`}
                          className="shrink-0 w-9 h-9 grid place-items-center rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/30 sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100 transition"
                        >
                          <Trash2 className="w-4 h-4" aria-hidden="true" />
                        </button>
                      </div>
                    </li>
                  )
                })}
              </ul>
            </section>
          ))}
        </div>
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
