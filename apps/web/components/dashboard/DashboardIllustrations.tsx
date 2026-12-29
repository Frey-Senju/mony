'use client'

import React from 'react'
import type { LiquidityHealthStatus } from '@/lib/dashboard/unifiedMetrics'

/**
 * Bespoke Apple Liquid Glass SVG illustrations for the Mony Initial Dashboard.
 * Purely decorative (aria-hidden), lightweight, and harmonized for light & dark themes.
 */

export function BankVaultIllustration({ className = 'w-24 h-24' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 140 120"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="mony-bank-glow" x1="12" y1="10" x2="128" y2="112" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0071E3" stopOpacity="0.32" />
          <stop offset="55%" stopColor="#10B981" stopOpacity="0.28" />
          <stop offset="100%" stopColor="#38BDF8" stopOpacity="0.18" />
        </linearGradient>
        <linearGradient id="mony-bank-card1" x1="20" y1="26" x2="112" y2="92" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0071E3" />
          <stop offset="100%" stopColor="#0EA5E9" />
        </linearGradient>
        <linearGradient id="mony-bank-card2" x1="34" y1="42" x2="122" y2="104" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#10B981" />
          <stop offset="100%" stopColor="#14B8A6" />
        </linearGradient>
      </defs>

      {/* Soft ambient orb */}
      <circle cx="74" cy="60" r="48" fill="url(#mony-bank-glow)" />

      {/* Open Finance orbital sync ring */}
      <ellipse
        cx="72"
        cy="62"
        rx="56"
        ry="24"
        transform="rotate(-14 72 62)"
        stroke="#0EA5E9"
        strokeOpacity="0.38"
        strokeWidth="1.6"
        strokeDasharray="5 5"
      />

      {/* Back bank card */}
      <g transform="rotate(-7 64 56)">
        <rect x="20" y="26" width="84" height="52" rx="13" fill="url(#mony-bank-card1)" fillOpacity="0.88" />
        <rect x="20.75" y="26.75" width="82.5" height="50.5" rx="12.25" stroke="white" strokeOpacity="0.45" strokeWidth="1.5" />
        <rect x="30" y="38" width="18" height="12" rx="3.5" fill="white" fillOpacity="0.35" />
        <rect x="30" y="59" width="38" height="5" rx="2.5" fill="white" fillOpacity="0.55" />
        <circle cx="88" cy="44" r="6" fill="white" fillOpacity="0.28" />
      </g>

      {/* Front unified vault card */}
      <g transform="rotate(4 80 72)">
        <rect x="36" y="44" width="86" height="54" rx="14" fill="url(#mony-bank-card2)" />
        <rect x="36.75" y="44.75" width="84.5" height="52.5" rx="13.25" stroke="white" strokeOpacity="0.55" strokeWidth="1.5" />
        {/* Bank columns icon */}
        <path
          d="M52 63L61 57L70 63H52Z"
          fill="white"
          fillOpacity="0.92"
        />
        <rect x="54" y="65" width="3" height="9" rx="1.2" fill="white" fillOpacity="0.85" />
        <rect x="59.5" y="65" width="3" height="9" rx="1.2" fill="white" fillOpacity="0.85" />
        <rect x="65" y="65" width="3" height="9" rx="1.2" fill="white" fillOpacity="0.85" />
        <rect x="52" y="75.5" width="18" height="2.5" rx="1.25" fill="white" fillOpacity="0.92" />

        {/* Mini balance lines */}
        <rect x="78" y="61" width="32" height="5.5" rx="2.75" fill="white" fillOpacity="0.9" />
        <rect x="78" y="70" width="22" height="4.5" rx="2.25" fill="white" fillOpacity="0.55" />
      </g>

      {/* Live Open Finance pulse node */}
      <circle cx="118" cy="34" r="9" fill="#10B981" fillOpacity="0.22" />
      <circle cx="118" cy="34" r="4.5" fill="#10B981" stroke="white" strokeWidth="1.5" />
    </svg>
  )
}

