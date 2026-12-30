import { test, expect } from '@playwright/test'

test.use({ baseURL: 'http://127.0.0.1:5173', viewport: { width: 1280, height: 900 } })

test('register, sign in, recover a saved draft, publish, edit, and search', async ({ page }) => {
    const suffix = Date.now().toString(36)
    const email = `ui-${suffix}@example.test`
    const password = `Folio-disposable-password-${suffix}`
    const headline = `Browser smoke ${suffix}`
    const content = 'Good engineering requires care and clear thinking. I found that small tests make changes safer. This dispatch records a simple observation about debugging and learning from production incidents.'

    await page.goto('/register')
    await page.getByLabel('Email').fill(email)
    await page.getByLabel('Username').fill(`ui_${suffix}`)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: /create account/i }).click()
    await expect(page).toHaveURL(/\/login$/)
    await page.getByLabel('Email').fill(email)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: /sign in/i }).click()
    await expect(page).toHaveURL(/\/posts$/)

    await page.goto('/posts/create')
    await page.getByRole('textbox', { name: 'Headline' }).fill(headline)
    await page.getByRole('textbox', { name: 'Article content' }).fill(content)
    await page.getByLabel(/tags \(comma separated\)/i).fill('browser-testing')
    await expect(page.getByText('Draft saved to Folio')).toBeVisible()
    await page.getByRole('button', { name: 'CLOSE' }).click()
    await expect(page).toHaveURL(/\/posts\/drafts$/)
    await expect(page.getByRole('heading', { name: headline })).toBeVisible()
    await page.getByRole('link', { name: /continue writing/i }).click()
    await expect(page.getByRole('textbox', { name: 'Headline' })).toHaveValue(headline)
    await expect(page.getByRole('textbox', { name: 'Article content' })).toHaveValue(content)
    await page.getByRole('button', { name: /publish/i }).click()
    await expect(page.getByRole('heading', { name: headline })).toBeVisible()
    await page.getByRole('button', { name: /analyze writing style/i }).click()
    await expect(page.getByText('Writing style analysis', { exact: true })).toBeVisible()

    await page.getByRole('link', { name: 'Edit', exact: true }).click()
    await page.getByRole('textbox', { name: 'Headline' }).fill(headline + ' revised')
    await page.getByRole('button', { name: /save changes/i }).click()
    await expect(page.getByRole('heading', { name: headline + ' revised' })).toBeVisible()
    await page.goto('/posts')
    await page.getByLabel('Search posts').fill(headline)
    await page.getByRole('button', { name: 'Search', exact: true }).click()
    await expect(page.getByRole('heading', { name: headline + ' revised' })).toBeVisible()
})
