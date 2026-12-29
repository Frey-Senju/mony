'use client'

import React, { useState, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { X, Sparkles } from 'lucide-react'
import { fetchAutoCategory } from '@/lib/api/insights'

interface Account {
  id: string
  name: string
}

interface Category {
  id: string
  name: string
  color: string
  icon?: string
}

interface Transaction {
  id: string
  account_id: string
  description: string
  amount: number
  type: 'income' | 'expense'
  transaction_date: string
  merchant_name?: string
  is_reconciled: boolean
  currency: string
  notes?: string
  category_id?: string
  payment_method?: string | null
}

export interface TransactionModalProps {
  transaction?: Transaction
  isOpen: boolean
  onClose: () => void
  onSave: (data: Partial<Transaction>) => Promise<void>
  accounts: Account[]
  loading?: boolean
  categories?: Category[]
}

export function TransactionModal({
  transaction,
  isOpen,
  onClose,
  onSave,
  accounts,
  loading = false,
  categories = [],
}: TransactionModalProps) {
  const [formData, setFormData] = useState<Partial<Transaction>>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [isSaving, setIsSaving] = useState(false)
  const [suggestion, setSuggestion] = useState<{ name: string; confidence: 'high' | 'low' } | null>(null)
  const suggestionDismissed = useRef(false)

  useEffect(() => {
    if (transaction) {
      setFormData(transaction)
    } else {
      setFormData({
        account_id: accounts.length > 0 ? accounts[0].id : '',
        type: 'expense',
        currency: 'BRL',
      })
    }
    setErrors({})
    setSuggestion(null)
    suggestionDismissed.current = false
  }, [transaction, isOpen, accounts])

  useEffect(() => {
    const desc = formData.description?.trim() ?? ''
    if (desc.length < 3 || transaction || suggestionDismissed.current) return

    const timer = setTimeout(async () => {
      try {
        const raw = typeof window !== 'undefined' ? localStorage.getItem('mony_tokens') : null
        const token = raw ? (JSON.parse(raw).access_token ?? null) : null
        if (!token) return
        const merchant = formData.merchant_name?.trim()
        const result = await fetchAutoCategory(token, desc, merchant)
        if (result.category && result.confidence !== 'none') {
          const matched = categories.find(
            (c) => c.name.toLowerCase() === result.category!.toLowerCase()
          )
          if (matched) setSuggestion({ name: result.category!, confidence: result.confidence as 'high' | 'low' })
          else setSuggestion(null)
        } else {
          setSuggestion(null)
        }
      } catch { /* silently ignore */ }
    }, 600)

    return () => clearTimeout(timer)
  }, [formData.description, formData.merchant_name, categories, transaction])

  const acceptSuggestion = () => {
    if (!suggestion) return
    const matched = categories.find((c) => c.name.toLowerCase() === suggestion.name.toLowerCase())
    if (matched) setFormData((prev) => ({ ...prev, category_id: matched.id }))
    setSuggestion(null)
    suggestionDismissed.current = true
  }

  const dismissSuggestion = () => {
    setSuggestion(null)
    suggestionDismissed.current = true
  }

  const handleChange = (
    e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>
  ) => {
    const { name, value } = e.target
    setFormData((prev) => ({
      ...prev,
      [name]: value,
    }))
    if (errors[name]) {
      setErrors((prev) => ({
        ...prev,
        [name]: '',
      }))
    }
  }

  const validateForm = () => {
    const newErrors: Record<string, string> = {}

    if (!formData.account_id) {
      newErrors.account_id = 'Conta é obrigatória'
    }

    if (!formData.description?.trim()) {
      newErrors.description = 'Descrição é obrigatória'
    }

    if (!formData.amount || formData.amount <= 0) {
      newErrors.amount = 'Valor deve ser maior que zero'
    }

    if (!formData.transaction_date) {
      newErrors.transaction_date = 'Data é obrigatória'
    }

    setErrors(newErrors)
    return Object.keys(newErrors).length === 0
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()

    if (!validateForm()) {
      return
    }

    setIsSaving(true)
    try {
      const dataToSave: Partial<Transaction> = {
        account_id: formData.account_id,
        description: formData.description,
        amount: formData.amount,
        type: formData.type,
        transaction_date: formData.transaction_date,
        merchant_name: formData.merchant_name,
        notes: formData.notes,
        currency: formData.currency,
        category_id: formData.category_id,
        payment_method: formData.payment_method || undefined,
      }

      await onSave(dataToSave)
      onClose()
    } catch (error) {
      setErrors({
        submit: error instanceof Error ? error.message : 'Erro ao salvar transação',
      })
    } finally {
      setIsSaving(false)
    }
  }

  const panelRef = useRef<HTMLDivElement>(null)

  // Overlay real: portal no body (ancestrais com transform/filter quebram o
  // `fixed` e faziam o formulário abrir no meio da página), trava de rolagem,
  // foco preso no painel e devolução do foco ao item que abriu ao fechar.
  useEffect(() => {
    if (!isOpen) return
    const previouslyFocused = document.activeElement as HTMLElement | null
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    const panel = panelRef.current
    const focusables = () =>
      panel?.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled])'
      )
    const first = focusables()?.[1] ?? focusables()?.[0]
    first?.focus()

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose()
        return
      }
      if (e.key !== 'Tab') return
      const items = focusables()
      if (!items || items.length === 0) return
      const firstEl = items[0]
      const lastEl = items[items.length - 1]
      if (e.shiftKey && document.activeElement === firstEl) {
        e.preventDefault()
        lastEl.focus()
      } else if (!e.shiftKey && document.activeElement === lastEl) {
        e.preventDefault()
        firstEl.focus()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = prevOverflow
      previouslyFocused?.focus?.()
    }
  }, [isOpen, onClose])

  if (!isOpen) {
    return null
  }

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-stretch justify-end"
      role="dialog"
      aria-modal="true"
      aria-labelledby="transaction-modal-title"
    >
      <button
        type="button"
        aria-label="Fechar"
        onClick={onClose}
        className="absolute inset-0 bg-slate-950/45 backdrop-blur-sm cursor-default mony-backdrop-in"
      />
      <div
        ref={panelRef}
        className="tx-drawer-panel glass-modal relative w-full sm:max-w-md h-full overflow-y-auto rounded-none shadow-2xl"
      >
        {/* Header (EPIC-019 Wave 2: Semantic color tint by transaction type) */}
        <div
          className={`flex items-center justify-between p-6 border-b sticky top-0 backdrop-blur-md transition-colors ${
            formData.type === 'income'
              ? 'bg-emerald-50/85 dark:bg-emerald-950/75 border-emerald-200/70 dark:border-emerald-800/40'
              : 'bg-rose-50/80 dark:bg-slate-900/85 border-rose-200/60 dark:border-white/10'
          }`}
        >
          <div className="flex items-center gap-2.5">
            <h2 id="transaction-modal-title" className="text-xl font-semibold text-slate-900 dark:text-slate-100">
              {transaction ? 'Editar Transação' : 'Nova Transação'}
            </h2>
            <span
              className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider ${
                formData.type === 'income'
                  ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                  : 'bg-rose-500/15 text-rose-700 dark:text-rose-300'
              }`}
            >
              {formData.type === 'income' ? 'Receita' : 'Despesa'}
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar modal"
            className="p-1 rounded-lg text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
          >
            <X className="w-6 h-6" aria-hidden="true" />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {errors.submit && (
            <div className="p-3 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded text-red-700 dark:text-red-300 text-sm">
              {errors.submit}
            </div>
          )}

          {/* Account */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              Conta *
            </label>
            <select
              name="account_id"
              value={formData.account_id || ''}
              onChange={handleChange}
              className={`w-full px-4 py-2 rounded border ${
                errors.account_id
                  ? 'border-red-500 bg-red-50 dark:bg-red-900/20'
                  : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-800'
              } text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500`}
              disabled={isSaving}
            >
              <option value="">Selecione uma conta</option>
              {accounts.map((account) => (
                <option key={account.id} value={account.id}>
                  {account.name}
                </option>
              ))}
            </select>
            {errors.account_id && (
              <p className="text-red-600 dark:text-red-400 text-sm mt-1">
                {errors.account_id}
              </p>
            )}
          </div>

          {/* Description */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              Descrição *
            </label>
            <input
              type="text"
              name="description"
              value={formData.description || ''}
              onChange={handleChange}
              placeholder="Ex: Café na Starbucks"
              className={`w-full px-4 py-2 rounded border ${
                errors.description
                  ? 'border-red-500 bg-red-50 dark:bg-red-900/20'
                  : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-800'
              } text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500`}
              disabled={isSaving}
            />
            {errors.description && (
              <p className="text-red-600 dark:text-red-400 text-sm mt-1">
                {errors.description}
              </p>
            )}
            {suggestion && !formData.category_id && (
              <div className="flex items-center gap-2 mt-1.5 px-3 py-1.5 bg-blue-50 dark:bg-blue-900/20 rounded border border-blue-200 dark:border-blue-800">
                <Sparkles className="w-3.5 h-3.5 text-blue-500 flex-shrink-0" />
                <span className="text-xs text-blue-700 dark:text-blue-300 flex-1">
                  Sugestão: <span className="font-medium">{suggestion.name}</span>
                  {suggestion.confidence === 'high' ? ' · alta confiança' : ''}
                </span>
                <button
                  type="button"
                  onClick={acceptSuggestion}
                  className="text-xs font-semibold text-blue-600 dark:text-blue-400 hover:underline"
                >
                  Aceitar
                </button>
                <button
                  type="button"
                  onClick={dismissSuggestion}
                  className="text-xs text-slate-400 hover:text-slate-600 dark:hover:text-slate-300"
                >
                  Ignorar
                </button>
              </div>
            )}
          </div>

          {/* Amount */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              Valor (R$) *
            </label>
            <input
              type="number"
              name="amount"
              value={formData.amount || ''}
              onChange={handleChange}
              placeholder="0.00"
              step="0.01"
              min="0"
              className={`w-full px-4 py-2 rounded border ${
                errors.amount
                  ? 'border-red-500 bg-red-50 dark:bg-red-900/20'
                  : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-800'
              } text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500`}
              disabled={isSaving}
            />
            {errors.amount && (
              <p className="text-red-600 dark:text-red-400 text-sm mt-1">
                {errors.amount}
              </p>
            )}
          </div>

          {/* Type */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              Tipo *
            </label>
            <select
              name="type"
              value={formData.type || 'expense'}
              onChange={handleChange}
              className="w-full px-4 py-2 rounded border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
              disabled={isSaving}
            >
              <option value="expense">Despesa</option>
              <option value="income">Receita</option>
            </select>
          </div>

          {/* Payment Method */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              Forma de Pagamento (Opcional)
            </label>
            <select
              name="payment_method"
              value={formData.payment_method || ''}
              onChange={handleChange}
              className="w-full px-4 py-2 rounded border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
              disabled={isSaving}
            >
              <option value="">Não informado</option>
              <option value="credit_card">Cartão de Crédito</option>
              <option value="debit_card">Cartão de Débito</option>
              <option value="pix">PIX</option>
              <option value="boleto">Boleto</option>
              <option value="bank_transfer">Transferência</option>
              <option value="cash">Dinheiro</option>
              <option value="other">Outro</option>
            </select>
          </div>

          {/* Category */}
          {categories.length > 0 && (
            <div>
              <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
                Categoria (Opcional)
              </label>
              <div className="space-y-2">
                {categories.map((cat) => (
                  <label
                    key={cat.id}
                    className="flex items-center gap-3 p-2 rounded cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800"
                  >
                    <input
                      type="radio"
                      name="category_id"
                      value={cat.id}
                      checked={formData.category_id === cat.id}
                      onChange={handleChange}
                      className="rounded-full"
                      disabled={isSaving}
                    />
                    <span className="text-lg">{cat.icon}</span>
                    <span className="text-sm text-slate-700 dark:text-slate-300">
                      {cat.name}
                    </span>
                  </label>
                ))}
              </div>
            </div>
          )}

          {/* Transaction Date */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              Data *
            </label>
            <input
              type="date"
              name="transaction_date"
              value={formData.transaction_date || ''}
              onChange={handleChange}
              className={`w-full px-4 py-2 rounded border ${
                errors.transaction_date
                  ? 'border-red-500 bg-red-50 dark:bg-red-900/20'
                  : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-800'
              } text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500`}
              disabled={isSaving}
            />
            {errors.transaction_date && (
              <p className="text-red-600 dark:text-red-400 text-sm mt-1">
                {errors.transaction_date}
              </p>
            )}
          </div>

          {/* Merchant Name */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              Comerciante (Opcional)
            </label>
            <input
              type="text"
              name="merchant_name"
              value={formData.merchant_name || ''}
              onChange={handleChange}
              placeholder="Ex: Starbucks Coffee"
              className="w-full px-4 py-2 rounded border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
              disabled={isSaving}
            />
          </div>

          {/* Notes */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              Notas (Opcional)
            </label>
            <textarea
              name="notes"
              value={formData.notes || ''}
              onChange={handleChange}
              placeholder="Observações adicionais..."
              rows={3}
              className="w-full px-4 py-2 rounded border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
              disabled={isSaving}
            />
          </div>

          {/* Buttons */}
          <div className="flex gap-3 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 px-4 py-2 rounded border border-slate-200 dark:border-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              disabled={isSaving}
            >
              Cancelar
            </button>
            <button
              type="submit"
              className="flex-1 px-4 py-2 rounded bg-blue-600 text-white hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed font-medium"
              disabled={isSaving || loading}
            >
              {isSaving ? 'Salvando...' : 'Salvar'}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  )
}
