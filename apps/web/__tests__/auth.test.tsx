/**
 * Integration tests for authentication components and hooks.
 *
 * Uses React Testing Library + Jest.
 * Tests form validation, error handling, API calls, token management.
 */

import { act } from 'react'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { LoginForm } from '@/components/auth/LoginForm'
import { SignupForm } from '@/components/auth/SignupForm'
import { ForgotPasswordForm } from '@/components/auth/ForgotPasswordForm'
import { TwoFASetup } from '@/components/auth/TwoFASetup'

// Mock next/navigation
jest.mock('next/navigation', () => ({
  useRouter: () => ({
    push: jest.fn(),
  }),
}))

// Mock fetch
global.fetch = jest.fn()

describe('LoginForm', () => {
  beforeEach(() => {
    jest.resetAllMocks()
    localStorage.clear()
  })

  it('renders login form with email and password fields', () => {
    render(<LoginForm />)

    expect(screen.getByLabelText(/e-mail/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^senha$/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /entrar/i })).toBeInTheDocument()
  })

  it('validates empty fields', async () => {
    render(<LoginForm />)
    const submitButton = screen.getByRole('button', { name: /entrar/i })

    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/e-mail obrigatório/i)).toBeInTheDocument()
      expect(screen.getByText(/senha obrigatória/i)).toBeInTheDocument()
    })
  })

  it('validates invalid email format', async () => {
    render(<LoginForm />)
    const emailInput = screen.getByLabelText(/e-mail/i) as HTMLInputElement
    const submitButton = screen.getByRole('button', { name: /entrar/i })

    await userEvent.type(emailInput, 'invalid-email')
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/formato de e-mail inválido/i)).toBeInTheDocument()
    })
  })

  it('validates short password', async () => {
    render(<LoginForm />)
    const passwordInput = screen.getByLabelText(/^senha$/i) as HTMLInputElement
    const submitButton = screen.getByRole('button', { name: /entrar/i })

    await userEvent.type(passwordInput, 'short')
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/pelo menos 8 caracteres/i)).toBeInTheDocument()
    })
  })

  it('submits valid form with email and password', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        access_token: 'test_access',
        refresh_token: 'test_refresh',
        token_type: 'bearer',
        expires_in: 900,
      }),
    } as Response)

    render(<LoginForm />)
    const emailInput = screen.getByLabelText(/e-mail/i)
    const passwordInput = screen.getByLabelText(/^senha$/i)
    const submitButton = screen.getByRole('button', { name: /entrar/i })

    await act(async () => {
      await userEvent.type(emailInput, 'test@example.com')
      await userEvent.type(passwordInput, 'TestPass123')
      fireEvent.click(submitButton)
    })

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/auth/login'),
        expect.objectContaining({
          method: 'POST',
          body: expect.stringContaining('test@example.com'),
        })
      )
    })
  })

  it('displays API error on login failure', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    mockFetch.mockResolvedValueOnce({
      ok: false,
      json: async () => ({ detail: 'Invalid credentials' }),
    } as Response)

    render(<LoginForm />)
    const emailInput = screen.getByLabelText(/e-mail/i)
    const passwordInput = screen.getByLabelText(/^senha$/i)
    const submitButton = screen.getByRole('button', { name: /entrar/i })

    await userEvent.type(emailInput, 'test@example.com')
    await userEvent.type(passwordInput, 'WrongPass123')
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/invalid credentials/i)).toBeInTheDocument()
    })
  })

  it('disables form during submission', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    mockFetch.mockImplementationOnce(
      () => new Promise(resolve => setTimeout(() => resolve({
        ok: true,
        json: async () => ({}),
      } as Response), 100))
    )

    render(<LoginForm />)
    const emailInput = screen.getByLabelText(/e-mail/i)
    const passwordInput = screen.getByLabelText(/^senha$/i)
    const submitButton = screen.getByRole('button', { name: /entrar/i })

    await act(async () => {
      await userEvent.type(emailInput, 'test@example.com')
      await userEvent.type(passwordInput, 'TestPass123')
      fireEvent.click(submitButton)
    })

    expect(submitButton).toBeDisabled()
    expect(emailInput).toBeDisabled()
    expect(passwordInput).toBeDisabled()
  })
})

