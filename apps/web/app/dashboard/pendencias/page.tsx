'use client'

import React from 'react'
import Link from 'next/link'
import { Landmark } from 'lucide-react'
import { PrivateRoute } from '@/components/auth/PrivateRoute'
import { OpenFinanceApprovalAndClean } from '@/components/open-finance/OpenFinanceApprovalAndClean'
import { useAuth } from '@/stores/auth/useAuth'

export default function PendenciasPage() {
  return (
    <PrivateRoute>
      <PendenciasContent />
    </PrivateRoute>
  )
}

function PendenciasContent() {
  const auth = useAuth()
  const token = auth.tokens?.access_token

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4 lg:py-8 space-y-4 lg:space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-slate-900 dark:text-white tracking-tight">
            Pendências
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-300 mt-1">
            Lançamentos do Open Finance aguardando sua aprovação. Nada entra nos seus gastos sem
            você aprovar.
          </p>
        </div>
        <Link
          href="/settings/connections"
          className="liquid-btn liquid-btn-glass inline-flex items-center gap-2 px-3.5 min-h-[44px] rounded-xl text-sm font-medium"
        >
          <Landmark className="w-4 h-4 text-blue-600 dark:text-blue-400" aria-hidden="true" />
          Bancos conectados
        </Link>
      </header>

      <OpenFinanceApprovalAndClean token={token} />
    </div>
  )
}
