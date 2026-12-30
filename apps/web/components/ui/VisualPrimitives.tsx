'use client'

import React, { useEffect, useRef, useState } from 'react'

export interface AnimatedNumberProps {
  value: number
  formatter: (v: number) => string
  durationMs?: number
  className?: string
}

/**
 * 60 FPS GPU-friendly numeric interpolator (EPIC-018 Wave 1).
 * Renders the exact initial value immediately (SSR & test safe) and smoothly
 * eases on subsequent updates unless motion is disabled.
 */
export function AnimatedNumber({
  value,
  formatter,
  durationMs = 320,
  className,
}: AnimatedNumberProps) {
  const [display, setDisplay] = useState(value)
  const prevRef = useRef(value)
  const rafRef = useRef<number | null>(null)

  useEffect(() => {
    const from = prevRef.current
    const to = Number.isFinite(value) ? value : 0
    if (from === to) return

    const motionOff =
      typeof document !== 'undefined' &&
      (document.documentElement.getAttribute('data-motion') === 'off' ||
        window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)

    if (motionOff || typeof requestAnimationFrame === 'undefined' || durationMs <= 0) {
      prevRef.current = to
      setDisplay(to)
      return
    }

    const start = performance.now()
    const step = (now: number) => {
      const elapsed = now - start
      const t = Math.min(1, elapsed / durationMs)
      // easeOutCubic
      const eased = 1 - Math.pow(1 - t, 3)
      const current = from + (to - from) * eased
      setDisplay(t < 1 ? current : to)
      if (t < 1) {
        rafRef.current = requestAnimationFrame(step)
      } else {
        prevRef.current = to
      }
    }

    rafRef.current = requestAnimationFrame(step)
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current)
      prevRef.current = to
    }
  }, [value, durationMs])

  return <span className={className}>{formatter(display)}</span>
}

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
 * Shared dark/light legible Recharts Tooltip contentStyle (EPIC-021 Wave 1).
 */
export const GLASS_TOOLTIP_STYLE: React.CSSProperties = {
  borderRadius: '12px',
  border: '1px solid rgba(255, 255, 255, 0.22)',
  background: 'rgba(15, 23, 42, 0.92)',
  color: '#f8fafc',
  fontSize: '12px',
  boxShadow: '0 10px 28px rgba(0, 0, 0, 0.32)',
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
