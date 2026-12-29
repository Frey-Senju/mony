'use client'

import React, { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import {
  UserCircle,
  ShieldCheck,
  ShieldAlert,
  KeyRound,
  Save,
  CheckCircle2,
  AlertCircle,
  Download,
  Database,
  Activity,
  ArrowUpRight,
} from 'lucide-react'
import { PrivateRoute } from '@/components/auth/PrivateRoute'
import { TwoFASetup } from '@/components/auth/TwoFASetup'
import { CircularProgressRing } from '@/components/ui/VisualPrimitives'
import { dispatchToast } from '@/components/ui/ToastProvider'
import { useAuth } from '@/stores/auth/useAuth'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface UserProfile {
  id: string
  email: string
  full_name: string
  phone?: string | null
  preferred_currency: string
  timezone: string
  is_email_verified: boolean
  two_factor_enabled: boolean
  plan: string
  created_at: string
}

export default function ProfileSettingsPage() {
  return (
    <PrivateRoute>
      <ProfileContent />
    </PrivateRoute>
  )
}

function ProfileContent() {
  const { tokens } = useAuth()
  const token = tokens?.access_token

  const [profile, setProfile] = useState<UserProfile | null>(null)
  const [loading, setLoading] = useState(true)

  // Profile form state
  const [fullName, setFullName] = useState('')
  const [phone, setPhone] = useState('')
  const [currency, setCurrency] = useState('BRL')
  const [timezone, setTimezone] = useState('America/Sao_Paulo')
  const [savingProfile, setSavingProfile] = useState(false)
  const [profileMsg, setProfileMsg] = useState<string | null>(null)
  const [profileErr, setProfileErr] = useState<string | null>(null)

  // Password change state
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [savingPw, setSavingPw] = useState(false)
  const [pwMsg, setPwMsg] = useState<string | null>(null)
  const [pwErr, setPwErr] = useState<string | null>(null)

  // 2FA state
  const [show2FASetup, setShow2FASetup] = useState(false)
  const [disableCode, setDisableCode] = useState('')
  const [disabling2FA, setDisabling2FA] = useState(false)
  const [twoFaMsg, setTwoFaMsg] = useState<string | null>(null)
  const [twoFaErr, setTwoFaErr] = useState<string | null>(null)
  const [exportingBackup, setExportingBackup] = useState(false)
  const [accountHealth, setAccountHealth] = useState<{
    transactions_total: number
    categorized_pct: number
    outros_count: number
    accounts_count: number
    open_finance_accounts_count: number
    categories_count: number
    oldest_date?: string | null
    newest_date?: string | null
    checks: Array<{ id: string; label: string; ok: boolean; detail: string; href?: string | null }>
  } | null>(null)

  useEffect(() => {
    if (!token) return
    fetch(`${API_URL}/insights/account-health`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setAccountHealth(d)
      })
      .catch(() => undefined)
  }, [token])

  const handleDownloadFullBackup = async () => {
    if (!token) return
    setExportingBackup(true)
    try {
      const res = await fetch(`${API_URL}/auth/export-backup`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (!res.ok) throw new Error('Falha ao gerar backup da conta')
      const data = await res.json()
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `mony-backup-${new Date().toISOString().slice(0, 10)}.json`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
      const c = data?.counts || {}
      dispatchToast(
        `Backup completo baixado! ${c.transactions ?? 0} lançamentos, ${c.accounts ?? 0} contas, ${c.categories ?? 0} categorias.`,
        'success'
      )
    } catch (err) {
      dispatchToast(err instanceof Error ? err.message : 'Erro ao exportar backup', 'error')
    } finally {
      setExportingBackup(false)
    }
  }

  const hasLoadedRef = React.useRef(false)

  const loadProfile = useCallback(async () => {
    if (!token) return
    const showLoading = !hasLoadedRef.current
    if (showLoading) setLoading(true)
    try {
      const res = await fetch(`${API_URL}/auth/users/me`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (res.ok) {
        const data = (await res.json()) as UserProfile
        setProfile(data)
        setFullName(data.full_name || '')
        setPhone(data.phone || '')
        setCurrency(data.preferred_currency || 'BRL')
        setTimezone(data.timezone || 'America/Sao_Paulo')
        hasLoadedRef.current = true
      }
    } finally {
      if (showLoading) setLoading(false)
    }
  }, [token])

  useEffect(() => {
    loadProfile()
  }, [loadProfile])

  const handleProfileSave = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!token) return
    setSavingProfile(true)
    setProfileMsg(null)
    setProfileErr(null)
    try {
      const res = await fetch(`${API_URL}/auth/users/me`, {
        method: 'PUT',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          full_name: fullName.trim(),
          phone: phone.trim(),
          preferred_currency: currency,
          timezone,
        }),
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || 'Erro ao salvar perfil')
      }
      const updated = (await res.json()) as UserProfile
      setProfile(updated)
      setProfileMsg('Dados do perfil atualizados com sucesso!')
    } catch (err) {
      setProfileErr(err instanceof Error ? err.message : 'Erro ao salvar perfil')
    } finally {
      setSavingProfile(false)
    }
  }

  const handlePasswordChange = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!token) return
    setPwMsg(null)
    setPwErr(null)
    if (newPassword.length < 8) {
      setPwErr('A nova senha deve ter pelo menos 8 caracteres.')
      return
    }
    if (newPassword !== confirmPassword) {
      setPwErr('A confirmação da nova senha não coincide.')
      return
    }
    setSavingPw(true)
    try {
      const res = await fetch(`${API_URL}/auth/change-password`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || 'Erro ao alterar senha')
      }
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setPwMsg('Senha alterada com sucesso!')
    } catch (err) {
      setPwErr(err instanceof Error ? err.message : 'Erro ao alterar senha')
    } finally {
      setSavingPw(false)
    }
  }

  const handleDisable2FA = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!token || disableCode.length !== 6) return
    setDisabling2FA(true)
    setTwoFaErr(null)
    setTwoFaMsg(null)
    try {
      const res = await fetch(`${API_URL}/auth/2fa/disable`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ totp_code: disableCode }),
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || 'Código 2FA inválido')
      }
      setDisableCode('')
      setTwoFaMsg('Autenticação em dois fatores desativada.')
      await loadProfile()
    } catch (err) {
      setTwoFaErr(err instanceof Error ? err.message : 'Falha ao desativar 2FA')
    } finally {
      setDisabling2FA(false)
    }
  }

  const initials = (profile?.full_name || 'M')
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join('')

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      {/* Header */}
      <header className="glass-panel flex items-center gap-4">
        <div
          className="w-14 h-14 rounded-2xl flex items-center justify-center text-white text-lg font-bold shadow-md shrink-0"
          style={{ background: 'var(--accent)' }}
          aria-hidden="true"
        >
          {initials}
        </div>
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-2xl font-bold text-slate-900 dark:text-white tracking-tight truncate">
              Perfil & Segurança
            </h1>
            {profile?.plan && (
              <span className="text-xs font-bold px-2.5 py-0.5 rounded-full bg-white/60 dark:bg-white/10 text-slate-800 dark:text-slate-100 border border-white/70 dark:border-white/15">
                Plano {profile.plan}
              </span>
            )}
          </div>
          <p className="text-sm text-slate-600 dark:text-slate-300 truncate">
            {profile?.email || 'Carregando dados da conta...'}
          </p>
        </div>
      </header>

      {loading ? (
        <div className="space-y-4">
          <div className="glass-card h-56 animate-pulse" />
          <div className="glass-card h-48 animate-pulse" />
        </div>
      ) : (
        <>
          {/* Card 1: Personal Profile */}
          <form onSubmit={handleProfileSave} className="glass-card p-6 space-y-4">
            <div className="flex items-center gap-2">
              <UserCircle className="w-5 h-5" style={{ color: 'var(--accent)' }} aria-hidden="true" />
              <h2 className="text-base font-bold text-slate-900 dark:text-white">
                Dados Pessoais & Preferências
              </h2>
            </div>

            {profileMsg && (
              <div role="status" className="p-3 rounded-xl bg-emerald-50/90 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 text-xs font-medium flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                {profileMsg}
              </div>
            )}
            {profileErr && (
              <div role="alert" className="p-3 rounded-xl bg-rose-50/90 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 text-xs font-medium flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                {profileErr}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="profile-name" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Nome completo
                </label>
                <input
                  id="profile-name"
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="input-base"
                />
              </div>

              <div>
                <label htmlFor="profile-email" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  E-mail
                </label>
                <input
                  id="profile-email"
                  type="email"
                  disabled
                  value={profile?.email || ''}
                  className="input-base opacity-65 cursor-not-allowed"
                />
              </div>

              <div>
                <label htmlFor="profile-phone" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Telefone / WhatsApp
                </label>
                <input
                  id="profile-phone"
                  type="tel"
                  placeholder="(11) 99999-9999"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="input-base"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="profile-currency" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Moeda
                  </label>
                  <select
                    id="profile-currency"
                    value={currency}
                    onChange={(e) => setCurrency(e.target.value)}
                    className="input-base"
                  >
                    <option value="BRL">BRL (R$)</option>
                    <option value="USD">USD ($)</option>
                    <option value="EUR">EUR (€)</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="profile-tz" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Fuso horário
                  </label>
                  <select
                    id="profile-tz"
                    value={timezone}
                    onChange={(e) => setTimezone(e.target.value)}
                    className="input-base"
                  >
                    <option value="America/Sao_Paulo">Brasília (BRT)</option>
                    <option value="America/Manaus">Manaus (AMT)</option>
                    <option value="America/New_York">New York (EST)</option>
                    <option value="Europe/Lisbon">Lisboa (WET)</option>
                  </select>
                </div>
              </div>
            </div>

            <div className="flex justify-end pt-1">
              <button
                type="submit"
                disabled={savingProfile}
                className="liquid-btn liquid-btn-primary inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold disabled:opacity-50"
              >
                <Save className="w-4 h-4" aria-hidden="true" />
                {savingProfile ? 'Salvando...' : 'Salvar Perfil'}
              </button>
            </div>
          </form>

          {/* Card 2: Change Password */}
          <form onSubmit={handlePasswordChange} className="glass-card p-6 space-y-4">
            <div className="flex items-center gap-2">
              <KeyRound className="w-5 h-5" style={{ color: 'var(--accent)' }} aria-hidden="true" />
              <h2 className="text-base font-bold text-slate-900 dark:text-white">
                Alterar Senha
              </h2>
            </div>

            {pwMsg && (
              <div role="status" className="p-3 rounded-xl bg-emerald-50/90 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 text-xs font-medium flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                {pwMsg}
              </div>
            )}
            {pwErr && (
              <div role="alert" className="p-3 rounded-xl bg-rose-50/90 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 text-xs font-medium flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                {pwErr}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label htmlFor="pw-current" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Senha atual
                </label>
                <input
                  id="pw-current"
                  type="password"
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  className="input-base"
                />
              </div>
              <div>
                <label htmlFor="pw-new" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Nova senha (mín. 8)
                </label>
                <input
                  id="pw-new"
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="input-base"
                />
                {newPassword.length > 0 && (() => {
                  const score =
                    (newPassword.length >= 8 ? 1 : 0) +
                    (/[A-Z]/.test(newPassword) && /[0-9]/.test(newPassword) ? 1 : 0) +
                    (/[^A-Za-z0-9]/.test(newPassword) && newPassword.length >= 10 ? 1 : 0)
                  const label = score >= 3 ? 'Forte' : score === 2 ? 'Média' : 'Fraca'
                  const tone = score >= 3 ? 'bg-emerald-500 text-emerald-600 dark:text-emerald-400' : score === 2 ? 'bg-amber-500 text-amber-600 dark:text-amber-400' : 'bg-rose-500 text-rose-600 dark:text-rose-400'
                  return (
                    <div className="mt-1.5 space-y-1">
                      <div className="grid grid-cols-3 gap-1 h-1">
                        {[1, 2, 3].map((step) => (
                          <span
                            key={step}
                            className={`rounded-full transition-colors ${
                              score >= step ? tone.split(' ')[0] : 'bg-slate-200/80 dark:bg-white/10'
                            }`}
                          />
                        ))}
                      </div>
                      <p className={`text-[10px] font-semibold ${tone.split(' ').slice(1).join(' ')}`}>
                        Força da senha: {label}
                      </p>
                    </div>
                  )
                })()}
              </div>
              <div>
                <label htmlFor="pw-confirm" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Confirmar nova senha
                </label>
                <input
                  id="pw-confirm"
                  type="password"
                  required
                  minLength={8}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="input-base"
                />
              </div>
            </div>

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={savingPw}
                className="liquid-btn liquid-btn-glass px-5 py-2.5 rounded-xl text-sm font-semibold disabled:opacity-50"
              >
                {savingPw ? 'Atualizando...' : 'Atualizar Senha'}
              </button>
            </div>
          </form>

          {/* Card 3: 2FA (TOTP) Security */}
          <div className="glass-card p-6 space-y-4">
            {/* EPIC-017 Wave 3: Visual Account Security Score Meter */}
            {profile && (() => {
              const secScore =
                (profile.is_email_verified ? 30 : 0) +
                (profile.two_factor_enabled ? 50 : 0) +
                (profile.phone ? 20 : 0)
              return (
                <div className="rounded-xl p-3.5 bg-white/55 dark:bg-white/5 border border-white/60 dark:border-white/10 flex items-center justify-between gap-4">
                  <div className="flex items-center gap-3">
                    <CircularProgressRing
                      percentage={secScore}
                      size={48}
                      strokeWidth={5}
                      color={secScore >= 80 ? '#10b981' : secScore >= 50 ? '#0071E3' : '#f59e0b'}
                      label={`${secScore}%`}
                    />
                    <div>
                      <p className="text-xs font-bold text-slate-900 dark:text-white">
                        Nível de Proteção da Conta
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        {profile.two_factor_enabled
                          ? 'Excelente! 2FA TOTP ativo e dados protegidos.'
                          : 'Ative o 2FA abaixo para elevar sua proteção para 100%.'}
                      </p>
                    </div>
                  </div>
                </div>
              )
            })()}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                {profile?.two_factor_enabled ? (
                  <ShieldCheck className="w-5 h-5 text-emerald-500 shrink-0" aria-hidden="true" />
                ) : (
                  <ShieldAlert className="w-5 h-5 text-amber-500 shrink-0" aria-hidden="true" />
                )}
                <div>
                  <h2 className="text-base font-bold text-slate-900 dark:text-white">
                    Autenticação em Dois Fatores (2FA / TOTP)
                  </h2>
                  <p className="text-xs text-slate-600 dark:text-slate-300">
                    Proteja sua conta financeira com Google Authenticator, 1Password ou Authy.
                  </p>
                </div>
              </div>
              <span
                className={`text-xs font-bold px-3 py-1 rounded-full self-start sm:self-auto ${
                  profile?.two_factor_enabled
                    ? 'bg-emerald-100/90 dark:bg-emerald-900/40 text-emerald-700 dark:text-emerald-300'
                    : 'bg-amber-100/90 dark:bg-amber-900/40 text-amber-800 dark:text-amber-300'
                }`}
              >
                {profile?.two_factor_enabled ? 'Ativo' : 'Desativado'}
              </span>
            </div>

            {twoFaMsg && (
              <div role="status" className="p-3 rounded-xl bg-emerald-50/90 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 text-xs font-medium">
                {twoFaMsg}
              </div>
            )}
            {twoFaErr && (
              <div role="alert" className="p-3 rounded-xl bg-rose-50/90 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 text-xs font-medium">
                {twoFaErr}
              </div>
            )}

            {profile?.two_factor_enabled ? (
              <form onSubmit={handleDisable2FA} className="pt-2 border-t border-white/40 dark:border-white/10 flex flex-col sm:flex-row sm:items-end gap-3">
                <div className="flex-1">
                  <label htmlFor="disable-totp" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Para desativar o 2FA, digite o código de 6 dígitos do seu aplicativo autenticador
                  </label>
                  <input
                    id="disable-totp"
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    placeholder="000000"
                    value={disableCode}
                    onChange={(e) => setDisableCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                    className="input-base font-mono tracking-widest max-w-[200px]"
                  />
                </div>
                <button
                  type="submit"
                  disabled={disableCode.length !== 6 || disabling2FA}
                  className="liquid-btn liquid-btn-glass px-4 py-2.5 rounded-xl text-xs font-semibold text-rose-600 dark:text-rose-400 disabled:opacity-50"
                >
                  {disabling2FA ? 'Desativando...' : 'Desativar 2FA'}
                </button>
              </form>
            ) : show2FASetup ? (
              <div className="pt-2 border-t border-white/40 dark:border-white/10 bg-white/75 dark:bg-slate-900/60 p-5 rounded-2xl">
                <TwoFASetup
                  onSuccess={async () => {
                    setShow2FASetup(false)
                    setTwoFaMsg('Autenticação em dois fatores ativada com sucesso!')
                    await loadProfile()
                  }}
                  onCancel={() => setShow2FASetup(false)}
                />
              </div>
            ) : (
              <div>
                <button
                  type="button"
                  onClick={() => {
                    setTwoFaMsg(null)
                    setTwoFaErr(null)
                    setShow2FASetup(true)
                  }}
                  className="liquid-btn liquid-btn-primary inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold"
                >
                  <ShieldCheck className="w-4 h-4" aria-hidden="true" />
                  Configurar 2FA com QR Code
                </button>
              </div>
            )}
          </div>

          {/* EPIC-009: Account Health & Security X-Ray */}
          {accountHealth && (
            <div className="glass-panel space-y-4">
              <div className="flex items-start gap-3">
                <span className="w-10 h-10 rounded-xl bg-blue-500/15 border border-blue-500/25 text-blue-600 dark:text-blue-400 flex items-center justify-center shrink-0">
                  <Activity className="w-5 h-5" aria-hidden="true" />
                </span>
                <div>
                  <h2 className="text-lg font-bold text-slate-900 dark:text-white">
                    Raio-X de Saúde da Conta
                  </h2>
                  <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
                    {accountHealth.transactions_total} lançamento(s) · {accountHealth.accounts_count} conta(s) ({accountHealth.open_finance_accounts_count} Open Finance) · {accountHealth.categories_count} categoria(s)
                    {accountHealth.oldest_date && accountHealth.newest_date
                      ? ` · Período: ${accountHealth.oldest_date.slice(0, 7)} a ${accountHealth.newest_date.slice(0, 7)}`
                      : ''}
                  </p>
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {accountHealth.checks.map((chk) => (
                  <div
                    key={chk.id}
                    className={`glass-card p-3 flex items-center justify-between gap-2 text-xs border ${
                      chk.ok ? 'border-emerald-500/25' : 'border-amber-500/35'
                    }`}
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      {chk.ok ? (
                        <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" aria-hidden="true" />
                      ) : (
                        <AlertCircle className="w-4 h-4 text-amber-500 shrink-0" aria-hidden="true" />
                      )}
                      <div className="min-w-0">
                        <p className="font-bold text-slate-900 dark:text-white truncate">{chk.label}</p>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate">{chk.detail}</p>
                      </div>
                    </div>
                    {!chk.ok && chk.href && (
                      <Link
                        href={chk.href}
                        className="text-[11px] font-bold text-blue-600 dark:text-blue-400 hover:underline inline-flex items-center gap-0.5 shrink-0"
                      >
                        Abrir
                        <ArrowUpRight className="w-3 h-3" />
                      </Link>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* EPIC-008: Full Account Backup & Portability */}
          <div className="glass-panel space-y-4">
            <div className="flex items-start gap-3">
              <span className="w-10 h-10 rounded-xl bg-emerald-500/15 border border-emerald-500/25 text-emerald-600 dark:text-emerald-400 flex items-center justify-center shrink-0">
                <Database className="w-5 h-5" aria-hidden="true" />
              </span>
              <div>
                <h2 className="text-lg font-bold text-slate-900 dark:text-white">
                  Backup Completo &amp; Portabilidade de Dados
                </h2>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
                  Baixe em 1 clique um arquivo JSON organizado com 100% da sua vida financeira no Mony (contas, categorias, transações, budgets, metas, cartões, recorrências, regras, dívidas e investimentos). Seus dados pertencem a você.
                </p>
              </div>
            </div>
            <div>
              <button
                type="button"
                disabled={exportingBackup}
                onClick={handleDownloadFullBackup}
                className="liquid-btn liquid-btn-primary inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold disabled:opacity-50"
              >
                <Download className="w-4 h-4" aria-hidden="true" />
                {exportingBackup ? 'Gerando backup...' : 'Baixar Backup Completo (JSON)'}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
