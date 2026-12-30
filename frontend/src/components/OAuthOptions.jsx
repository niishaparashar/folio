import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { authAPI, errorMessage } from '../api/axios'
import './OAuthOptions.css'

const names = { google: 'Google', github: 'GitHub' }

async function oauthRequest(path, body) {
    try {
        const response = body === undefined ? await authAPI.oauthConfig()
            : path === 'exchange/' ? await authAPI.oauthExchange(body)
                : await authAPI.oauthStart(path.split('/')[0], body)
        return response.data
    } catch (error) {
        throw new Error(errorMessage(error, 'Could not complete Folio authorization. Please try again.'), { cause: error })
    }
}

export default function OAuthOptions({ linkMode = false }) {
    const [configuration, setConfiguration] = useState(null)
    const [busy, setBusy] = useState('')
    const [error, setError] = useState('')
    const { sessionId } = useAuth()

    useEffect(() => {
        let active = true
        oauthRequest('config/')
            .then((data) => { if (active) setConfiguration(data) })
            .catch(() => { if (active) setConfiguration({ providers: {}, linked: [] }) })
        return () => { active = false }
    }, [sessionId])

    async function begin(provider) {
        setBusy(provider)
        setError('')
        try {
            const data = await oauthRequest(provider + '/start/', { mode: linkMode ? 'link' : 'login' })
            // No backend-controlled arbitrary navigation destinations.
            const url = new URL(data.authorization_url)
            const expected = provider === 'google' ? 'https://accounts.google.com/o/oauth2/v2/auth' : 'https://github.com/login/oauth/authorize'
            if (url.origin + url.pathname !== expected) throw new Error('Invalid authorization destination.')
            window.location.assign(url.href)
        } catch (err) {
            setError(err.message || 'Could not start authorization.')
            setBusy('')
        }
    }

    if (!configuration) return null
    return (
        <section className="folio-oauth-options" aria-label={linkMode ? 'Connected accounts' : 'Social sign-in'}>
            {linkMode && <h3>Connected accounts</h3>}
            <p>{linkMode ? 'Connect a provider to sign in to this same Folio account.' : 'Or continue with'}</p>
            {error && <p role="alert" className="folio-oauth-error">{error}</p>}
            {Object.entries(names).map(([provider, name]) => {
                const linked = linkMode && configuration.linked?.includes(provider)
                const available = Boolean(configuration.providers?.[provider])
                return (
                    <button key={provider} type="button" disabled={Boolean(busy || linked || !available)} onClick={() => begin(provider)}>
                        {busy === provider ? 'Connecting…' : linked ? name + ' connected' : (linkMode ? 'Connect ' : 'Continue with ') + name}
                        {!available && !linked && <span className="folio-oauth-muted"> · unavailable</span>}
                    </button>
                )
            })}
            {!Object.values(configuration.providers || {}).some(Boolean) && <small>Social sign-in is not configured yet.</small>}
        </section>
    )
}

export function OAuthComplete() {
    const [params] = useSearchParams()
    const ready = params.get('result') === 'ready'
    const [chooseUsername, setChooseUsername] = useState(false)
    const [username, setUsername] = useState('')
    const [confirmProvider, setConfirmProvider] = useState('')
    const [password, setPassword] = useState('')
    const [restartRequired, setRestartRequired] = useState(false)
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')
    const navigate = useNavigate()
    const { login, user } = useAuth()

    async function finish(event) {
        event.preventDefault()
        setBusy(true)
        setError('')
        try {
            const result = await oauthRequest('exchange/', {
                username: chooseUsername ? username : '',
                ...(confirmProvider ? { password } : {}),
            })
            if (result.confirm_password) {
                setConfirmProvider(names[result.provider] || 'this provider')
                setChooseUsername(false)
            } else if (result.choose_username) {
                setChooseUsername(true)
            } else if (result.linked) {
                navigate('/profile/' + encodeURIComponent(result.username), { replace: true })
            } else if (result.user && result.tokens?.access && result.tokens?.refresh) {
                login(result.user, result.tokens.access, result.tokens.refresh)
                navigate('/posts', { replace: true })
            } else {
                throw new Error('Incomplete authentication response.')
            }
        } catch (err) {
            setError(err.message || 'Authorization failed. Please try again.')
            if (err.cause?.response?.data?.restart_required) setRestartRequired(true)
        } finally {
            setPassword('')
            setBusy(false)
        }
    }

    const reasons = {
        browser_state: 'The browser session could not be matched to the authorization. Return to sign in and retry in the same browser and tab.',
        provider_configuration: 'The provider rejected this app’s configuration. Check the client ID, client secret and exact callback URL.',
        provider_code: 'The provider rejected or expired the authorization code. Start a fresh authorization.',
        provider_unavailable: 'Folio could not reach the authorization provider. Check your network and try again.',
        provider_denied: 'Authorization was cancelled or denied. You can start again.',
        identity_keys: 'Folio could not retrieve or identify the provider’s signing key. Try again.',
        identity_claims: 'The provider identity did not pass security verification. Start again; ask the administrator if it persists.',
        email_unverified: 'The provider did not supply a verified email address. Verify it in your provider account and retry.',
        attempt_expired: 'The authorization timed out. Start again.',
        provider_response: 'The provider could not complete authorization. Start again; ask the administrator if it persists.',
    }
    const failure = reasons[params.get('reason')] || 'Return to Folio and start again. No provider password is needed here.'
    return <main className="folio-auth-page folio-oauth-complete">
        <section className="folio-oauth-card">
            <Link to="/" className="folio-oauth-brand">Folio · the observer</Link>
            <h1>{ready && !restartRequired ? (confirmProvider ? 'Connect your existing account.' : chooseUsername ? 'Choose your username.' : 'Finish authorization.') : 'Authorization not completed.'}</h1>
            {error && <p role="alert" className="folio-oauth-error">{error}</p>}
            {ready && !restartRequired ? <form onSubmit={finish}>
                {confirmProvider ? <>
                    <p>An existing Folio account uses this verified email. Confirm your existing Folio password once to connect {confirmProvider}. Future sign-ins through {confirmProvider} will not need this password.</p>
                    <label>Folio password
                        <input type="password" autoComplete="current-password" aria-label="Folio password" value={password} onChange={e => setPassword(e.target.value)} required maxLength={128} />
                    </label>
                    <Link to="/login">Forgot your Folio password? Reset it from sign in.</Link>
                </> : chooseUsername ? <label>Public username
                    <input autoComplete="username" aria-label="Public username" value={username} onChange={e => setUsername(e.target.value)} required maxLength={50} />
                    <small>Your email and provider profile do not become public.</small>
                </label> : <p>{user ? 'Confirm that you want to connect the provider to your signed-in Folio account.' : 'Continue to your Folio account using the provider you just authorized.'}</p>}
                <button type="submit" disabled={busy}>{busy ? 'Finishing…' : confirmProvider ? 'Connect and sign in' : chooseUsername ? 'Create account' : 'Complete authorization'}</button>
            </form> : !restartRequired && <p>{failure}</p>}
            <Link to={user ? '/profile/' + encodeURIComponent(user.username) : '/login'}>Return to {user ? 'profile' : 'sign in'}</Link>
        </section>
    </main>
}
