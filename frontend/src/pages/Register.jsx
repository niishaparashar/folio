import { useState, useEffect } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { authAPI, errorMessage } from '../api/axios'
import './ProfileAuth.css'
import OAuthOptions from '../components/OAuthOptions'
import RegistrationVerification from '../components/RegistrationVerification'

function Register() {
    const [email, setEmail] = useState('')
    const [username, setUsername] = useState('')
    const [password, setPassword] = useState('')
    const [showPassword, setShowPassword] = useState(false)
    const [error, setError] = useState('')
    const [loading, setLoading] = useState(false)
    const [config, setConfig] = useState(null)
    const [challenge, setChallenge] = useState(null)
    const [code, setCode] = useState('')
    const [waitUntil, setWaitUntil] = useState(0)
    const [wait, setWait] = useState(0)

    const navigate = useNavigate()

    useEffect(() => {
        const controller = new AbortController()
        authAPI.emailOtpConfig(controller.signal).then(({ data }) => {
            if (typeof data.registration_required !== 'boolean') throw new Error('Invalid verification configuration')
            setConfig(data)
        }).catch(err => {
            if (!controller.signal.aborted) setError(errorMessage(err, 'Could not load email verification. Please refresh and try again.'))
        })
        return () => controller.abort()
    }, [])

    useEffect(() => {
        if (!waitUntil) return
        const timer = setInterval(() => setWait(Math.max(0, Math.ceil((waitUntil - Date.now()) / 1000))), 1000)
        return () => clearInterval(timer)
    }, [waitUntil])

    function cooldown(seconds) {
        setWait(seconds)
        setWaitUntil(Date.now() + seconds * 1000)
    }

    async function requestCode() {
        setError('')
        setLoading(true)
        setCode('')
        try {
            const { data } = await authAPI.requestSignupOtp({ email })
            if (!data.challenge_id) throw new Error('Incomplete verification response')
            setChallenge(data.challenge_id)
            cooldown(data.resend_after || 60)
        } catch (err) {
            setError(errorMessage(err, 'Could not send verification code. Try again.'))
            if (err.response?.status === 429) cooldown(Number(err.response?.data?.retry_after) || 60)
        } finally {
            setLoading(false)
        }
    }

    function changeEmail() {
        setChallenge(null); setCode(''); setWait(0); setWaitUntil(0); setError('')
    }

    const handleSubmit = async (e) => {
        e.preventDefault()
        if (!config || (config.registration_required && !config.available)) return
        if (config.registration_required && !challenge) {
            await requestCode()
            return
        }
        setLoading(true)
        setError('')
        try {
            const payload = { email, username, password }
            if (config.registration_required) {
                payload.challenge_id = challenge
                payload.code = code
            }
            await authAPI.register(payload)
            setPassword(''); setCode('')
            navigate('/login')
        } catch (err) {
            setError(errorMessage(err, 'Registration failed. Try again.'))
        } finally {
            setLoading(false)
        }
    }

    return (
        <div className="folio-auth-page" style={styles.container}>
            <div aria-hidden style={styles.grain} />

            <div style={styles.card}>
                <Link to="/" style={{ textDecoration: 'none' }}>
                    <div style={styles.masthead}>
                        <span style={styles.mastheadTitle}>Folio</span>
                        <span style={styles.mastheadSub}> · the observer</span>
                    </div>
                </Link>

                <div style={styles.divider} />

                <p style={styles.kicker}>NEW ACCOUNT · FIRST EDITION</p>
                <h2 style={styles.title}>Start writing.</h2>

                {error && <div role="alert" style={styles.error}>{error}</div>}
                {config?.registration_required && !config.available && <div role="alert" style={styles.error}>
                    Email verification is not configured yet. Please try again later.
                </div>}

                <form onSubmit={handleSubmit} style={styles.form}>
                    <div style={styles.field}>
                        <label style={styles.label}>EMAIL</label>
                        <input
                            type="email" aria-label="Email" autoComplete="email"
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            style={styles.input}
                            placeholder="you@example.com"
                            disabled={loading || Boolean(challenge)}
                            maxLength={254}
                            required
                        />
                    </div>

                    <div style={styles.field}>
                        <label style={styles.label}>USERNAME</label>
                        <input
                            type="text" aria-label="Username" autoComplete="username"
                            value={username}
                            onChange={(e) => setUsername(e.target.value)}
                            style={styles.input}
                            placeholder="yourname"
                            required
                        />
                    </div>

                    <div style={styles.field}>
                        <label style={styles.label}>PASSWORD</label>
                        <div style={{ position: 'relative' }}>
                            <input
                                type={showPassword ? 'text' : 'password'} aria-label="Password" autoComplete="new-password" minLength={12} maxLength={128}
                                value={password}
                                onChange={(e) => setPassword(e.target.value)}
                                style={{ ...styles.input, width: '100%', boxSizing: 'border-box', paddingRight: 70 }}
                                placeholder="••••••••"
                                required
                            />
                            <button
                                type="button"
                                onClick={() => setShowPassword(v => !v)}
                                style={{
                                    position: 'absolute',
                                    right: 6,
                                    top: '50%',
                                    transform: 'translateY(-50%)',
                                    background: 'none',
                                    border: 'none',
                                    cursor: 'pointer',
                                    minHeight: 40,
                                    minWidth: 52,
                                    padding: '0 6px',
                                    color: '#c4bfb6',
                                    fontSize: 12,
                                    fontFamily: 'DM Sans, sans-serif',
                                    fontWeight: 600,
                                }}
                            >
                                {showPassword ? 'HIDE' : 'SHOW'}
                            </button>
                        </div>
                    </div>

                    {challenge && <RegistrationVerification email={email} code={code} setCode={setCode}
                        loading={loading} wait={wait} onResend={requestCode} onChangeEmail={changeEmail} />}
                    <button
                        type="submit"
                        style={loading ? styles.buttonDisabled : styles.button}
                        disabled={loading || !config || (config.registration_required && (!config.available || (!challenge && wait > 0)))}
                    >
                        {loading ? 'PLEASE WAIT…' : config?.registration_required && !challenge ? 'SEND VERIFICATION CODE' : 'CREATE ACCOUNT →'}
                    </button>
                </form>
                <OAuthOptions />

                <div style={styles.divider} />

                <p style={styles.footer}>
                    Already a reader?{' '}
                    <Link to="/login" style={styles.link}>Sign in</Link>
                </p>
            </div>
        </div>
    )
}

