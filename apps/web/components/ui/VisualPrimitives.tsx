'use client'

import React from 'react'

export interface CircularProgressRingProps {
  percentage: number
  size?: number
  strokeWidth?: number
  color?: string
  trackClassName?: string
  label?: React.ReactNode
  ariaLabel?: string
}

/**
 * Lightweight SVG circular progress ring (zero layout thrash, GPU-friendly).
 */
export function CircularProgressRing({
  percentage,
  size = 56,
  strokeWidth = 6,
  color = '#0071E3',
  trackClassName = 'text-slate-200/80 dark:text-white/10',
  label,
  ariaLabel,
}: CircularProgressRingProps) {
  const clamped = Math.max(0, Math.min(100, Math.round(percentage)))
  const radius = (size - strokeWidth) / 2
  const circumference = 2 * Math.PI * radius
  const dashOffset = circumference - (clamped / 100) * circumference

  return (
    <div
      className="relative inline-flex items-center justify-center shrink-0"
      style={{ width: size, height: size }}
      role="progressbar"
      aria-valuenow={clamped}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={ariaLabel || `${clamped}%`}
    >
      <svg width={size} height={size} className="-rotate-90" aria-hidden="true">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="currentColor"
          className={trackClassName}
          strokeWidth={strokeWidth}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          style={{ transition: 'stroke-dashoffset 500ms cubic-bezier(0.22, 1, 0.36, 1)' }}
        />
      </svg>
      <span className="absolute text-[11px] font-extrabold tabular-nums text-slate-900 dark:text-white">
        {label ?? `${clamped}%`}
      </span>
    </div>
  )
}

/**
 * Decorative metallic EMV chip for stylized credit card headers.
 */
export function CardChipSvg({ className = 'w-9 h-7' }: { className?: string }) {
  return (
    <svg viewBox="0 0 42 32" fill="none" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="mony-emv-gold" x1="0" y1="0" x2="42" y2="32" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#FDE68A" />
          <stop offset="50%" stopColor="#F59E0B" />
          <stop offset="100%" stopColor="#D97706" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="40" height="30" rx="6" fill="url(#mony-emv-gold)" fillOpacity="0.92" stroke="white" strokeOpacity="0.45" />
      <path d="M1 12H14M28 12H41M1 20H14M28 20H41M14 1V31M28 1V31" stroke="#92400E" strokeOpacity="0.45" strokeWidth="1.2" />
    </svg>
  )
}
