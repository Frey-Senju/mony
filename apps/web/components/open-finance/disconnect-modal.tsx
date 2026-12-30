'use client'

import { useEffect } from 'react'
import { X } from 'lucide-react'
import { LinkedAccount } from '@/lib/api/open-finance'

interface DisconnectModalProps {
  account: LinkedAccount | null
  onConfirm: () => void
  onCancel: () => void
  loading?: boolean
}

export function DisconnectModal({ account, onConfirm, onCancel, loading }: DisconnectModalProps) {
  useEffect(() => {
    if (!account) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !loading) onCancel()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [account, loading, onCancel])

  if (!account) return null

  return (
    <div
      className="fixed inset-0 bg-slate-950/45 backdrop-blur-sm flex items-center justify-center z-50 p-4"
      role="dialog"
      aria-modal="true"
      onClick={() => !loading && onCancel()}
    >
      <div
        className="glass-modal max-w-sm w-full p-6 space-y-4"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">
            Desvincular conta
          </h2>
          <button
            type="button"
            onClick={onCancel}
            disabled={loading}
            aria-label="Fechar modal de desvinculação"
            className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 dark:hover:text-white hover:bg-white/60 dark:hover:bg-white/10 transition disabled:opacity-50"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <p className="text-sm text-slate-600 dark:text-slate-300">
          Tem certeza que deseja desvincular a conta de{' '}
          <strong className="text-slate-900 dark:text-white">{account.institution_name}</strong>
          {account.account_number_last4 && ` (•••• ${account.account_number_last4})`}?
          As transações históricas já importadas serão mantidas.
        </p>
        <div className="flex gap-2 justify-end pt-1">
          <button
            type="button"
            onClick={onCancel}
            disabled={loading}
            className="liquid-btn liquid-btn-glass px-4 py-2 rounded-xl text-xs font-semibold disabled:opacity-50"
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={loading}
            className="px-4 py-2 text-xs font-semibold bg-rose-600 text-white rounded-xl hover:bg-rose-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {loading ? 'Removendo...' : 'Desvincular'}
          </button>
        </div>
      </div>
    </div>
  )
}
