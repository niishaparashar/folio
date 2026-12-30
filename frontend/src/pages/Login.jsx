import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { authAPI, errorMessage } from '../api/axios'
import './ProfileAuth.css'
import OAuthOptions from '../components/OAuthOptions'
import { useAuth } from '../context/AuthContext'
import PasswordReset from '../components/PasswordReset'

function Login() {
    const [email, setEmail] = useState('')
    const [password, setPassword] = useState('')
    const [showPassword, setShowPassword] = useState(false)
    const [error, setError] = useState('')
    const [loading, setLoading] = useState(false)
    const [resetting, setResetting] = useState(false)
    const [notice, setNotice] = useState('')

    const { login } = useAuth()
    const navigate = useNavigate()

    const handleSubmit = async (e) => {
        e.preventDefault()
        setLoading(true)
        setError('')
        try {
            const response = await authAPI.login({ email, password })
            login(response.data.user, response.data.tokens.access, response.data.tokens.refresh)
            navigate('/posts')
        } catch (err) {
            setError(errorMessage(err, 'Login failed. Check your credentials or try again.'))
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

                <p style={styles.kicker}>SIGN IN · READER ACCESS</p>
                <h2 style={styles.title}>{resetting ? 'Reset your password.' : 'Welcome back.'}</h2>

                {error && <div role="alert" style={styles.error}>{error}</div>}
                {!resetting && notice && <p role="status" style={{ ...styles.footer, marginBottom: 15 }}>{notice}</p>}

                {resetting ? <PasswordReset
                    initialEmail={email}
                    onCancel={() => setResetting(false)}
                    onDone={address => {
                        setEmail(address); setPassword(''); setResetting(false)
                        setNotice('Password reset successfully. Sign in with your new password.')
                    }}
                /> : <>
                <form onSubmit={handleSubmit} style={styles.form}>
                    <div style={styles.field}>
                        <label style={styles.label}>EMAIL</label>
                        <input
                            type="email" aria-label="Email" autoComplete="email"
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            style={styles.input}
                            placeholder="you@example.com"
                            required
                        />
                    </div>

                    <div style={styles.field}>
                        <label style={styles.label}>PASSWORD</label>
                        <div style={{ position: 'relative' }}>
                            <input
                                type={showPassword ? 'text' : 'password'} aria-label="Password" autoComplete="current-password"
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

                    <button
                        type="submit"
                        style={loading ? styles.buttonDisabled : styles.button}
                        disabled={loading}
                    >
                        {loading ? 'SIGNING IN...' : 'SIGN IN →'}
                    </button>
                </form>
                <button type="button" className="folio-otp-link" onClick={() => {
                    setPassword(''); setError(''); setNotice(''); setResetting(true)
                }} disabled={loading}>Forgot password?</button>
                <OAuthOptions />

                <div style={styles.divider} />

                <p style={styles.footer}>
                    No account?{' '}
                    <Link to="/register" style={styles.link}>Create one</Link>
                </p>
                </>}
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

export default Login