'use client'

import React from 'react'
import { Moon, Sun } from 'lucide-react'
import { useAppearance } from '@/app/_theme/provider'

/**
 * Compact Apple Liquid Glass Light/Dark theme toggle for public & auth pages (EPIC-021 Wave 1).
 */
export function ThemeToggleButton({ className = '' }: { className?: string }) {
  const { resolvedTheme, updateSettings } = useAppearance()
  const isDark = resolvedTheme === 'dark'

  return (
    <button
      type="button"
      onClick={() => updateSettings({ colorScheme: isDark ? 'light' : 'dark' })}
      aria-label={isDark ? 'Alternar para modo claro' : 'Alternar para modo escuro'}
      title={isDark ? 'Modo claro' : 'Modo escuro'}
      className={`liquid-btn liquid-btn-glass min-w-[38px] min-h-[38px] px-2.5 rounded-xl inline-flex items-center justify-center gap-1.5 text-xs font-semibold shrink-0 ${className}`}
    >
      {isDark ? (
        <Sun className="w-4 h-4 text-amber-400" aria-hidden="true" />
      ) : (
        <Moon className="w-4 h-4 text-slate-700" aria-hidden="true" />
      )}
      <span className="hidden sm:inline">{isDark ? 'Claro' : 'Escuro'}</span>
    </button>
  )
}
