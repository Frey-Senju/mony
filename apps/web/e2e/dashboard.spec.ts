import { test, expect } from '@playwright/test'
import { loginAs } from './fixtures/auth'

/**
 * E2E Tests: Dashboard (Unified Open Finance Bank Cash + Committed Hero & Visual Analytics)
 */

const TEST_EMAIL = 'testuser@example.com'
const TEST_PASSWORD = 'Test@123456'

test.describe('Dashboard', () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page, TEST_EMAIL, TEST_PASSWORD)
  })

  test('should display minimal dashboard header with greeting and Nova Transação CTA', async ({ page }) => {
    await expect(page.locator('header h1').first()).toContainText(/Bom dia|Boa tarde|Boa noite/i)
    await expect(page.locator('button:has-text("Nova Transação")')).toBeVisible()
  })

  test('should display focused hero with Dinheiro no Banco and Comprometido', async ({ page }) => {
    const hero = page.locator('[data-testid="dashboard-hero"]')
    await expect(hero).toBeVisible()
    await expect(hero.getByRole('heading', { name: /Dinheiro no Banco/i })).toBeVisible()
    await expect(hero.getByRole('heading', { name: /Comprometido/i })).toBeVisible()
  })

  test('should display visual analytics section', async ({ page }) => {
    await expect(page.getByRole('heading', { name: /Análise Visual/i })).toBeVisible()
    await expect(page.locator('[data-testid="dashboard-charts-showcase"]')).toBeVisible()
  })

  test('should display transaction spreadsheet and advanced filters toggle', async ({ page }) => {
    await expect(page.getByRole('heading', { name: /Planilha de Transações/i })).toBeVisible()
    await expect(page.locator('button:has-text("Filtros avançados")')).toBeVisible()
  })

  test('should open transaction modal on "Nova Transação" click', async ({ page }) => {
    await page.click('button:has-text("Nova Transação")')
    await page.waitForSelector('h2:has-text("Nova Transação")', { timeout: 5000 })
    await expect(page.locator('label:has-text("Descrição")')).toBeVisible()
    await expect(page.locator('label:has-text("Valor")')).toBeVisible()
  })
})
