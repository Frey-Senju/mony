/**
 * Versão mobile PWA: manifest/service worker, Início mobile enxuto e
 * cartões de pendências Open Finance (aprovar em um toque, descartar com
 * confirmação). Nenhuma pendência é aprovada automaticamente.
 */
import React from 'react'
import fs from 'fs'
import path from 'path'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MobileHome } from '@/components/mobile/MobileHome'
import { OpenFinanceApprovalAndClean } from '@/components/open-finance/OpenFinanceApprovalAndClean'

const webRoot = path.join(__dirname, '..')

describe('PWA manifest e service worker', () => {
  it('manifest é instalável: standalone, portrait, start_url e ícones 192/512', () => {
    const manifest = JSON.parse(
      fs.readFileSync(path.join(webRoot, 'public/manifest.webmanifest'), 'utf8')
    )
    expect(manifest.display).toBe('standalone')
    expect(manifest.orientation).toMatch(/portrait/)
    expect(manifest.start_url).toBe('/dashboard')
    expect(manifest.scope).toBe('/')
    const sizes = manifest.icons.map((i: { sizes: string }) => i.sizes)
    expect(sizes).toContain('192x192')
    expect(sizes).toContain('512x512')
    for (const icon of manifest.icons) {
      expect(fs.existsSync(path.join(webRoot, 'public', icon.src))).toBe(true)
    }
    const shortcutUrls = manifest.shortcuts.map((s: { url: string }) => s.url)
    expect(shortcutUrls).toContain('/dashboard/pendencias')
    expect(shortcutUrls).toContain('/dashboard/lancamentos')
  })

  it('service worker mantém push e não intercepta API cross-origin', () => {
    const sw = fs.readFileSync(path.join(webRoot, 'public/sw.js'), 'utf8')
    expect(sw).toContain("addEventListener('push'")
    expect(sw).toContain("addEventListener('notificationclick'")
    expect(sw).toContain('url.origin !== self.location.origin')
  })
})

describe('MobileHome (Início mobile)', () => {
  beforeEach(() => {
    global.fetch = jest.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ pending_count: 3, items: [], calendar_days: [] }),
    }) as unknown as typeof fetch
  })

  it('mostra saldo, gasto vs teto, sobra, pendências e atalhos', async () => {
    render(
      <MobileHome
        token="tok"
        userName="Cristofer Stoffel"
        greeting="Bom dia"
        monthLabel="Dezembro 2026"
        onPrevMonth={() => undefined}
        onNextMonth={() => undefined}
        accounts={[{ id: 'a1', name: 'Conta corrente', balance: 1500 }]}
        currentBalance={1500}
        totalSpent={4000}
        totalIncome={6000}
        budgets={[
          {
            id: 'b1',
            category: 'Casa',
            limit_amount: 5000,
            currency: 'BRL',
            spent_amount: 2500,
            percentage: 50,
            alert_level: 'ok',
            period: { month: 12, year: 2026 },
            created_at: '',
            updated_at: '',
          },
        ]}
      />
    )

    expect(screen.getByTestId('mobile-home')).toBeInTheDocument()
    expect(screen.getByText(/Saldo total/)).toBeInTheDocument()
    expect(screen.getByText(/Gasto vs teto/)).toBeInTheDocument()
    expect(screen.getByText(/Sobra do mês/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Lançar/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Escanear recibo ou fatura/ })).toBeInTheDocument()
    await waitFor(() =>
      expect(screen.getByText(/Pendências do banco/)).toBeInTheDocument()
    )
  })
})

describe('Pendências Open Finance (cartões mobile)', () => {
  const item = {
    id: 'p1',
    mony_account_id: 'a1',
    account_name: 'Conta corrente',
    type: 'expense',
    amount: 123.45,
    description: 'Mercado Exemplo',
    transaction_date: '2026-12-10',
    statement_month: '2026-12',
    suggested_category_name: 'Mercado',
    status: 'pending',
  }

  function mockFetch() {
    const calls: Array<{ url: string; method: string }> = []
    global.fetch = jest.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), method: init?.method || 'GET' })
      if (String(url).includes('/pending/approve') || String(url).includes('/pending/reject')) {
        return {
          ok: true,
          json: async () => ({ approved: 1, rejected: 1 }),
        }
      }
      if (String(url).includes('/imported-summary')) {
        return {
          ok: true,
          json: async () => ({
            transactions_open_finance: 0,
            pending_approval: 1,
            auto_credit_cards: 0,
          }),
        }
      }
      return {
        ok: true,
        json: async () => ({ items: [item], pending_count: 1 }),
      }
    }) as unknown as typeof fetch
    return calls
  }

  it('aprova em um toque pelo endpoint existente', async () => {
    const calls = mockFetch()
    render(<OpenFinanceApprovalAndClean token="tok" />)
    // Cartão mobile + tabela desktop coexistem no DOM (CSS decide); usa o primeiro.
    const [approve] = await screen.findAllByRole('button', {
      name: 'Aprovar Mercado Exemplo',
    })
    fireEvent.click(approve)
    await waitFor(() =>
      expect(
        calls.some((c) => c.url.includes('/open-finance/pluggy/pending/approve') && c.method === 'POST')
      ).toBe(true)
    )
  })

  it('descartar pede confirmação antes de chamar o endpoint', async () => {
    const calls = mockFetch()
    render(<OpenFinanceApprovalAndClean token="tok" />)
    const [discard] = await screen.findAllByRole('button', {
      name: 'Descartar Mercado Exemplo',
    })
    fireEvent.click(discard)
    // Ainda não chamou reject: primeiro confirma.
    expect(calls.some((c) => c.url.includes('/pending/reject'))).toBe(false)
    const confirm = await screen.findByRole('button', { name: 'Descartar' })
    fireEvent.click(confirm)
    await waitFor(() =>
      expect(
        calls.some((c) => c.url.includes('/open-finance/pluggy/pending/reject') && c.method === 'POST')
      ).toBe(true)
    )
  })
})
