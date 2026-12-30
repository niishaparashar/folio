import { useEffect, useState } from 'react'
import { authAPI, errorMessage } from '../api/axios'
import './EmailOtp.css'

export default function PasswordReset({ initialEmail = '', onDone, onCancel }) {
    const [email, setEmail] = useState(initialEmail)
    const [challenge, setChallenge] = useState(null)
    const [code, setCode] = useState('')
    const [password, setPassword] = useState('')
    const [confirm, setConfirm] = useState('')
    const [waitUntil, setWaitUntil] = useState(0)
    const [wait, setWait] = useState(0)
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')

    useEffect(() => {
        if (!waitUntil) return
        const tick = () => setWait(Math.max(0, Math.ceil((waitUntil - Date.now()) / 1000)))
        const timer = setInterval(tick, 1000)
        return () => clearInterval(timer)
    }, [waitUntil])

    function cooldown(seconds) {
        setWait(seconds)
        setWaitUntil(Date.now() + seconds * 1000)
    }

    async function requestCode(e) {
        e?.preventDefault()
        setBusy(true)
        setError('')
        setCode('')
        try {
            const { data } = await authAPI.requestResetOtp({ email })
            if (!data.challenge_id) throw new Error('Incomplete reset response')
            setChallenge(data.challenge_id)
            cooldown(data.resend_after || 60)
        } catch (err) {
            setError(errorMessage(err, 'Could not request a reset code. Try again.'))
            if (err.response?.status === 429) cooldown(Number(err.response?.data?.retry_after) || 60)
        } finally { setBusy(false) }
    }

    async function finish(e) {
        e.preventDefault()
        setError('')
        if (password !== confirm) {
            setError('The two passwords do not match.')
            return
        }
        setBusy(true)
        try {
            await authAPI.completePasswordReset({
                email, challenge_id: challenge, code, password,
            })
            setCode('')
            setPassword('')
            setConfirm('')
            onDone(email)
        } catch (err) {
            setError(errorMessage(err, 'Could not reset your password. Try again.'))
        } finally { setBusy(false) }
    }

    function changeEmail() {
        setChallenge(null)
        setCode('')
        setPassword('')
        setConfirm('')
        setWaitUntil(0)
        setWait(0)
        setError('')
    }

    return (
        <div className="folio-otp-section">
            <p>{challenge ? 'Enter your reset code and choose a new password.' : 'Forgot your password? Enter the email address associated with your account.'}</p>
            {error && <p role="alert" className="folio-otp-error">{error}</p>}
            <form onSubmit={challenge ? finish : requestCode} className="folio-otp-section">
                <label>
                    Email
                    <input type="email" aria-label="Reset email" autoComplete="email"
                        value={email} onChange={e => setEmail(e.target.value)} disabled={busy || Boolean(challenge)}
                        maxLength={254} required />
                </label>
                {challenge && <>
                    <p role="status">If an eligible account exists, a password reset code has been sent.</p>
                    <label>
                        Reset code
                        <input type="text" aria-label="Reset code" inputMode="numeric" autoComplete="one-time-code"
                            pattern="[0-9]{6}" minLength={6} maxLength={6} value={code}
                            onChange={e => setCode(e.target.value.replace(/[^0-9]/g, ''))} required />
                    </label>
                    <label>
                        New password
                        <input type="password" aria-label="New password" autoComplete="new-password"
                            minLength={12} maxLength={128} value={password}
                            onChange={e => setPassword(e.target.value)} required />
                    </label>
                    <label>
                        Confirm new password
                        <input type="password" aria-label="Confirm new password" autoComplete="new-password"
                            minLength={12} maxLength={128} value={confirm}
                            onChange={e => setConfirm(e.target.value)} required />
                    </label>
                </>}
                <button type="submit" className="folio-otp-submit" disabled={busy || (!challenge && wait > 0)}>
                    {busy ? 'Please wait…' : challenge ? 'Reset password' : 'Send reset code'}
                </button>
                {challenge && <div className="folio-otp-actions">
                    <button type="button" disabled={busy || wait > 0} onClick={requestCode}>
                        {wait > 0 ? 'Resend in ' + wait + 's' : 'Resend reset code'}
                    </button>
                    <button type="button" disabled={busy} onClick={changeEmail}>Change email</button>
                </div>}
            </form>
            <button type="button" disabled={busy} onClick={onCancel}>Back to sign in</button>
        </div>
    )
}
