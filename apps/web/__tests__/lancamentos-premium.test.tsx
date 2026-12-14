/**
 * Lançamentos premium: lista única agrupada por dia (sem grade de cartões),
 * resumo do mês em faixa integrada e edição em drawer sobreposto via portal
 * (nunca formulário inline no meio da página).
 */
import React from 'react'
import { render, screen, fireEvent, within } from '@testing-library/react'
import LancamentosPage from '@/app/dashboard/lancamentos/page'
import type { Transaction } from '@/hooks/useTransactions'

jest.mock('@/components/auth/PrivateRoute', () => ({
  PrivateRoute: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}))

jest.mock('@/stores/auth/useAuth', () => ({
  useAuth: () => ({ tokens: null }),
}))

const tx = (partial: Partial<Transaction>): Transaction =>
  ({
    id: Math.random().toString(36).slice(2),
    user_id: 'u1',
    account_id: 'a1',
    type: 'expense',
    amount: 10,
    currency: 'BRL',
    description: 'Teste',
    transaction_date: '2026-12-10',
    is_recurring: false,
    is_reconciled: true,
    category_id: 'c1',
    category_name: 'Casa',
    category_color: '#EC4899',
    category_icon: '🏠',
    payment_method: 'pix',
    created_at: '2026-12-10T00:00:00Z',
    updated_at: '2026-12-10T00:00:00Z',
    ...partial,
  }) as Transaction

const rows: Transaction[] = [
  tx({ id: 't1', description: 'CELESC', amount: 281.76, transaction_date: '2026-12-07' }),
  tx({
    id: 't2',
    description: 'SALARIO',
    type: 'income',
    amount: 1000,
    transaction_date: '2026-12-07',
    is_reconciled: false,
  }),
  tx({
    id: 't3',
    description: 'GIASSI',
    amount: 57.3,
    transaction_date: '2026-12-06',
    installment_number: 2,
    installment_total: 3,
  }),
]

jest.mock('@/hooks/useTransactions', () => ({
  useTransactions: () => ({
    transactions: rows,
    loading: false,
    fetchTransactions: jest.fn(),
    createTransaction: jest.fn(),
    updateTransaction: jest.fn(),
    deleteTransaction: jest.fn(),
  }),
}))

jest.mock('@/hooks/useCategories', () => ({
  useCategories: () => ({
    categories: [{ id: 'c1', name: 'Casa', color: '#EC4899', icon: '🏠', is_default: true }],
  }),
}))

describe('Lançamentos — lista premium agrupada', () => {
  it('agrupa por dia com líquido do dia e faixa de resumo integrada', () => {
    const { container } = render(<LancamentosPage />)
    // Cabeçalhos de dia
    expect(screen.getByText(/07\/12\/2026/)).toBeInTheDocument()
    expect(screen.getByText(/06\/12\/2026/)).toBeInTheDocument()
    // Resumo em faixa única (não três cartões): Entradas/Saídas/Sobra presentes
    const summary = within(screen.getByLabelText('Resumo do mês'))
    expect(summary.getByText('Entradas')).toBeInTheDocument()
    expect(summary.getByText('Saídas')).toBeInTheDocument()
    expect(summary.getByText('Sobra')).toBeInTheDocument()
    expect(summary.getByText(/R\$\s?1\.000,00/)).toBeInTheDocument()
    // Detalhe da linha: pagamento e parcela legíveis
    expect(screen.getAllByText(/Pix/).length).toBeGreaterThan(0)
    expect(screen.getByText(/Parcela 2\/3/)).toBeInTheDocument()
    expect(screen.getAllByText('Pago').length).toBeGreaterThan(0)
    expect(screen.getByText('Previsto')).toBeInTheDocument()
    // Sem a grade antiga de cartões
    expect(container.querySelector('ul.grid')).toBeNull()
  })

  it('clicar num lançamento abre o editor como diálogo sobreposto (portal), sem expandir a lista', () => {
    render(<LancamentosPage />)
    fireEvent.click(screen.getByRole('button', { name: 'Editar CELESC' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toBeInTheDocument()
    // Portal: o diálogo vive direto no body, fora da árvore da página
    expect(dialog.parentElement).toBe(document.body)
    expect(document.body.style.overflow).toBe('hidden')
    // Fecha com ESC e libera a rolagem
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.body.style.overflow).toBe('')
  })

  it('backdrop fecha o editor', () => {
    render(<LancamentosPage />)
    fireEvent.click(screen.getByRole('button', { name: 'Editar GIASSI' }))
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})
