/**
 * Pure calculation helpers for the Mony Initial Dashboard:
 *  - Unified Open Finance bank cash (checking + savings + cash, NEVER subtracting credit cards)
 *  - Monthly committed obligations (credit card invoices + pending fixed bills/boletos, zero double-counting)
 */

import type { LinkedAccount } from '@/lib/api/open-finance'

export type DashboardAccountType =
  | 'checking'
  | 'savings'
  | 'credit_card'
  | 'investment'
  | 'cash'

export interface DashboardAccount {
  id: string
  name: string
  type?: DashboardAccountType
  balance?: number
  currency?: string
  icon?: string | null
  color?: string | null
  is_default?: boolean
  user_edited?: boolean
  origin_metadata?: Record<string, unknown> | null
}

export interface MonthSummaryLike {
  month?: string
  total_income: number
  total_expenses: number
  installment_expenses?: number
  installment_count?: number
  by_payment_method?: Array<{ payment_method: string; total: number; count: number }>
}

export interface CreditCardSummaryItem {
  id: string
  account_id?: string | null
  name: string
  brand?: string
  color?: string
  credit_limit?: number
  open_invoice_month?: string
  open_invoice_total?: number
  due_invoice_month?: string
  due_invoice_total?: number
  future_installments_total?: number
  total_committed?: number
  upcoming_invoices?: Array<{ ym: string; label: string; total: number }>
}

export interface RecurringRuleItem {
  id: string
  type: 'income' | 'expense' | string
  amount: number
  description: string
  payment_method?: string | null
  is_active: boolean
  generated_this_month?: boolean
}

export interface InstallmentProjectionMonth {
  month: string
  label: string
  recorded_total: number
  projected_total: number
  total_committed: number
  installments_count: number
}

export interface InstallmentProjectionPayload {
  base_month: string
  total_future_committed: number
  active_chains_count: number
  months: InstallmentProjectionMonth[]
}

export interface UnifiedBankItem {
  id: string
  name: string
  type: DashboardAccountType
  balance: number
  currency: string
  icon: string
  color: string
  isOpenFinance: boolean
  institutionName: string
  lastSyncAt: string | null
  syncStatus: 'idle' | 'syncing' | 'error' | null
  sharePct: number
}

export interface UnifiedBankSummary {
  totalBankCash: number
  totalInvestments: number
  bankAccounts: UnifiedBankItem[]
  creditCardAccounts: DashboardAccount[]
  openFinanceCount: number
  lastSyncAt: string | null
}

export type LiquidityHealthStatus = 'healthy' | 'tight' | 'deficit'

export interface CommittedSummary {
  cardsCommitted: number
  fixedAndBoletosCommitted: number
  totalCommitted: number
  usedExpenseFallback: boolean
  installmentsThisMonth: number
  installmentsCountThisMonth: number
  futureInstallmentsCommitted: number
  freeAfterCommitted: number
  committedRatioPct: number
  healthStatus: LiquidityHealthStatus
}

const DEFAULT_BANK_COLORS = [
  '#0071E3',
  '#10B981',
  '#6366F1',
  '#8B5CF6',
  '#0EA5E9',
  '#F59E0B',
  '#EC4899',
  '#14B8A6',
]

const LIQUID_TYPES: ReadonlySet<DashboardAccountType> = new Set([
  'checking',
  'savings',
  'cash',
])

function normalizeAccountType(type?: DashboardAccountType): DashboardAccountType {
  if (!type) return 'checking'
  return type
}

function defaultIconForType(type: DashboardAccountType): string {
  switch (type) {
    case 'savings':
      return '🐷'
    case 'cash':
      return '💵'
    case 'investment':
      return '📈'
    case 'credit_card':
      return '💳'
    default:
      return '🏦'
  }
}

export function accountTypeShortLabel(type: DashboardAccountType): string {
  switch (type) {
    case 'checking':
      return 'Corrente'
    case 'savings':
      return 'Poupança'
    case 'cash':
      return 'Carteira'
    case 'investment':
      return 'Investimentos'
    case 'credit_card':
      return 'Cartão'
    default:
      return 'Conta'
  }
}

