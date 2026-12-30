import React from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { DashboardHero } from '@/components/dashboard/DashboardHero'
import { DashboardChartsShowcase } from '@/components/dashboard/DashboardChartsShowcase'
import {
  computeCommittedSummary,
  computeUnifiedBankSummary,
  type DashboardAccount,
} from '@/lib/dashboard/unifiedMetrics'
import type { LinkedAccount } from '@/lib/api/open-finance'

describe('Unified Dashboard Metrics', () => {
  it('sums checking, savings and cash while excluding credit card debt and separating investments', () => {
    const accounts: DashboardAccount[] = [
      {
        id: 'a1',
        name: 'Nubank Conta',
        type: 'checking',
        balance: 3500.5,
        origin_metadata: { provider: 'pluggy', synced_at: '2026-12-29T10:00:00Z' },
      },
      {
        id: 'a2',
        name: 'Inter Poupança',
        type: 'savings',
        balance: 1499.5,
      },
      {
        id: 'a3',
        name: 'Carteira',
        type: 'cash',
        balance: 200,
      },
      {
        id: 'a4',
        name: 'Cartão Bradesco',
        type: 'credit_card',
        balance: -14224.13,
      },
      {
        id: 'a5',
        name: 'Sofisa CDB',
        type: 'investment',
        balance: 12000,
      },
    ]

    const linked: LinkedAccount[] = [
      {
        id: 'la1',
        institution_id: 'inst-1',
        institution_name: 'Inter',
        account_type: 'savings',
        account_number_last4: null,
        owner_name: 'Cristofer',
        currency: 'BRL',
        is_active: true,
        last_sync_at: '2026-12-29T11:00:00Z',
        sync_status: 'idle',
        provider: 'pluggy',
        created_at: '2026-12-01T00:00:00Z',
      },
    ]

    const summary = computeUnifiedBankSummary(accounts, linked)
    expect(summary.totalBankCash).toBe(5200)
    expect(summary.totalInvestments).toBe(12000)
    expect(summary.bankAccounts).toHaveLength(3)
    expect(summary.creditCardAccounts).toHaveLength(1)
    expect(summary.openFinanceCount).toBe(2)
    expect(summary.lastSyncAt).toBe('2026-12-29T11:00:00Z')
  })

  it('computes committed obligations without double-counting generated or card recurring rules', () => {
    const committed = computeCommittedSummary({
      selectedMonth: '2026-12',
      totalBankCash: 10000,
      monthSummary: {
        total_income: 12000,
        total_expenses: 9500,
        installment_expenses: 1800,
        installment_count: 6,
        by_payment_method: [
          { payment_method: 'credit_card', total: 4200, count: 12 },
          { payment_method: 'boleto', total: 1500, count: 2 },
          { payment_method: 'pix', total: 3800, count: 10 },
        ],
      },
      creditCards: [
        {
          id: 'c1',
          name: 'Visa Infinite',
          due_invoice_month: '2026-12',
          due_invoice_total: 4200,
          upcoming_invoices: [{ ym: '2026-12', label: 'Dez/26', total: 4200 }],
        },
      ],
      recurringRules: [
        {
          id: 'r1',
          type: 'expense',
          amount: 800,
          description: 'Aluguel',
          payment_method: 'boleto',
          is_active: true,
          generated_this_month: false,
        },
        {
          id: 'r2',
          type: 'expense',
          amount: 500,
          description: 'Internet (já gerada)',
          payment_method: 'boleto',
          is_active: true,
          generated_this_month: true,
        },
        {
          id: 'r3',
          type: 'expense',
          amount: 60,
          description: 'Streaming no cartão',
          payment_method: 'credit_card',
          is_active: true,
          generated_this_month: false,
        },
      ],
      installmentProjection: {
        base_month: '2026-12',
        total_future_committed: 5000,
        active_chains_count: 3,
        months: [
          {
            month: '2026-12',
            label: 'Dez/26',
            recorded_total: 1800,
            projected_total: 0,
            total_committed: 1800,
            installments_count: 6,
          },
          {
            month: '2027-01',
            label: 'Jan/27',
            recorded_total: 0,
            projected_total: 1600,
            total_committed: 1600,
            installments_count: 5,
          },
        ],
      },
    })

    // 4200 (card) + 1500 (boleto) + 800 (pending non-card recurring) = 6500
    expect(committed.cardsCommitted).toBe(4200)
    expect(committed.fixedAndBoletosCommitted).toBe(2300)
    expect(committed.totalCommitted).toBe(6500)
    expect(committed.freeAfterCommitted).toBe(3500)
    expect(committed.committedRatioPct).toBe(65)
    expect(committed.healthStatus).toBe('healthy')
    expect(committed.futureInstallmentsCommitted).toBe(1600)
  })
})

