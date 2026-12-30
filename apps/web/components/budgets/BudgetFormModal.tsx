'use client'

import React, { useEffect, useState } from 'react'
import { X } from 'lucide-react'
import type { Budget } from '@/hooks/useBudgets'

interface BudgetFormModalProps {
  open: boolean
  editingBudget?: Budget | null
  onClose: () => void
  onSubmit: (data: { category: string; limit_amount: number }) => Promise<void>
}

export function BudgetFormModal({ open, editingBudget, onClose, onSubmit }: BudgetFormModalProps) {
  const [category, setCategory] = useState('')
  const [limitAmount, setLimitAmount] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (editingBudget) {
      setCategory(editingBudget.category)
      setLimitAmount(String(editingBudget.limit_amount))
    } else {
      setCategory('')
      setLimitAmount('')
    }
    setError(null)
  }, [editingBudget, open])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open) return null

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const amount = parseFloat(limitAmount)
    if (!category.trim() || isNaN(amount) || amount <= 0) {
      setError('Preencha todos os campos corretamente')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await onSubmit({ category: category.trim(), limit_amount: amount })
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao salvar budget')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 backdrop-blur-sm p-4"
      role="dialog"
      aria-modal="true"
      onClick={onClose}
    >
      <div
        className="glass-modal w-full max-w-md p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">
            {editingBudget ? 'Editar Budget' : 'Novo Budget'}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar modal de budget"
            className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 dark:hover:text-white hover:bg-white/60 dark:hover:bg-white/10 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Categoria
            </label>
            <input
              type="text"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              disabled={!!editingBudget}
              placeholder="Ex: Alimentação"
              className="input-base text-sm disabled:opacity-50"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Limite mensal (R$)
            </label>
            <input
              type="number"
              value={limitAmount}
              onChange={(e) => setLimitAmount(e.target.value)}
              min="0.01"
              step="0.01"
              placeholder="500.00"
              className="input-base text-sm"
            />
          </div>

          {error && <p className="text-sm text-rose-600 dark:text-rose-400">{error}</p>}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="liquid-btn liquid-btn-glass px-4 py-2 rounded-xl text-sm font-semibold"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="liquid-btn liquid-btn-primary px-5 py-2 rounded-xl text-sm font-semibold disabled:opacity-50"
            >
              {submitting ? 'Salvando...' : editingBudget ? 'Salvar' : 'Criar'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
