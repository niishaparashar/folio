import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { getSession } from '../api/session'
import './OAuthOptions.css'

const names = { google: 'Google', github: 'GitHub' }
const base = '/api/auth/oauth/'

async function oauthRequest(path, body) {
    const token = getSession()?.access
    const headers = { Accept: 'application/json' }
    if (token) headers.Authorization = 'Bearer ' + token
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    const response = await fetch(base + path, {
        method: body === undefined ? 'GET' : 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers,
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    })
    let data
    try { data = await response.json() } catch { throw new Error('Could not reach Folio authentication.') }
    if (!response.ok) throw new Error(data.detail || 'Authorization failed. Please try again.')
    return data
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
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')
    const navigate = useNavigate()
    const { login, user } = useAuth()

    async function finish(event) {
        event.preventDefault()
        setBusy(true)
        setError('')
        try {
            const result = await oauthRequest('exchange/', { username: chooseUsername ? username : '' })
            if (result.choose_username) {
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
        } finally {
            setBusy(false)
        }
    }

    return <main className="folio-auth-page folio-oauth-complete">
        <section className="folio-oauth-card">
            <Link to="/" className="folio-oauth-brand">Folio · the observer</Link>
            <h1>{ready ? (chooseUsername ? 'Choose your username.' : 'Finish authorization.') : 'Authorization not completed.'}</h1>
            {error && <p role="alert" className="folio-oauth-error">{error}</p>}
            {ready ? <form onSubmit={finish}>
                {chooseUsername ? <label>Public username
                    <input autoComplete="username" aria-label="Public username" value={username} onChange={e => setUsername(e.target.value)} required maxLength={50} />
                    <small>Your email and provider profile do not become public.</small>
                </label> : <p>{user ? 'Confirm that you want to connect the provider to your signed-in Folio account.' : 'Continue to your Folio account using the provider you just authorized.'}</p>}
                <button type="submit" disabled={busy}>{busy ? 'Finishing…' : chooseUsername ? 'Create account' : 'Complete authorization'}</button>
            </form> : <p>Return to Folio and start again. No provider password is needed here.</p>}
            <Link to={user ? '/profile/' + encodeURIComponent(user.username) : '/login'}>Return to {user ? 'profile' : 'sign in'}</Link>
        </section>
    </main>
}
