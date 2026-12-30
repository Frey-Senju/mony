'use client'

import { useState, useCallback, useEffect, useRef } from 'react'

export interface Transaction {
  id: string
  user_id: string
  account_id: string
  type: 'income' | 'expense'
  amount: number
  currency: string
  description: string
  notes?: string
  transaction_date: string
  merchant_name?: string
  is_recurring: boolean
  recurring_pattern?: string
  is_reconciled: boolean
  source?: 'manual' | 'open_finance' | 'spreadsheet' | 'copilot' | string
  external_id?: string | null
  payment_method?: string | null
  installment_number?: number | null
  installment_total?: number | null
  statement_month?: string | null
  original_purchase_date?: string | null
  category_id?: string
  category_name?: string
  category_color?: string
  category_icon?: string
  user_edited?: boolean
  origin_metadata?: Record<string, unknown> | null
  tags?: string[]
  created_at: string
  updated_at: string
}

export interface FilterState {
  accountId?: string
  type?: 'income' | 'expense'
  paymentMethod?: string
  statementMonth?: string
  startDate?: string
  endDate?: string
  search?: string
  isReconciled?: 'reconciled' | 'pending'
}

export interface PaginationState {
  offset: number
  limit: number
  total: number
}

export function useTransactions(token?: string) {
  const [transactions, setTransactions] = useState<Transaction[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [pagination, setPagination] = useState<PaginationState>({
    offset: 0,
    limit: 1000,
    total: 0,
  })
  const hasLoadedRef = useRef(false)

  const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

  const getAuthHeaders = useCallback((): Record<string, string> => {
    const authToken = token || (typeof window !== 'undefined' ? localStorage.getItem('mony_tokens') : null)
    if (!authToken) return {}

    try {
      const tokens = JSON.parse(authToken)
      return {
        Authorization: `Bearer ${tokens.access_token}`,
        'Content-Type': 'application/json',
      }
    } catch {
      return {
        Authorization: `Bearer ${authToken}`,
        'Content-Type': 'application/json',
      }
    }
  }, [token])

  const fetchTransactions = useCallback(
    async (
      filters?: FilterState,
      customOffset?: number,
      customLimit?: number,
      options?: { silent?: boolean }
    ) => {
      const headers = getAuthHeaders()
      if (Object.keys(headers).length === 0) {
        setTransactions([])
        return
      }

      const showLoading = !options?.silent && !hasLoadedRef.current
      if (showLoading) setLoading(true)
      setError(null)

      try {
        const offset = customOffset ?? pagination.offset
        const limit = customLimit ?? pagination.limit

        const queryParams = new URLSearchParams({
          offset: offset.toString(),
          limit: limit.toString(),
        })

        if (filters?.accountId) queryParams.append('account_id', filters.accountId)
        if (filters?.type) queryParams.append('type', filters.type)
        if (filters?.paymentMethod) queryParams.append('payment_method', filters.paymentMethod)
        if (filters?.statementMonth) queryParams.append('statement_month', filters.statementMonth)
        if (filters?.startDate) queryParams.append('start_date', filters.startDate)
        if (filters?.endDate) queryParams.append('end_date', filters.endDate)
        if (filters?.search) queryParams.append('search', filters.search)
        if (filters?.isReconciled === 'reconciled') {
          queryParams.append('is_reconciled', 'true')
        } else if (filters?.isReconciled === 'pending') {
          queryParams.append('is_reconciled', 'false')
        }

        const response = await fetch(`${API_URL}/transactions?${queryParams.toString()}`, {
          method: 'GET',
          headers,
        })

        if (!response.ok) {
          throw new Error(`Failed to fetch transactions: ${response.statusText}`)
        }

        const data = await response.json()
        const normalized: Transaction[] = (data.items || []).map((item: Transaction) => ({
          ...item,
          amount: Number(item.amount) || 0,
        }))
        setTransactions(normalized)
        setPagination({ offset, limit, total: data.total })
        hasLoadedRef.current = true
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Erro ao buscar transações'
        setError(message)
        if (!hasLoadedRef.current) {
          setTransactions([])
        }
      } finally {
        if (showLoading) setLoading(false)
      }
    },
    [pagination.offset, pagination.limit, API_URL, getAuthHeaders]
  )

  useEffect(() => {
    if (token) {
      fetchTransactions({}, 0, 1000)
    }
  }, [token]) // eslint-disable-line react-hooks/exhaustive-deps

  const createTransaction = useCallback(
    async (transactionData: Omit<Transaction, 'id' | 'created_at' | 'updated_at'>) => {
      try {
        const response = await fetch(`${API_URL}/transactions`, {
          method: 'POST',
          headers: getAuthHeaders(),
          body: JSON.stringify(transactionData),
        })

        if (!response.ok) {
          const errBody = await response.json().catch(() => ({}))
          throw new Error(errBody.detail || `Failed to create transaction: ${response.statusText}`)
        }

        const rawNew = await response.json()
        const newTransaction: Transaction = { ...rawNew, amount: Number(rawNew.amount) || 0 }
        setTransactions((prev) => [newTransaction, ...prev])
        return newTransaction
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Erro ao criar transação'
        setError(message)
        throw err
      }
    },
    [API_URL, getAuthHeaders]
  )

  const updateTransaction = useCallback(
    async (id: string, updates: Partial<Transaction>) => {
      try {
        const response = await fetch(`${API_URL}/transactions/${id}`, {
          method: 'PUT',
          headers: getAuthHeaders(),
          body: JSON.stringify(updates),
        })

        if (!response.ok) {
          const errBody = await response.json().catch(() => ({}))
          throw new Error(errBody.detail || `Failed to update transaction: ${response.statusText}`)
        }

        const rawUpdated = await response.json()
        const updated: Transaction = { ...rawUpdated, amount: Number(rawUpdated.amount) || 0 }
        setTransactions((prev) => prev.map((t) => (t.id === id ? updated : t)))
        return updated
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Erro ao atualizar transação'
        setError(message)
        throw err
      }
    },
    [API_URL, getAuthHeaders]
  )

  const deleteTransaction = useCallback(
    async (id: string) => {
      try {
        const response = await fetch(`${API_URL}/transactions/${id}`, {
          method: 'DELETE',
          headers: getAuthHeaders(),
        })

        if (!response.ok) {
          throw new Error(`Failed to delete transaction: ${response.statusText}`)
        }

        setTransactions((prev) => prev.filter((t) => t.id !== id))
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Erro ao deletar transação'
        setError(message)
        throw err
      }
    },
    [API_URL, getAuthHeaders]
  )

  const bulkCategorize = useCallback(
    async (transactionIds: string[], categoryId: string) => {
      const response = await fetch(`${API_URL}/transactions/bulk-categorize`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ transaction_ids: transactionIds, category_id: categoryId }),
      })
      if (!response.ok) {
        const errBody = await response.json().catch(() => ({}))
        throw new Error(errBody.detail || 'Erro ao categorizar transações')
      }
      return response.json()
    },
    [API_URL, getAuthHeaders]
  )

  const reconcileTransaction = useCallback(
    async (id: string, isReconciled: boolean) => {
      return updateTransaction(id, { is_reconciled: isReconciled })
    },
    [updateTransaction]
  )

  const changePage = useCallback((newOffset: number) => {
    setPagination((prev) => ({ ...prev, offset: newOffset }))
  }, [])

  return {
    transactions,
    loading,
    error,
    pagination,
    fetchTransactions,
    createTransaction,
    updateTransaction,
    deleteTransaction,
    bulkCategorize,
    reconcileTransaction,
    changePage,
  }
}