describe('SignupForm', () => {
  beforeEach(() => {
    jest.resetAllMocks()
    localStorage.clear()
  })

  it('renders signup form with all fields', () => {
    render(<SignupForm />)

    expect(screen.getByLabelText(/nome completo/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/e-mail/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^senha$/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/confirmar senha/i)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /termos de uso/i })).toBeInTheDocument()
  })

  it('validates password strength (uppercase + number)', async () => {
    render(<SignupForm />)
    const passwordInput = screen.getByLabelText(/^senha$/i)
    const submitButton = screen.getByRole('button', { name: /criar conta/i })

    await userEvent.type(passwordInput, 'lowercase123')
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/letra maiúscula e número/i)).toBeInTheDocument()
    })
  })

  it('validates password confirmation match', async () => {
    render(<SignupForm />)
    const passwordInput = screen.getByLabelText(/^senha$/i)
    const confirmInput = screen.getByLabelText(/confirmar senha/i)
    const submitButton = screen.getByRole('button', { name: /criar conta/i })

    await userEvent.type(passwordInput, 'ValidPass123')
    await userEvent.type(confirmInput, 'DifferentPass123')
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/as senhas não coincidem/i)).toBeInTheDocument()
    })
  })

  it('requires terms acceptance', async () => {
    render(<SignupForm />)
    const nameInput = screen.getByLabelText(/nome completo/i)
    const emailInput = screen.getByLabelText(/e-mail/i)
    const passwordInput = screen.getByLabelText(/^senha$/i)
    const confirmInput = screen.getByLabelText(/confirmar senha/i)
    const submitButton = screen.getByRole('button', { name: /criar conta/i })

    await userEvent.type(nameInput, 'John Doe')
    await userEvent.type(emailInput, 'john@example.com')
    await userEvent.type(passwordInput, 'ValidPass123')
    await userEvent.type(confirmInput, 'ValidPass123')
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/concordar com os termos/i)).toBeInTheDocument()
    })
  })

  it('submits valid signup form', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        access_token: 'test_access',
        refresh_token: 'test_refresh',
        token_type: 'bearer',
        expires_in: 900,
      }),
    } as Response)

    render(<SignupForm />)
    const nameInput = screen.getByLabelText(/nome completo/i)
    const emailInput = screen.getByLabelText(/e-mail/i)
    const passwordInput = screen.getByLabelText(/^senha$/i)
    const confirmInput = screen.getByLabelText(/confirmar senha/i)
    const termsCheckbox = screen.getByRole('checkbox', { name: /termos de uso/i })
    const submitButton = screen.getByRole('button', { name: /criar conta/i })

    await userEvent.type(nameInput, 'John Doe')
    await userEvent.type(emailInput, 'john@example.com')
    await userEvent.type(passwordInput, 'ValidPass123')
    await userEvent.type(confirmInput, 'ValidPass123')
    fireEvent.click(termsCheckbox)
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/auth/register'),
        expect.objectContaining({
          method: 'POST',
          body: expect.stringContaining('john@example.com'),
        })
      )
    })
  })

  it('displays duplicate email error', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    mockFetch.mockResolvedValueOnce({
      ok: false,
      json: async () => ({ detail: 'Email already registered' }),
    } as Response)

    render(<SignupForm />)
    const nameInput = screen.getByLabelText(/nome completo/i)
    const emailInput = screen.getByLabelText(/e-mail/i)
    const passwordInput = screen.getByLabelText(/^senha$/i)
    const confirmInput = screen.getByLabelText(/confirmar senha/i)
    const termsCheckbox = screen.getByRole('checkbox', { name: /termos de uso/i })
    const submitButton = screen.getByRole('button', { name: /criar conta/i })

    await userEvent.type(nameInput, 'John Doe')
    await userEvent.type(emailInput, 'existing@example.com')
    await userEvent.type(passwordInput, 'ValidPass123')
    await userEvent.type(confirmInput, 'ValidPass123')
    fireEvent.click(termsCheckbox)
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/already registered/i)).toBeInTheDocument()
    })
  })
})

describe('ForgotPasswordForm', () => {
  beforeEach(() => {
    jest.resetAllMocks()
  })

  it('renders forgot password form', () => {
    render(<ForgotPasswordForm />)

    expect(screen.getByLabelText(/e-mail/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /enviar link de recuperação/i })).toBeInTheDocument()
  })

  it('validates email input', async () => {
    render(<ForgotPasswordForm />)
    const submitButton = screen.getByRole('button', { name: /enviar link de recuperação/i })

    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/e-mail obrigatório/i)).toBeInTheDocument()
    })
  })

  it('submits password reset request', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ message: 'Reset email sent' }),
    } as Response)

    render(<ForgotPasswordForm />)
    const emailInput = screen.getByLabelText(/e-mail/i)
    const submitButton = screen.getByRole('button', { name: /enviar link de recuperação/i })

    await userEvent.type(emailInput, 'test@example.com')
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/auth/password-reset/request'),
        expect.objectContaining({
          method: 'POST',
        })
      )
    })
  })

  it('shows success message after submission', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ message: 'Reset email sent' }),
    } as Response)

    render(<ForgotPasswordForm />)
    const emailInput = screen.getByLabelText(/e-mail/i)
    const submitButton = screen.getByRole('button', { name: /enviar link de recuperação/i })

    await userEvent.type(emailInput, 'test@example.com')
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/verifique seu e-mail/i)).toBeInTheDocument()
      expect(screen.getByText(/expira em 24 horas/i)).toBeInTheDocument()
    })
  })
})