function findMatchingLinkedAccount(
  account: DashboardAccount,
  linkedAccounts: LinkedAccount[]
): LinkedAccount | undefined {
  if (!linkedAccounts.length) return undefined
  const meta = account.origin_metadata || {}
  const pluggyAcctId = typeof meta.pluggy_account_id === 'string' ? meta.pluggy_account_id : null
  const acctNameLower = account.name.toLowerCase()

  return linkedAccounts.find((la) => {
    if (!la.is_active) return false
    if (pluggyAcctId && la.id === pluggyAcctId) return true
    const instLower = (la.institution_name || '').toLowerCase()
    const matchesInst = instLower.length > 1 && acctNameLower.includes(instLower)
    const matchesLast4 = Boolean(la.account_number_last4 && acctNameLower.includes(la.account_number_last4))
    if (matchesLast4 && (!la.account_type || la.account_type === normalizeAccountType(account.type))) {
      return true
    }
    return matchesInst && (!la.account_type || la.account_type === normalizeAccountType(account.type))
  })
}

export function computeUnifiedBankSummary(
  accounts: DashboardAccount[],
  linkedAccounts: LinkedAccount[] = []
): UnifiedBankSummary {
  const liquidRaw: DashboardAccount[] = []
  const creditCardAccounts: DashboardAccount[] = []
  let totalInvestments = 0

  for (const acct of accounts) {
    const t = normalizeAccountType(acct.type)
    const bal = Number(acct.balance || 0)
    if (LIQUID_TYPES.has(t)) {
      liquidRaw.push(acct)
    } else if (t === 'investment') {
      totalInvestments += bal
    } else if (t === 'credit_card') {
      creditCardAccounts.push(acct)
    }
  }

  const totalBankCash = round2(
    liquidRaw.reduce((sum, acct) => sum + Number(acct.balance || 0), 0)
  )
  const positiveBankTotal = liquidRaw.reduce(
    (sum, acct) => sum + Math.max(0, Number(acct.balance || 0)),
    0
  )

  let latestSyncTs = 0
  let latestSyncIso: string | null = null

  const bankAccounts: UnifiedBankItem[] = liquidRaw
    .map((acct, idx) => {
      const t = normalizeAccountType(acct.type)
      const bal = round2(Number(acct.balance || 0))
      const meta = acct.origin_metadata || {}
      const linked = findMatchingLinkedAccount(acct, linkedAccounts)
      const isOpenFinance =
        meta.provider === 'pluggy' || Boolean(linked && linked.is_active)

      const metaSync = typeof meta.synced_at === 'string' ? meta.synced_at : null
      const syncAt = metaSync || linked?.last_sync_at || null
      if (syncAt) {
        const ts = Date.parse(syncAt)
        if (!Number.isNaN(ts) && ts > latestSyncTs) {
          latestSyncTs = ts
          latestSyncIso = syncAt
        }
      }

      const sharePct =
        positiveBankTotal > 0 && bal > 0
          ? Math.round((bal / positiveBankTotal) * 1000) / 10
          : 0

      return {
        id: acct.id,
        name: acct.name,
        type: t,
        balance: bal,
        currency: acct.currency || 'BRL',
        icon: acct.icon || defaultIconForType(t),
        color: acct.color || DEFAULT_BANK_COLORS[idx % DEFAULT_BANK_COLORS.length],
        isOpenFinance,
        institutionName: linked?.institution_name || acct.name,
        lastSyncAt: syncAt,
        syncStatus: linked?.sync_status || null,
        sharePct,
      }
    })
    .sort((a, b) => b.balance - a.balance)

  // Also check any active linked bank account timestamps in case metadata was empty
  for (const la of linkedAccounts) {
    if (!la.is_active || !la.last_sync_at) continue
    const ts = Date.parse(la.last_sync_at)
    if (!Number.isNaN(ts) && ts > latestSyncTs) {
      latestSyncTs = ts
      latestSyncIso = la.last_sync_at
    }
  }

  const openFinanceCount = bankAccounts.filter((a) => a.isOpenFinance).length

  return {
    totalBankCash,
    totalInvestments: round2(totalInvestments),
    bankAccounts,
    creditCardAccounts,
    openFinanceCount,
    lastSyncAt: latestSyncIso,
  }
}

