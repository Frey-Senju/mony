'use client'

import React, { useEffect, useState } from 'react'
import { Download, Share, Smartphone, X } from 'lucide-react'

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

export interface PwaInstallPromptProps {
  collapsed?: boolean
  /**
   * menu: item de menu (sidebar desktop / drawer "Mais" no mobile).
   * banner: cartão dispensável no Início mobile — nunca bloqueia o uso no navegador.
   */
  variant?: 'menu' | 'banner'
}

const DISMISS_KEY = 'mony_pwa_install_dismissed'

export function PwaInstallPrompt({ collapsed = false, variant = 'menu' }: PwaInstallPromptProps) {
  const [deferredPrompt, setDeferredPrompt] = useState<BeforeInstallPromptEvent | null>(null)
  const [isStandalone, setIsStandalone] = useState(false)
  const [isIOS, setIsIOS] = useState(false)
  const [showIosHint, setShowIosHint] = useState(false)
  const [dismissed, setDismissed] = useState(false)

  useEffect(() => {
    if (typeof window === 'undefined') return

    // Register lightweight PWA service worker (push + precache + offline shell)
    if ('serviceWorker' in navigator && process.env.NODE_ENV === 'production') {
      navigator.serviceWorker.register('/sw.js').catch(() => undefined)
    }

    const standalone =
      window.matchMedia?.('(display-mode: standalone)').matches ||
      Boolean((window.navigator as unknown as { standalone?: boolean }).standalone)
    setIsStandalone(standalone)

    const ua = window.navigator.userAgent || ''
    setIsIOS(/iPad|iPhone|iPod/.test(ua) && !(window as unknown as { MSStream?: unknown }).MSStream)

    try {
      setDismissed(localStorage.getItem(DISMISS_KEY) === 'true')
    } catch {
      // ignore storage errors
    }

    const onBeforeInstall = (e: Event) => {
      e.preventDefault()
      setDeferredPrompt(e as BeforeInstallPromptEvent)
    }
    const onInstalled = () => {
      setDeferredPrompt(null)
      setIsStandalone(true)
    }

    window.addEventListener('beforeinstallprompt', onBeforeInstall)
    window.addEventListener('appinstalled', onInstalled)
    return () => {
      window.removeEventListener('beforeinstallprompt', onBeforeInstall)
      window.removeEventListener('appinstalled', onInstalled)
    }
  }, [])

  if (isStandalone) return null
  if (!deferredPrompt && !isIOS) return null
  if (variant === 'banner' && dismissed) return null

  const handleInstall = async () => {
    if (deferredPrompt) {
      await deferredPrompt.prompt()
      const choice = await deferredPrompt.userChoice
      if (choice.outcome === 'accepted') {
        setDeferredPrompt(null)
      }
    } else if (isIOS) {
      setShowIosHint((v) => !v)
    }
  }

  const dismiss = () => {
    setDismissed(true)
    try {
      localStorage.setItem(DISMISS_KEY, 'true')
    } catch {
      // ignore storage errors
    }
  }

  const iosSteps = (
    <ol className="list-decimal ml-4 space-y-1 text-slate-600 dark:text-slate-300 leading-relaxed">
      <li>
        No <strong>Safari</strong>, toque em <strong>Compartilhar</strong>{' '}
        <Share className="inline w-3.5 h-3.5 align-[-2px]" aria-hidden="true" /> (seta para cima).
      </li>
      <li>
        Toque em <strong>Adicionar à Tela de Início</strong>.
      </li>
      <li>
        Confirme em <strong>Adicionar</strong> — o Mony abre como app, na mesma conta.
      </li>
    </ol>
  )

  if (variant === 'banner') {
    return (
      <section
        className="glass-card p-4 space-y-3"
        aria-label="Instalar o Mony na tela de início"
        data-testid="pwa-install-banner"
      >
        <div className="flex items-start justify-between gap-2">
          <p className="font-bold text-slate-900 dark:text-white inline-flex items-center gap-2">
            <Smartphone className="w-5 h-5 shrink-0" style={{ color: 'var(--accent)' }} aria-hidden="true" />
            Instalar o Mony no celular
          </p>
          <button
            type="button"
            onClick={dismiss}
            aria-label="Dispensar sugestão de instalação"
            className="min-w-[44px] min-h-[44px] -mt-2 -mr-2 grid place-items-center rounded-xl text-slate-500 hover:text-slate-900 dark:hover:text-white"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
        {isIOS && !deferredPrompt ? (
          iosSteps
        ) : (
          <>
            <p className="text-sm text-slate-600 dark:text-slate-300">
              Acesso rápido em tela cheia, com os mesmos dados da sua conta.
            </p>
            <button
              type="button"
              onClick={handleInstall}
              className="liquid-btn liquid-btn-primary w-full min-h-[48px] rounded-2xl text-sm font-bold inline-flex items-center justify-center gap-2"
            >
              <Download className="w-4 h-4" aria-hidden="true" />
              Instalar app
            </button>
          </>
        )}
      </section>
    )
  }

  return (
    <div className="relative">
      <button
        type="button"
        onClick={handleInstall}
        title={collapsed ? 'Instalar Mony no celular/desktop' : undefined}
        aria-label="Instalar aplicativo Mony"
        aria-expanded={isIOS && !deferredPrompt ? showIosHint : undefined}
        className={`w-full flex items-center rounded-2xl text-sm font-medium transition-all min-h-[44px] ${
          collapsed ? 'justify-center p-3' : 'gap-3 px-3.5 py-2.5'
        } text-slate-700 dark:text-slate-200 hover:bg-white/55 dark:hover:bg-white/10`}
      >
        {isIOS ? (
          <Smartphone className="w-[18px] h-[18px] shrink-0" style={{ color: 'var(--accent)' }} aria-hidden="true" />
        ) : (
          <Download className="w-[18px] h-[18px] shrink-0" style={{ color: 'var(--accent)' }} aria-hidden="true" />
        )}
        {!collapsed && <span className="truncate">Instalar App</span>}
      </button>

      {showIosHint && (
        <div
          role="dialog"
          aria-label="Como instalar no iPhone"
          className="glass-modal absolute bottom-12 left-0 w-72 max-w-[85vw] p-3.5 rounded-2xl text-xs space-y-1.5 z-50"
        >
          <div className="flex items-center justify-between">
            <span className="font-bold text-slate-900 dark:text-white">Instalar no iPhone / iPad</span>
            <button
              type="button"
              onClick={() => setShowIosHint(false)}
              aria-label="Fechar dica"
              className="min-w-[44px] min-h-[44px] -my-2 -mr-2 grid place-items-center text-slate-400 hover:text-slate-700"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
          {iosSteps}
        </div>
      )}
    </div>
  )
}
