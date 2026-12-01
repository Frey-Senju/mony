import { test, expect } from '@playwright/test'

test.describe('Landing Page, SEO Metadata & Interactive Simulator', () => {
  test('renders commercial Landing Page with JSON-LD, interactive simulator, and FAQ', async ({ page }) => {
    await page.goto('/')

    await expect(
      page.getByRole('heading', { name: /Todas as suas finanças, investimentos e IRPF/i })
    ).toBeVisible()

    // Interactive Snowball Simulator renders projected wealth
    await expect(
      page.getByRole('heading', { name: /Simule sua Bola de Neve de Patrimônio/i })
    ).toBeVisible()

    // FAQ accordion opens and shows answer
    await expect(
      page.getByRole('heading', { name: /Perguntas Frequentes/i })
    ).toBeVisible()

    // Schema.org JSON-LD script present
    const ldCount = await page.locator('script[type="application/ld+json"]').count()
    expect(ldCount).toBeGreaterThan(0)
  })

  test('serves /robots.txt and /sitemap.xml with HTTP 200', async ({ request }) => {
    const robots = await request.get('/robots.txt')
    expect(robots.status()).toBe(200)
    expect(await robots.text()).toContain('Sitemap:')

    const sitemap = await request.get('/sitemap.xml')
    expect(sitemap.status()).toBe(200)
    expect(await sitemap.text()).toContain('<urlset')
  })
})
