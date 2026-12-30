/**
 * TwoFASetup component for TOTP 2FA configuration.
 * EPIC-020 Wave 1: 100% PT-BR + Apple Liquid Glass + Dark Mode + primary CTA.
 */

'use client'

import { useState } from 'react'
import Link from 'next/link'
import { useAuth } from '@/stores/auth/useAuth'

export interface TwoFASetupProps {
  onSuccess?: () => void
  onCancel?: () => void
}

export const TwoFASetup = ({ onSuccess, onCancel }: TwoFASetupProps) => {
  const { setup2FA, verify2FA, loading, error, tokens } = useAuth()
  const [step, setStep] = useState<'request' | 'confirm'>('request')
  const [qrCode, setQrCode] = useState<string>('')
  const [secret, setSecret] = useState<string>('')
  const [backupCodes, setBackupCodes] = useState<string[]>([])
  const [totp, setTotp] = useState('')
  const [validationError, setValidationError] = useState('')
  const [setupFeedback, setSetupFeedback] = useState<string | null>(null)
  const [verifying, setVerifying] = useState(false)
  const [copiedCodes, setCopiedCodes] = useState(false)

  const handleRequestSetup = async () => {
    setSetupFeedback(null)
    if (!tokens?.access_token) {
      setSetupFeedback('Você precisa entrar na sua conta antes de ativar o 2FA.')
      return
    }
    try {
      const data = await setup2FA()
      setQrCode(data.qr_code)
      setSecret(data.secret)
      setBackupCodes(data.backup_codes)
      setStep('confirm')
    } catch {
      // Error is handled by useAuth hook
    }
  }

  const handleConfirm = async () => {
    if (!totp || totp.length !== 6 || !/^\d+$/.test(totp)) {
      setValidationError('Formato inválido (6 dígitos obrigatórios)')
      return
    }

    setVerifying(true)
    setValidationError('')
    try {
      await verify2FA(totp)
      onSuccess?.()
    } catch (err) {
      setValidationError(err instanceof Error ? err.message : 'Código de verificação inválido')
    } finally {
      setVerifying(false)
    }
  }

  if (step === 'request') {
    return (
      <div className="space-y-5">
        <div>
          <h3 className="text-lg font-bold text-slate-900 dark:text-white">
            Ativar Autenticação em Dois Fatores (2FA)
          </h3>
          <p className="mt-1.5 text-sm text-slate-600 dark:text-slate-300">
            Adicione uma camada extra de segurança à sua conta financeira usando um aplicativo autenticador.
          </p>
        </div>

        {(error || setupFeedback) && (
          <div role="alert" className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-400/40 space-y-2">
            <p className="text-xs font-medium text-rose-700 dark:text-rose-300">{error || setupFeedback}</p>
            {setupFeedback && (
              <Link
                href="/auth/login"
                className="inline-flex text-xs font-bold text-blue-600 dark:text-blue-400 hover:underline"
              >
                Ir para o login →
              </Link>
            )}
          </div>
        )}

        <div className="space-y-2.5">
          <button
            type="button"
            onClick={handleRequestSetup}
            disabled={loading}
            className="liquid-btn liquid-btn-primary w-full py-2.5 px-4 rounded-xl text-sm font-semibold disabled:opacity-50"
          >
            {loading ? 'Configurando...' : 'Começar'}
          </button>

          {onCancel && (
            <button
              type="button"
              onClick={onCancel}
              disabled={loading}
              className="liquid-btn liquid-btn-glass w-full py-2.5 px-4 rounded-xl text-sm font-medium disabled:opacity-50"
            >
              Cancelar
            </button>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-5">
      <div>
        <h3 className="text-lg font-bold text-slate-900 dark:text-white">Escanear QR Code</h3>
        <p className="mt-1.5 text-sm text-slate-600 dark:text-slate-300">
          Use o Google Authenticator, Authy ou 1Password para escanear este QR Code.
        </p>
      </div>

      {/* QR Code */}
      {qrCode && (
        <div className="flex justify-center">
          <div className="bg-white p-4 rounded-2xl border border-slate-200 shadow-sm">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={qrCode} alt="QR Code 2FA" className="w-56 h-56" />
          </div>
        </div>
      )}

      {/* Secret (fallback) */}
      <div>
        <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 dark:text-slate-300">
          Não consegue escanear? Digite esta chave manualmente:
        </label>
        <div className="mt-2 p-3 bg-white/70 dark:bg-white/10 border border-white/60 dark:border-white/15 rounded-xl font-mono text-center text-sm text-slate-800 dark:text-slate-100 break-all">
          {secret}
        </div>
      </div>

      {/* TOTP input */}
      <div>
        <label htmlFor="totp" className="block text-xs font-semibold uppercase tracking-wider text-slate-600 dark:text-slate-300">
          Digite o código de 6 dígitos do aplicativo
        </label>
        <input
          type="text"
          inputMode="numeric"
          id="totp"
          value={totp}
          onChange={(e) => {
            setTotp(e.target.value.replace(/\D/g, '').slice(0, 6))
            setValidationError('')
          }}
          maxLength={6}
          placeholder="000000"
          className={`liquid-input mt-2 w-full px-4 py-2.5 text-center text-2xl font-mono tracking-widest ${
            validationError ? '!border-rose-500 ring-1 ring-rose-500/40' : ''
          }`}
        />
        {validationError && (
          <p className="mt-1.5 text-xs font-medium text-rose-600 dark:text-rose-400">{validationError}</p>
        )}
      </div>

      {/* Backup codes */}
      {backupCodes.length > 0 && (
        <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-400/40 space-y-3">
          <div>
            <p className="font-bold text-sm text-amber-900 dark:text-amber-200">
              Guarde estes códigos de recuperação
            </p>
            <p className="text-xs text-amber-800 dark:text-amber-300 mt-0.5">
              Se perder acesso ao aplicativo autenticador, você pode usar um destes códigos para entrar.
            </p>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {backupCodes.map((code, idx) => (
              <code
                key={idx}
                className="bg-white/80 dark:bg-slate-900/70 p-2 rounded-lg text-center font-mono text-xs font-semibold text-slate-800 dark:text-slate-100 border border-amber-300/40"
              >
                {code}
              </code>
            ))}
          </div>
          <button
            type="button"
            onClick={() => {
              navigator.clipboard?.writeText(backupCodes.join('\n')).then(() => {
                setCopiedCodes(true)
                window.setTimeout(() => setCopiedCodes(false), 1800)
              }).catch(() => undefined)
            }}
            className="text-xs font-semibold text-amber-700 dark:text-amber-300 hover:underline"
          >
            {copiedCodes ? 'Códigos copiados! ✓' : 'Copiar códigos'}
          </button>
        </div>
      )}

      {/* Confirm button */}
      <div className="space-y-2.5">
        <button
          type="button"
          onClick={handleConfirm}
          disabled={totp.length !== 6 || loading || verifying}
          className="liquid-btn liquid-btn-primary w-full py-2.5 px-4 rounded-xl text-sm font-semibold disabled:opacity-50"
        >
          {loading || verifying ? 'Ativando...' : 'Ativar 2FA'}
        </button>

        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            disabled={loading}
            className="liquid-btn liquid-btn-glass w-full py-2.5 px-4 rounded-xl text-sm font-medium disabled:opacity-50"
          >
            Cancelar
          </button>
        )}
      </div>
    </div>
  )
}