describe('DashboardHero & DashboardChartsShowcase', () => {
  const bankSummary = computeUnifiedBankSummary([
    {
      id: 'b1',
      name: 'Nubank',
      type: 'checking',
      balance: 6000,
      origin_metadata: { provider: 'pluggy', synced_at: '2026-12-29T10:00:00Z' },
    },
    {
      id: 'b2',
      name: 'Itaú',
      type: 'savings',
      balance: 4000,
      origin_metadata: { provider: 'pluggy', synced_at: '2026-12-29T10:00:00Z' },
    },
  ])

  const committedSummary = computeCommittedSummary({
    selectedMonth: '2026-12',
    totalBankCash: bankSummary.totalBankCash,
    monthSummary: {
      total_income: 12000,
      total_expenses: 5000,
      installment_expenses: 900,
      installment_count: 3,
      by_payment_method: [
        { payment_method: 'credit_card', total: 3500, count: 8 },
        { payment_method: 'boleto', total: 1500, count: 2 },
      ],
    },
  })

  it('renders Dinheiro no Banco and Comprometido cards and triggers Open Finance sync', () => {
    const onSyncBanks = jest.fn()
    render(
      <DashboardHero
        bankSummary={bankSummary}
        committedSummary={committedSummary}
        monthLabel="Dezembro 2026"
        onSyncBanks={onSyncBanks}
      />
    )

    expect(screen.getByRole('heading', { name: /Dinheiro no Banco/i })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /Comprometido/i })).toBeInTheDocument()
    expect(screen.getByText(/Open Finance · 2 bancos/i)).toBeInTheDocument()
    expect(screen.getByText('Nubank')).toBeInTheDocument()
    expect(screen.getByText('Itaú')).toBeInTheDocument()
    expect(screen.getByTestId('hero-bank-balance')).toHaveTextContent('10.000,00')
    expect(screen.getByTestId('hero-committed-total')).toHaveTextContent('5.000,00')

    fireEvent.click(screen.getByTestId('sync-open-finance-btn'))
    expect(onSyncBanks).toHaveBeenCalledTimes(1)
  })

  it('renders charts showcase and switches between Por Banco and Meios de Pagamento tabs', () => {
    render(
      <DashboardChartsShowcase
        bankSummary={bankSummary}
        committedSummary={committedSummary}
        monthSummary={{
          total_income: 12000,
          total_expenses: 5000,
          by_payment_method: [{ payment_method: 'credit_card', total: 3500, count: 8 }],
        }}
        transactions={[
          {
            id: 't1',
            amount: 3500,
            type: 'expense',
            transaction_date: '2026-12-10',
            category_name: 'Casa',
          },
        ]}
        annualMonths={[
          { ym: '2026-11', short_label: 'Nov', income: 10000, expenses: 4500 },
          { ym: '2026-12', short_label: 'Dez', income: 12000, expenses: 5000 },
        ]}
        categories={[{ name: 'Casa', color: '#0071E3', icon: '🏠' }]}
        selectedMonth="2026-12"
        monthLabel="Dezembro 2026"
      />
    )

    expect(screen.getByText(/Panorama de Liquidez/i)).toBeInTheDocument()
    expect(screen.getByText(/Fluxo Anual/i)).toBeInTheDocument()
    expect(screen.getByText(/Para onde vai o seu dinheiro/i)).toBeInTheDocument()
    expect(screen.getByText(/Saldos por Banco/i)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /Meios de Pagamento/i }))
    expect(screen.getByText(/Gastos por Meio de Pagamento/i)).toBeInTheDocument()
  })
})