export function computeCommittedSummary(params: {
  selectedMonth: string
  totalBankCash: number
  monthSummary?: MonthSummaryLike | null
  creditCards?: CreditCardSummaryItem[]
  recurringRules?: RecurringRuleItem[]
  installmentProjection?: InstallmentProjectionPayload | null
}): CommittedSummary {
  const {
    selectedMonth,
    totalBankCash,
    monthSummary,
    creditCards = [],
    recurringRules = [],
    installmentProjection,
  } = params

  const byMethod = monthSummary?.by_payment_method || []
  const methodTotal = (key: string) =>
    round2(
      byMethod
        .filter((r) => r.payment_method === key)
        .reduce((sum, r) => sum + Math.max(0, Number(r.total || 0)), 0)
    )

  // 1. Credit card invoices for the selected month
  let cardsCommitted = 0
  if (creditCards.length > 0) {
    for (const card of creditCards) {
      const upcomingMatch = card.upcoming_invoices?.find((u) => u.ym === selectedMonth)
      if (upcomingMatch) {
        cardsCommitted += Math.max(0, Number(upcomingMatch.total || 0))
      } else if (card.due_invoice_month === selectedMonth) {
        cardsCommitted += Math.max(0, Number(card.due_invoice_total || 0))
      } else if (card.open_invoice_month === selectedMonth) {
        cardsCommitted += Math.max(0, Number(card.open_invoice_total || 0))
      }
    }
    // If no card matched the exact month key but we have credit card spend in monthSummary, use it
    if (cardsCommitted === 0) {
      const cardSpend = methodTotal('credit_card')
      cardsCommitted = cardSpend > 0 ? cardSpend : 0
    }
  } else {
    cardsCommitted = methodTotal('credit_card')
  }
  cardsCommitted = round2(cardsCommitted)

  // 2. Fixed recurring bills (not yet generated & non-credit-card) + boletos in month
  const boletosTotal = methodTotal('boleto')
  const pendingRecurringNonCard = round2(
    recurringRules
      .filter(
        (r) =>
          r.is_active &&
          r.type === 'expense' &&
          !r.generated_this_month &&
          (r.payment_method || 'boleto') !== 'credit_card'
      )
      .reduce((sum, r) => sum + Math.max(0, Number(r.amount || 0)), 0)
  )
  const fixedAndBoletosCommitted = round2(boletosTotal + pendingRecurringNonCard)

  // 3. Total committed (graceful fallback to total_expenses only if both structured buckets are 0)
  let totalCommitted = round2(cardsCommitted + fixedAndBoletosCommitted)
  let usedExpenseFallback = false
  if (totalCommitted === 0 && monthSummary && Number(monthSummary.total_expenses || 0) > 0) {
    totalCommitted = round2(Math.abs(Number(monthSummary.total_expenses)))
    usedExpenseFallback = true
  }

  // 4. Installments context (informational — not double-counted on top of card invoices)
  const currentProjMonth = installmentProjection?.months?.find((m) => m.month === selectedMonth)
  const installmentsThisMonth = round2(
    Number(monthSummary?.installment_expenses ?? currentProjMonth?.total_committed ?? 0)
  )
  const installmentsCountThisMonth = Number(
    monthSummary?.installment_count ?? currentProjMonth?.installments_count ?? 0
  )
  const futureInstallmentsCommitted = round2(
    (installmentProjection?.months || [])
      .filter((m) => m.month > selectedMonth)
      .reduce((sum, m) => sum + Math.max(0, Number(m.total_committed || 0)), 0)
  )

  const freeAfterCommitted = round2(totalBankCash - totalCommitted)
  const committedRatioPct =
    totalBankCash > 0
      ? Math.round((totalCommitted / totalBankCash) * 100)
      : totalCommitted > 0
        ? 100
        : 0

  let healthStatus: LiquidityHealthStatus = 'healthy'
  if (freeAfterCommitted < 0) {
    healthStatus = 'deficit'
  } else if (committedRatioPct > 75) {
    healthStatus = 'tight'
  }

  return {
    cardsCommitted,
    fixedAndBoletosCommitted,
    totalCommitted,
    usedExpenseFallback,
    installmentsThisMonth,
    installmentsCountThisMonth,
    futureInstallmentsCommitted,
    freeAfterCommitted,
    committedRatioPct,
    healthStatus,
  }
}

function round2(n: number): number {
  return Math.round((n + Number.EPSILON) * 100) / 100
}