export function CommitmentShieldIllustration({ className = 'w-24 h-24' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 140 120"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="mony-commit-glow" x1="16" y1="12" x2="124" y2="112" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#F43F5E" stopOpacity="0.28" />
          <stop offset="55%" stopColor="#F59E0B" stopOpacity="0.24" />
          <stop offset="100%" stopColor="#6366F1" stopOpacity="0.20" />
        </linearGradient>
        <linearGradient id="mony-commit-sheet" x1="28" y1="20" x2="108" y2="100" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#6366F1" />
          <stop offset="100%" stopColor="#8B5CF6" />
        </linearGradient>
        <linearGradient id="mony-commit-badge" x1="76" y1="54" x2="120" y2="102" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#F43F5E" />
          <stop offset="100%" stopColor="#F59E0B" />
        </linearGradient>
      </defs>

      <circle cx="70" cy="60" r="48" fill="url(#mony-commit-glow)" />

      {/* Calendar / invoice glass sheet */}
      <rect x="26" y="22" width="76" height="76" rx="16" fill="url(#mony-commit-sheet)" fillOpacity="0.9" />
      <rect x="26.75" y="22.75" width="74.5" height="74.5" rx="15.25" stroke="white" strokeOpacity="0.5" strokeWidth="1.5" />

      {/* Calendar header bar */}
      <rect x="26" y="22" width="76" height="20" rx="16" fill="white" fillOpacity="0.18" />
      <circle cx="44" cy="32" r="3" fill="white" fillOpacity="0.8" />
      <circle cx="84" cy="32" r="3" fill="white" fillOpacity="0.8" />

      {/* Checklist rows */}
      <rect x="38" y="51" width="10" height="10" rx="3" fill="white" fillOpacity="0.88" />
      <rect x="53" y="53.5" width="34" height="5" rx="2.5" fill="white" fillOpacity="0.82" />

      <rect x="38" y="67" width="10" height="10" rx="3" fill="white" fillOpacity="0.48" />
      <rect x="53" y="69.5" width="26" height="5" rx="2.5" fill="white" fillOpacity="0.6" />

      <rect x="38" y="83" width="44" height="4.5" rx="2.25" fill="white" fillOpacity="0.35" />

      {/* Shield / commitment badge */}
      <path
        d="M99 54L118 61.5V77C118 89.2 109.9 98.9 99 102.5C88.1 98.9 80 89.2 80 77V61.5L99 54Z"
        fill="url(#mony-commit-badge)"
        stroke="white"
        strokeOpacity="0.7"
        strokeWidth="1.6"
      />
      <path
        d="M92.5 78.5L97 83L106 73"
        stroke="white"
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

export function LiquidityMoodIllustration({
  status,
  className = 'w-28 h-24',
}: {
  status: LiquidityHealthStatus
  className?: string
}) {
  const palette =
    status === 'healthy'
      ? { a: '#10B981', b: '#0EA5E9', soft: '#10B981' }
      : status === 'tight'
        ? { a: '#F59E0B', b: '#FB923C', soft: '#F59E0B' }
        : { a: '#F43F5E', b: '#EC4899', soft: '#F43F5E' }

  const gradId = `mony-mood-${status}`

  return (
    <svg
      viewBox="0 0 150 110"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradId} x1="18" y1="14" x2="134" y2="98" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={palette.a} />
          <stop offset="100%" stopColor={palette.b} />
        </linearGradient>
      </defs>

      <circle cx="75" cy="56" r="44" fill={palette.soft} fillOpacity="0.16" />
      <circle cx="75" cy="56" r="30" fill={palette.soft} fillOpacity="0.12" />

      {/* Horizon wave */}
      <path
        d="M20 76C36 62 52 84 74 66C96 48 112 68 132 50"
        stroke={`url(#${gradId})`}
        strokeWidth="4"
        strokeLinecap="round"
      />

      {/* Floating glass emblem */}
      <rect
        x="48"
        y="24"
        width="54"
        height="42"
        rx="14"
        fill={`url(#${gradId})`}
        fillOpacity="0.92"
        stroke="white"
        strokeOpacity="0.65"
        strokeWidth="1.5"
      />

      {status === 'healthy' && (
        <path
          d="M64 46L72 54L87 37"
          stroke="white"
          strokeWidth="4"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {status === 'tight' && (
        <>
          <path d="M62 49H88" stroke="white" strokeWidth="3.5" strokeLinecap="round" />
          <circle cx="75" cy="39" r="4.5" fill="white" />
        </>
      )}
      {status === 'deficit' && (
        <>
          <path d="M75 35V47" stroke="white" strokeWidth="4" strokeLinecap="round" />
          <circle cx="75" cy="54" r="2.6" fill="white" />
        </>
      )}

      {/* Spark dots */}
      <circle cx="116" cy="28" r="4" fill={palette.a} fillOpacity="0.65" />
      <circle cx="32" cy="38" r="3" fill={palette.b} fillOpacity="0.55" />
    </svg>
  )
}

export function EmptyAnalyticsIllustration({ className = 'w-28 h-20' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 140 96"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <rect x="16" y="14" width="108" height="68" rx="16" fill="#0071E3" fillOpacity="0.08" stroke="#0071E3" strokeOpacity="0.2" strokeWidth="1.5" />
      <rect x="34" y="48" width="14" height="22" rx="5" fill="#0071E3" fillOpacity="0.35" />
      <rect x="56" y="36" width="14" height="34" rx="5" fill="#10B981" fillOpacity="0.45" />
      <rect x="78" y="42" width="14" height="28" rx="5" fill="#6366F1" fillOpacity="0.4" />
      <rect x="100" y="28" width="14" height="42" rx="5" fill="#0EA5E9" fillOpacity="0.55" />
    </svg>
  )
}