const styles = {
    container: {
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        backgroundColor: '#111111',
        fontFamily: 'DM Sans, sans-serif',
        position: 'relative',
        padding: '32px 24px',
    },
    grain: {
        pointerEvents: 'none',
        position: 'fixed',
        inset: 0,
        opacity: 0.045,
        mixBlendMode: 'overlay',
        zIndex: 0,
        backgroundImage: "url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='220' height='220'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0.7 0'/></filter><rect width='100%25' height='100%25' filter='url(%23n)'/></svg>\")",
    },
    card: {
        position: 'relative',
        zIndex: 1,
        width: '100%',
        maxWidth: '460px',
        padding: 'clamp(22px, 5vw, 36px)',
        border: '1px solid #3c3935',
        backgroundColor: '#191817',
    },
    masthead: {
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'baseline',
        gap: 4,
    },
    mastheadTitle: {
        fontSize: 22,
        fontWeight: 600,
        color: '#f3eee6',
        letterSpacing: '-0.3px',
        fontFamily: 'Lora, serif',
    },
    mastheadSub: {
        fontSize: 16,
        color: '#b3aea5',
        fontFamily: 'Lora, serif',
    },
    divider: {
        height: 1,
        background: '#343230',
        margin: '24px 0',
    },
    kicker: {
        fontSize: 11,
        letterSpacing: '0.18em',
        color: '#c3bcb2',
        fontFamily: 'JetBrains Mono, monospace',
        marginBottom: 10,
    },
    title: {
        fontSize: 'clamp(30px, 4vw, 38px)',
        fontWeight: 600,
        color: '#f3eee6',
        marginBottom: 24,
        lineHeight: 1.2,
        letterSpacing: '-0.6px',
        fontFamily: 'Lora, serif',
    },
    error: {
        border: '1px solid #815757',
        backgroundColor: '#2c2020',
        color: '#f6a6a6',
        padding: '10px 12px',
        marginBottom: 16,
        fontSize: 14,
        lineHeight: 1.5,
        overflowWrap: 'anywhere',
        fontFamily: 'DM Sans, sans-serif',
    },
    form: {
        display: 'flex',
        flexDirection: 'column',
        gap: 18,
    },
    field: {
        display: 'flex',
        flexDirection: 'column',
        gap: 7,
        minWidth: 0,
    },
    label: {
        fontSize: 13,
        fontWeight: 500,
        color: '#d1c9be',
        fontFamily: 'DM Sans, sans-serif',
    },
    input: {
        width: '100%',
        minHeight: 42,
        padding: '0 12px',
        background: '#1b1918',
        border: '1px solid #645f56',
        color: '#f2ece3',
        fontSize: 15,
        fontFamily: 'DM Sans, sans-serif',
        borderRadius: 3,
    },
    button: {
        minHeight: 42,
        padding: '0 18px',
        backgroundColor: '#f0e9df',
        color: '#1a1816',
        border: '1px solid #f0e9df',
        borderRadius: 3,
        fontSize: 13,
        fontFamily: 'DM Sans, sans-serif',
        fontWeight: 600,
        cursor: 'pointer',
        marginTop: 4,
    },
    buttonDisabled: {
        minHeight: 42,
        padding: '0 18px',
        backgroundColor: '#f0e9df',
        color: '#1a1816',
        border: '1px solid #f0e9df',
        borderRadius: 3,
        fontSize: 13,
        fontFamily: 'DM Sans, sans-serif',
        fontWeight: 600,
        cursor: 'not-allowed',
        marginTop: 4,
    },
    footer: {
        textAlign: 'center',
        fontSize: 14,
        color: '#c4bfb6',
        fontFamily: 'DM Sans, sans-serif',
        lineHeight: 1.6,
    },
    link: {
        color: '#e7e0d5',
        textDecoration: 'underline',
        textUnderlineOffset: 3,
        fontWeight: 500,
    },
}

export default Register