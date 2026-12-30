'use client'

import React from 'react'
import { AlertCircle, RefreshCw } from 'lucide-react'

export interface ErrorStateCardProps {
  title?: string
  description: string
  onRetry?: () => void
  retryLabel?: string
  className?: string
}

/**
 * Shared Apple Liquid Glass error state card with consistent retry CTA (EPIC-019 Wave 1).
 */
export function ErrorStateCard({
  title = 'Algo não saiu como esperado',
  description,
  onRetry,
  retryLabel = 'Tentar novamente',
  className = '',
}: ErrorStateCardProps) {
  return (
    <div
      role="alert"
      className={`glass-panel py-8 px-6 flex flex-col items-center justify-center text-center gap-3 border border-rose-400/40 ${className}`}
    >
      <span
        className="w-11 h-11 rounded-2xl bg-rose-500/15 text-rose-600 dark:text-rose-400 flex items-center justify-center"
        aria-hidden="true"
      >
        <AlertCircle className="w-5 h-5" />
      </span>
      <div className="space-y-1 max-w-md">
        <h3 className="text-base font-bold text-slate-900 dark:text-white">{title}</h3>
        <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
          {description}
        </p>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="liquid-btn liquid-btn-primary px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold inline-flex items-center gap-1.5 mt-1"
        >
          <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
          {retryLabel}
        </button>
      )}
    </div>
  )
}
