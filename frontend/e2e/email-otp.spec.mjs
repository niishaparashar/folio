import { test, expect } from '@playwright/test'

test.use({ baseURL: 'http://127.0.0.1:5173', viewport: { width: 390, height: 844 } })

test('email signup requests verification before account creation', async ({ page }) => {
    const challengeId = '11111111-1111-4111-8111-111111111111'
    let otpRequests = 0
    let registrations = 0
    await page.route('**/api/auth/email-otp/config/', route => route.fulfill({
        status: 200, json: { registration_required: true, available: true },
    }))
    await page.route('**/api/auth/email-otp/signup/request/', route => {
        otpRequests += 1
        expect(route.request().postDataJSON()).toEqual({ email: 'test@example.test' })
        return route.fulfill({ status: 202, json: { challenge_id: challengeId, resend_after: 60 } })
    })
    await page.route('**/api/auth/register/', route => {
        registrations += 1
        const data = route.request().postDataJSON()
        expect(data.challenge_id).toBe(challengeId)
        expect(data.code).toBe('123456')
        expect(data.email).toBe('test@example.test')
        expect(data.username).toBe('new.reader')
        expect(data.password).toBe('Folio-SecurePassword!8G')
        return route.fulfill({ status: 201, json: { message: 'User registered successfully' } })
    })
    await page.goto('/register')
    await page.getByLabel('Email', { exact: true }).fill('test@example.test')
    await page.getByLabel('Username', { exact: true }).fill('new.reader')
    await page.getByLabel('Password', { exact: true }).fill('Folio-SecurePassword!8G')
    await page.getByRole('button', { name: 'SEND VERIFICATION CODE' }).click()
    await expect(page.getByLabel('Verification code', { exact: true })).toBeVisible()
    expect(otpRequests).toBe(1)
    expect(registrations).toBe(0)
    await expect(page.getByRole('button', { name: /Resend in/ })).toBeDisabled()
    await page.getByLabel('Verification code', { exact: true }).fill('123456')
    await page.getByRole('button', { name: /CREATE ACCOUNT/ }).click()
    await expect(page).toHaveURL(/\/login$/)
    expect(registrations).toBe(1)
})

test('normal sign-in provides a separate OTP password reset flow', async ({ page }) => {
    const challengeId = '22222222-2222-4222-8222-222222222222'
    let resetRequests = 0
    let resetCompletions = 0
    await page.route('**/api/auth/email-otp/reset/request/', route => {
        resetRequests += 1
        expect(route.request().postDataJSON()).toEqual({ email: 'old@example.test' })
        return route.fulfill({ status: 202, json: { challenge_id: challengeId, resend_after: 60 } })
    })
    await page.route('**/api/auth/email-otp/reset/complete/', route => {
        resetCompletions += 1
        expect(route.request().postDataJSON()).toEqual({
            email: 'old@example.test', challenge_id: challengeId,
            code: '654321', password: 'Folio-NewPassword!28',
        })
        return route.fulfill({ status: 200, json: { message: 'Password reset successfully.' } })
    })
    await page.goto('/login')
    await expect(page.getByLabel('Password', { exact: true })).toBeVisible()
    await expect(page.getByLabel('Reset code', { exact: true })).toHaveCount(0)
    await page.getByRole('button', { name: 'Forgot password?' }).click()
    await page.getByLabel('Reset email', { exact: true }).fill('old@example.test')
    await page.getByRole('button', { name: 'Send reset code' }).click()
    await expect(page.getByLabel('Reset code', { exact: true })).toBeVisible()
    await page.getByLabel('Reset code', { exact: true }).fill('654321')
    await page.getByLabel('New password', { exact: true }).fill('Folio-NewPassword!28')
    await page.getByLabel('Confirm new password', { exact: true }).fill('Folio-NewPassword!28')
    await page.getByRole('button', { name: 'Reset password', exact: true }).click()
    await expect(page.getByRole('status')).toHaveText(/Password reset successfully/)
    await expect(page.getByLabel('Email', { exact: true })).toHaveValue('old@example.test')
    await expect(page.getByLabel('Password', { exact: true })).toHaveValue('')
    expect(resetRequests).toBe(1)
    expect(resetCompletions).toBe(1)
})
