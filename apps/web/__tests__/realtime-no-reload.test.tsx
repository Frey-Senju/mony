import React, { act } from 'react'
import { render, renderHook, screen, waitFor } from '@testing-library/react'
import { useTransactions } from '@/hooks/useTransactions'
import { EditableSpreadsheetTable } from '@/components/transactions/EditableSpreadsheetTable'

describe('Real-time in-place updates without micro-reloads or scroll jumps', () => {
  afterEach(() => {
    jest.restoreAllMocks()
  })

  it('useTransactions never toggles loading back to true on subsequent refetches', async () => {
    let callCount = 0
    global.fetch = jest.fn(async () => {
      callCount += 1
      return {
        ok: true,
        json: async () => ({
          total: 1,
          items: [
            {
              id: 'tx-1',
              user_id: 'u-1',
              account_id: 'acc-1',
              type: 'expense',
              amount: callCount === 1 ? 100 : 250,
              currency: 'BRL',
              description: callCount === 1 ? 'Mercado Inicial' : 'Mercado Atualizado',
              transaction_date: '2026-12-10',
              is_recurring: false,
              is_reconciled: false,
              created_at: '2026-12-10T00:00:00Z',
              updated_at: '2026-12-10T00:00:00Z',
            },
          ],
        }),
      }
    }) as unknown as typeof fetch

    const { result } = renderHook(() => useTransactions('test-token'))

    await waitFor(() => {
      expect(result.current.transactions).toHaveLength(1)
      expect(result.current.loading).toBe(false)
    })
    expect(result.current.transactions[0].description).toBe('Mercado Inicial')

    // Track whether loading ever flips to true during a background refetch
    let sawLoadingTrue = false
    await act(async () => {
      const p = result.current.fetchTransactions({}, 0, 1000, { silent: true })
      if (result.current.loading) sawLoadingTrue = true
      await p
    })

    expect(sawLoadingTrue).toBe(false)
    expect(result.current.loading).toBe(false)
    expect(result.current.transactions[0].description).toBe('Mercado Atualizado')
    expect(result.current.transactions[0].amount).toBe(250)
  })

  it('EditableSpreadsheetTable keeps rows mounted even when loading is true with existing rows', () => {
    render(
      <EditableSpreadsheetTable
        token="tok"
        loading={true}
        accounts={[{ id: 'acc-1', name: 'Nubank' }]}
        categories={[{ id: 'c1', name: 'Mercado', color: '#0071E3', icon: '🛒', is_default: true }]}
        onRefresh={jest.fn()}
        transactions={[
          {
            id: 'tx-1',
            account_id: 'acc-1',
            type: 'expense',
            amount: 120,
            description: 'Supermercado Central',
            transaction_date: '2026-12-12',
            category_name: 'Mercado',
          },
        ]}
      />
    )

    expect(screen.getByText('Supermercado Central')).toBeInTheDocument()
  })
})
