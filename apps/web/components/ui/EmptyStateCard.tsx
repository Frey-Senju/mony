'use client'

import React from 'react'
import Link from 'next/link'
import { EmptyAnalyticsIllustration } from '@/components/dashboard/DashboardIllustrations'

export interface EmptyStateCardProps {
  title: string
  description: string
  actionLabel?: string
  actionHref?: string
  onAction?: () => void
  illustration?: React.ReactNode
  className?: string
}

/**
 * Shared Apple Liquid Glass empty state component with bespoke vector illustration.
 * Reused across dashboard & settings modules for consistent visual polish.
 */
export function EmptyStateCard({
  title,
  description,
  actionLabel,
  actionHref,
  onAction,
  illustration,
  className = '',
}: EmptyStateCardProps) {
  return (
    <div
      className={`glass-panel py-10 px-6 flex flex-col items-center justify-center text-center gap-3 ${className}`}
    >
      <div className="opacity-95">{illustration ?? <EmptyAnalyticsIllustration className="w-32 h-24" />}</div>
      <div className="space-y-1 max-w-md">
        <h3 className="text-base font-bold text-slate-900 dark:text-white">{title}</h3>
        <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
          {description}
        </p>
      </div>
      {actionLabel && actionHref && (
        <Link
          href={actionHref}
          className="liquid-btn liquid-btn-primary px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold mt-1"
        >
          {actionLabel}
        </Link>
      )}
      {actionLabel && !actionHref && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="liquid-btn liquid-btn-primary px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold mt-1"
        >
          {actionLabel}
        </button>
      )}
    </div>
  )
}