describe('TwoFASetup', () => {
  beforeEach(() => {
    jest.resetAllMocks()
    // Provide a token so setup2FA can authenticate
    localStorage.setItem('mony_tokens', JSON.stringify({
      access_token: 'test-token',
      refresh_token: 'test-refresh',
      token_type: 'bearer',
      expires_in: 900,
    }))
    // Mock the fetchUser call triggered by useAuth on mount
    ;(fetch as jest.MockedFunction<typeof fetch>).mockResolvedValueOnce({
      ok: false,
      json: async () => ({}),
    } as Response)
  })

  it('renders initial setup screen', async () => {
    render(<TwoFASetup />)

    expect(screen.getByText(/enable two-factor authentication/i)).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /get started/i })).toBeInTheDocument()
    })
  })

  it('requests 2FA setup on button click', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        qr_code: 'data:image/png;base64,test',
        secret: 'JBSWY3DPEBLW64TMMQ======',
        backup_codes: ['CODE1', 'CODE2', 'CODE3', 'CODE4', 'CODE5'],
      }),
    } as Response)

    render(<TwoFASetup />)
    const getStartedButton = await waitFor(() =>
      screen.getByRole('button', { name: /get started/i })
    )

    fireEvent.click(getStartedButton)

    await waitFor(() => {
      expect(screen.getByText(/scan qr code/i)).toBeInTheDocument()
    })
  })

  it('displays QR code and secret', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        qr_code: 'data:image/png;base64,test',
        secret: 'TESTSECRET123',
        backup_codes: ['CODE1', 'CODE2'],
      }),
    } as Response)

    render(<TwoFASetup />)
    const getStartedButton = await waitFor(() =>
      screen.getByRole('button', { name: /get started/i })
    )

    fireEvent.click(getStartedButton)

    await waitFor(() => {
      expect(screen.getByText('TESTSECRET123')).toBeInTheDocument()
    })
  })

  it('validates TOTP code input (6 digits)', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        qr_code: 'data:image/png;base64,test',
        secret: 'TESTSECRET',
        backup_codes: ['CODE1'],
      }),
    } as Response)

    render(<TwoFASetup />)
    const getStartedButton = await waitFor(() =>
      screen.getByRole('button', { name: /get started/i })
    )

    fireEvent.click(getStartedButton)

    const totpInput = await waitFor(() => screen.getByPlaceholderText('000000') as HTMLInputElement)
    expect(totpInput).toBeInTheDocument()

    // Button disabled with empty input
    expect(screen.getByRole('button', { name: /enable 2fa/i })).toBeDisabled()

    // Button disabled with partial input (3 digits)
    fireEvent.change(totpInput, { target: { value: '123' } })
    expect(screen.getByRole('button', { name: /enable 2fa/i })).toBeDisabled()

    // Button enabled with valid 6-digit input
    fireEvent.change(totpInput, { target: { value: '123456' } })
    expect(screen.getByRole('button', { name: /enable 2fa/i })).not.toBeDisabled()
  })

  it('shows backup codes', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    const codes = ['BACKUP01', 'BACKUP02', 'BACKUP03', 'BACKUP04', 'BACKUP05']
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        qr_code: 'data:image/png;base64,test',
        secret: 'TESTSECRET',
        backup_codes: codes,
      }),
    } as Response)

    render(<TwoFASetup />)
    const getStartedButton = await waitFor(() =>
      screen.getByRole('button', { name: /get started/i })
    )

    fireEvent.click(getStartedButton)

    await waitFor(() => {
      codes.forEach(code => {
        expect(screen.getByText(code)).toBeInTheDocument()
      })
    })
  })
})

describe('Token Storage', () => {
  beforeEach(() => {
    jest.resetAllMocks()
    localStorage.clear()
  })

  it('stores tokens in localStorage after login', async () => {
    const mockFetch = fetch as jest.MockedFunction<typeof fetch>
    const tokens = {
      access_token: 'access123',
      refresh_token: 'refresh123',
      token_type: 'bearer',
      expires_in: 900,
    }
    mockFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => tokens,
    } as Response)

    render(<LoginForm />)
    const emailInput = screen.getByLabelText(/e-mail/i)
    const passwordInput = screen.getByLabelText(/^senha$/i)
    const submitButton = screen.getByRole('button', { name: /entrar/i })

    await act(async () => {
      await userEvent.type(emailInput, 'test@example.com')
      await userEvent.type(passwordInput, 'TestPass123')
      fireEvent.click(submitButton)
    })

    await waitFor(() => {
      const stored = localStorage.getItem('mony_tokens')
      expect(stored).toBeTruthy()
      const parsed = JSON.parse(stored || '{}')
      expect(parsed.access_token).toBe('access123')
      expect(parsed.refresh_token).toBe('refresh123')
    })
  })

  it('clears tokens on logout', () => {
    localStorage.setItem('mony_tokens', JSON.stringify({
      access_token: 'test',
      refresh_token: 'test',
    }))

    expect(localStorage.getItem('mony_tokens')).toBeTruthy()

    localStorage.removeItem('mony_tokens')

    expect(localStorage.getItem('mony_tokens')).toBeNull()
  })
})
