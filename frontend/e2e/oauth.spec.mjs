import { test, expect } from '@playwright/test'

test.use({ baseURL: 'http://127.0.0.1:5173', viewport: { width: 1280, height: 900 } })

test('OAuth provider options are available only when configured', async ({ page }) => {
    await page.route('**/api/auth/oauth/config/', route => route.fulfill({ json: { providers: { google: true, github: false }, linked: [] } }))
    await page.goto('/login')
    await expect(page.getByRole('button', { name: /continue with google/i })).toBeEnabled()
    await expect(page.getByRole('button', { name: /continue with github/i })).toBeDisabled()
    await page.goto('/register')
    await expect(page.getByRole('button', { name: /continue with google/i })).toBeEnabled()
    await expect(page.getByRole('button', { name: /continue with github/i })).toBeDisabled()
})

for (const provider of ['google', 'github']) {
    test(provider + ' authorization redirects to Folio and completes via a browser exchange (mock providers)', async ({ page }) => {
        const endpoint = provider === 'google' ? 'https://accounts.google.com/o/oauth2/v2/auth' : 'https://github.com/login/oauth/authorize'
        await page.route('**/api/auth/oauth/config/', route => route.fulfill({ json: { providers: { google: true, github: true }, linked: [] } }))
        await page.route('**/api/auth/oauth/' + provider + '/start/', async route => {
            expect(route.request().postDataJSON()).toEqual({ mode: 'login' })
            await route.fulfill({ json: { authorization_url: endpoint + '?state=fake' } })
        })
        // A separate browser navigation from the simulated consent screen is
        // intentional: Playwright does not intercept every hop in a redirect chain.
        await page.route(endpoint + '**', route => route.fulfill({
            status: 200, contentType: 'text/html',
            body: '<a href="http://127.0.0.1:5173/api/auth/oauth/' + provider + '/callback/?state=fake&amp;code=mock">Authorize Folio</a>',
        }))
        await page.route('**/api/auth/oauth/' + provider + '/callback/**', route => route.fulfill({
            status: 302, headers: { location: '/oauth/complete?result=ready' },
        }))
        await page.route('**/api/auth/oauth/exchange/', async route => {
            const body = route.request().postDataJSON()
            if (!body.username) return route.fulfill({ json: { choose_username: true, provider } })
            expect(body.username).toBe('mock_reader')
            return route.fulfill({ json: { user: { id: 999, username: 'mock_reader', email: 'reader@example.test' }, tokens: { access: 'mock-access', refresh: 'mock-refresh' } } })
        })
        await page.route('**/api/posts/**', route => route.fulfill({ json: { count: 0, results: [], notifications: [], unread_count: 0 } }))
        await page.route('**/api/auth/notifications/', route => route.fulfill({ json: { unread_count: 0, notifications: [] } }))
        await page.goto('/login')
        await page.getByRole('button', { name: new RegExp('Continue with ' + provider, 'i') }).click()
        await page.getByRole('link', { name: 'Authorize Folio' }).click()
        await expect(page).toHaveURL(/\/oauth\/complete\?result=ready$/)
        await page.getByRole('button', { name: 'Complete authorization' }).click()
        await page.getByLabel('Public username').fill('mock_reader')
        await page.getByRole('button', { name: 'Create account' }).click()
        await expect(page).toHaveURL(/\/posts$/)
        expect(await page.evaluate(() => JSON.parse(localStorage.getItem('folio_session')).user.username)).toBe('mock_reader')
    })
}
