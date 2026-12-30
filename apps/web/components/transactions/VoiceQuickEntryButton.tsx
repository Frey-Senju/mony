'use client'

import React, { useEffect, useRef, useState } from 'react'
import { Mic, MicOff, Loader2, Send, X } from 'lucide-react'
import { dispatchToast } from '@/components/ui/ToastProvider'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface SpeechRecognitionEventLike {
  results: {
    [index: number]: {
      [index: number]: { transcript: string }
    }
  }
}

interface SpeechRecognitionLike {
  lang: string
  interimResults: boolean
  maxAlternatives: number
  onresult: ((e: SpeechRecognitionEventLike) => void) | null
  onerror: (() => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
}

export function VoiceQuickEntryButton({
  token,
  onCreated,
  compact = false,
}: {
  token?: string
  onCreated?: () => void
  compact?: boolean
}) {
  const [listening, setListening] = useState(false)
  const [processing, setProcessing] = useState(false)
  const [fallbackOpen, setFallbackOpen] = useState(false)
  const [fallbackText, setFallbackText] = useState('')
  const recRef = useRef<SpeechRecognitionLike | null>(null)

  useEffect(() => {
    if (!fallbackOpen) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setFallbackOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [fallbackOpen])

  const submitTranscript = async (transcript: string) => {
    if (!token || !transcript.trim()) return
    setProcessing(true)
    try {
      const res = await fetch(`${API_URL}/integrations/nl-entry`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ text: transcript.trim(), source_tag: '#voz' }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.detail || 'Não foi possível processar comando de voz.')

      if (data.intent === 'create_tx' && data.transaction?.id) {
        const txId = data.transaction.id as string
        dispatchToast(data.reply || 'Lançamento por voz criado!', 'success', {
          durationMs: 7000,
          action: {
            label: 'Desfazer',
            onClick: async () => {
              await fetch(`${API_URL}/transactions/${txId}`, {
                method: 'DELETE',
                headers: { Authorization: `Bearer ${token}` },
              }).catch(() => undefined)
              window.dispatchEvent(new Event('mony:transactions-updated'))
              dispatchToast('Lançamento por voz desfeito.', 'info')
            },
          },
        })
        window.dispatchEvent(new Event('mony:transactions-updated'))
        onCreated?.()
      } else {
        dispatchToast(data.reply || 'Comando processado.', 'info', { durationMs: 6000 })
      }
    } catch (err) {
      dispatchToast(err instanceof Error ? err.message : 'Erro no lançamento por voz', 'error')
    } finally {
      setProcessing(false)
    }
  }

  const toggleVoice = () => {
    if (!token) return
    if (listening) {
      recRef.current?.stop()
      setListening(false)
      return
    }

    const w = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike
      webkitSpeechRecognition?: new () => SpeechRecognitionLike
    }
    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition
    if (!Ctor) {
      setFallbackText('')
      setFallbackOpen(true)
      return
    }

    const rec = new Ctor()
    rec.lang = 'pt-BR'
    rec.interimResults = false
    rec.maxAlternatives = 1
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript || ''
      setListening(false)
      if (transcript) {
        dispatchToast(`🎙️ "${transcript}"`, 'info', { durationMs: 2500 })
        submitTranscript(transcript)
      }
    }
    rec.onerror = () => {
      setListening(false)
      dispatchToast('Não foi possível capturar o áudio. Verifique a permissão do microfone.', 'error')
    }
    rec.onend = () => {
      setListening(false)
    }
    recRef.current = rec
    setListening(true)
    rec.start()
  }

  const handleFallbackSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const text = fallbackText.trim()
    if (!text) return
    setFallbackOpen(false)
    setFallbackText('')
    await submitTranscript(text)
  }

  return (
    <>
      <button
        type="button"
        onClick={toggleVoice}
        disabled={processing}
        title='Lançamento por voz (ex: "Gastei 48 reais no Uber no pix")'
        aria-label="Lançamento por voz"
        className={`no-print liquid-btn inline-flex items-center gap-1.5 rounded-xl text-xs font-semibold transition ${
          listening
            ? 'bg-rose-600 text-white animate-pulse px-3 py-2.5 shadow-lg'
            : 'liquid-btn-glass text-violet-700 dark:text-violet-300 px-3 py-2.5'
        }`}
      >
        {processing ? (
          <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
        ) : listening ? (
          <MicOff className="w-4 h-4" aria-hidden="true" />
        ) : (
          <Mic className="w-4 h-4" aria-hidden="true" />
        )}
        {!compact && <span className="hidden xl:inline">{listening ? 'Ouvindo...' : 'Voz'}</span>}
      </button>

      {fallbackOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 backdrop-blur-sm p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="voice-fallback-title"
          onClick={() => setFallbackOpen(false)}
        >
          <div
            className="glass-modal w-full max-w-md p-5 space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Mic className="w-4 h-4 text-violet-600 dark:text-violet-400" aria-hidden="true" />
                <h2 id="voice-fallback-title" className="text-sm font-bold text-slate-900 dark:text-white">
                  Lançamento Rápido por Texto / Voz
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setFallbackOpen(false)}
                aria-label="Fechar lançamento por texto"
                className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 dark:hover:text-white hover:bg-white/60 dark:hover:bg-white/10 transition"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-300">
              Seu navegador não suporta reconhecimento de voz nativo. Digite naturalmente que a Mony IA cria o lançamento:
            </p>
            <form onSubmit={handleFallbackSubmit} className="space-y-3">
              <input
                type="text"
                value={fallbackText}
                onChange={(e) => setFallbackText(e.target.value)}
                placeholder='Ex: "Gastei 45 no mercado no pix"'
                autoFocus
                className="input-base text-sm"
              />
              <div className="flex flex-wrap gap-1.5">
                {[
                  'Gastei 45 no mercado no pix',
                  'Recebi 1200 de freela',
                  'Uber 28,90 no cartão',
                ].map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    onClick={() => setFallbackText(sample)}
                    className="px-2.5 py-1 rounded-full text-[11px] font-medium bg-white/60 dark:bg-white/10 hover:bg-violet-500/15 text-slate-700 dark:text-slate-200 border border-white/70 dark:border-white/15 transition"
                  >
                    {sample}
                  </button>
                ))}
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setFallbackOpen(false)}
                  className="liquid-btn liquid-btn-glass px-4 py-2 rounded-xl text-xs font-semibold"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={!fallbackText.trim() || processing}
                  className="liquid-btn liquid-btn-primary px-4 py-2 rounded-xl text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-50"
                >
                  <Send className="w-3.5 h-3.5" aria-hidden="true" />
                  Lançar
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  )
}
