import { useEffect, useState, useRef } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { notificationAPI, errorMessage } from '../api/axios'

function Navbar() {
    const { user, sessionId } = useAuth()
    return <NavbarContent key={sessionId || 'anonymous'} user={user} />
}

function NavbarAvatar({ user }) {
    const [failed, setFailed] = useState(false)
    return (
        <span style={styles.avatar} aria-hidden="true" data-testid="navbar-avatar">
            {user.avatar_url && !failed
                ? <img data-testid="navbar-avatar-image" src={user.avatar_url} alt=""
                    onError={() => setFailed(true)} style={styles.avatarImage} />
                : <span data-testid="navbar-avatar-initial">{user.username.charAt(0).toUpperCase()}</span>}
        </span>
    )
}

function NavbarContent({ user }) {
    const { logout } = useAuth()
    const navigate = useNavigate()
    const notificationRef = useRef(null)
    const headerRef = useRef(null)
    const [showLogoutConfirm, setShowLogoutConfirm] = useState(false)
    const [showNotifications, setShowNotifications] = useState(false)
    const [notifications, setNotifications] = useState([])
    const [unreadCount, setUnreadCount] = useState(0)
    const [notificationError, setNotificationError] = useState('')
    const [notificationLoading, setNotificationLoading] = useState(false)
    const [logoutLoading, setLogoutLoading] = useState(false)
    const sequence = useRef(0)

    useEffect(() => {
        if (!user) return
        let active = true
        const request = ++sequence.current
        notificationAPI.getAll()
            .then(data => {
                if (active && request === sequence.current) {
                    setNotifications(data.notifications)
                    setUnreadCount(data.unread_count)
                }
            })
            .catch(err => { if (active && request === sequence.current) setNotificationError(errorMessage(err, 'Could not load notifications.')) })
        return () => { active = false }
    }, [user])

    useEffect(() => {
        const header = headerRef.current
        if (!header) return
        // The profile photo can create a second navigation row on small screens.
        // Keep the article's sticky Back control below the actual navbar height.
        const measure = () => document.documentElement.style.setProperty('--folio-navbar-height', `${Math.ceil(header.getBoundingClientRect().height)}px`)
        measure()
        const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(measure) : null
        observer?.observe(header)
        window.addEventListener('resize', measure)
        return () => {
            observer?.disconnect()
            window.removeEventListener('resize', measure)
            document.documentElement.style.removeProperty('--folio-navbar-height')
        }
    }, [])

    useEffect(() => {
        const handleClickOutside = e => {
            if (notificationRef.current && !notificationRef.current.contains(e.target))
                setShowNotifications(false)
        }
        document.addEventListener('mousedown', handleClickOutside)
        return () => document.removeEventListener('mousedown', handleClickOutside)
    }, [])

    const openNotifications = async () => {
        if (showNotifications) { setShowNotifications(false); return }
        setShowNotifications(true)
        setNotificationLoading(true)
        setNotificationError('')
        const request = ++sequence.current
        try {
            // Mark both sources as read, then retrieve their authoritative counts.
            // A failed read mutation must not silently clear the count.
            try { await notificationAPI.markRead() }
            catch (err) { setNotificationError(errorMessage(err, 'Could not mark notifications read.')) }
            const data = await notificationAPI.getAll()
            if (request === sequence.current) {
                setNotifications(data.notifications)
                setUnreadCount(data.unread_count)
            }
        } catch (err) {
            if (request === sequence.current) setNotificationError(errorMessage(err, 'Could not load notifications.'))
        } finally { if (request === sequence.current) setNotificationLoading(false) }
    }

    const handleLogout = async () => {
        setLogoutLoading(true)
        try { await logout() }
        catch {
            // Local state is already cleared; report remote revocation failure.
            window.alert('Signed out on this device, but server session revocation could not be confirmed.')
        } finally { navigate('/'); setLogoutLoading(false) }
    }

    return (
        <>
            <header ref={headerRef} className="folio-app-navbar" style={styles.header}>
                <div className="folio-navbar-inner" style={styles.inner}>
                    <div style={styles.left}>
                        <Link to="/posts" style={styles.brand}>
                            Folio
                        </Link>
                    </div>

                    <div className="folio-navbar-right" style={styles.right}>
                        {user ? (
                            <>
                                <Link to="/posts/create" style={styles.writeBtn}>
                                    Write
                                </Link>
                                <Link to="/posts/drafts" style={styles.writeBtn}>Drafts</Link>
                                <div style={styles.divider} />
                                <div style={styles.notificationWrap} ref={notificationRef}>
                                    <button
                                        onClick={openNotifications}
                                        disabled={notificationLoading}
                                        aria-expanded={showNotifications}
                                        style={styles.bellBtn}
                                        aria-label="Notifications"
                                    >
                                        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                                            <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
                                            <path d="M13.73 21a2 2 0 0 1-3.46 0" />
                                        </svg>
                                        {unreadCount > 0 && (
                                            <span style={styles.badge}>
                                                {unreadCount > 9 ? '9+' : unreadCount}
                                            </span>
                                        )}
                                    </button>
                                    {showNotifications && (
                                        <div className="folio-notification-menu" style={styles.notificationMenu}>
                                            <div style={styles.notificationHeader}>
                                                NOTIFICATIONS
                                            </div>
                                            {notificationError && <p role="alert" className="folio-status-error">{notificationError}</p>}
                                            {notificationLoading ? <p style={styles.notificationEmpty}>Loading…</p> : notifications.length === 0 && !notificationError ? (
                                                <p style={styles.notificationEmpty}>
                                                    No notifications yet.
                                                </p>
                                            ) : (
                                                notifications.slice(0, 10).map(item => (
                                                    <Link
                                                        key={`${item.source}-${item.id}`}
                                                        to={item.post_id ? `/posts/${item.post_id}` : `/profile/${item.actor_username}`}
                                                        onClick={() => setShowNotifications(false)}
                                                        style={{ ...styles.notificationItem, fontWeight: item.is_read ? 400 : 600 }}
                                                    >
                                                        <span>{item.message}</span>
                                                        <small style={styles.notificationTime}>
                                                            {new Date(item.created_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                                                        </small>
                                                    </Link>
                                                ))
                                            )}
                                        </div>
                                    )}
                                </div>
                                <div style={styles.divider} />
                                <Link to={`/profile/${user.username}`} style={styles.username}>
                                    <NavbarAvatar key={user.avatar_url || user.username} user={user} />
                                    <span style={styles.usernameLabel}>@{user.username}</span>
                                </Link>
                                <button onClick={() => setShowLogoutConfirm(true)} style={styles.logoutBtn}>
                                    Sign out
                                </button>
                            </>
                        ) : (
                            <>
                                <Link to="/login" style={styles.ghostBtn}>Sign in</Link>
                                <Link to="/register" style={styles.solidBtn}>Get started</Link>
                            </>
                        )}
                    </div>
                </div>
            </header>

            {showLogoutConfirm && (
                <div style={styles.overlay}>
                    <div style={styles.modal}>
                        <h3 style={styles.modalTitle}>Sign out?</h3>
                        <p style={styles.modalText}>
                            You'll need to sign back in to write or interact with posts.
                        </p>
                        <div style={styles.modalActions}>
                            <button onClick={() => setShowLogoutConfirm(false)} style={styles.cancelBtn}>Stay</button>
                            <button onClick={handleLogout} disabled={logoutLoading} style={styles.confirmBtn}>Sign out</button>
                        </div>
                    </div>
                </div>
            )}
        </>
    )
}

const styles = {
    header: {
        position: 'sticky',
        top: 0,
        zIndex: 100,
        backgroundColor: '#111111',
        borderBottom: '1px solid #343230',
        backdropFilter: 'blur(8px)',
    },
    inner: {
        maxWidth: '1100px',
        margin: '0 auto',
        padding: '6px clamp(16px, 3vw, 24px)',
        minHeight: '60px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
    },
    left: {
        display: 'flex',
        alignItems: 'center',
        gap: '32px',
    },
    brand: {
        fontFamily: 'Lora, serif',
        fontSize: '22px',
        fontWeight: '600',
        color: '#f3eee6',
        letterSpacing: '-0.3px',
        textDecoration: 'none',
    },
    right: {
        display: 'flex',
        alignItems: 'center',
        gap: '16px',
    },
    divider: {
        width: '1px',
        height: '20px',
        backgroundColor: 'rgba(255,255,255,0.1)',
    },
    username: {
        display: 'inline-flex',
        alignItems: 'center',
        gap: 7,
        minWidth: 0,
        fontSize: '13px',
        color: '#c4bfb6',
        fontWeight: '500',
        textDecoration: 'none',
    },
    usernameLabel: {
        maxWidth: 'clamp(65px, 18vw, 180px)',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
        minWidth: 0,
    },
    avatar: {
        width: 30,
        height: 30,
        flex: '0 0 30px',
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        overflow: 'hidden',
        borderRadius: '50%',
        border: '1px solid #645f56',
        backgroundColor: '#1b1918',
        color: '#e7e0d5',
        fontFamily: 'Lora, serif',
        fontSize: 14,
        lineHeight: 1,
    },
    avatarImage: {
        display: 'block',
        width: '100%',
        height: '100%',
        objectFit: 'cover',
    },
    notificationWrap: {
        position: 'relative',
    },
    bellBtn: {
        position: 'relative',
        width: '36px',
        height: '36px',
        borderRadius: '50%',
        border: '1px solid #645f56',
        backgroundColor: '#1b1918',
        color: '#e7e0d5',
        cursor: 'pointer',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
    },
    badge: {
        position: 'absolute',
        top: '-4px',
        right: '-4px',
        minWidth: '16px',
        height: '16px',
        padding: '0 4px',
        borderRadius: '999px',
        backgroundColor: '#cc0000',
        color: '#fff',
        fontSize: '10px',
        lineHeight: '16px',
        textAlign: 'center',
    },
    notificationMenu: {
        position: 'absolute',
        top: '40px',
        right: 0,
        width: '300px',
        backgroundColor: '#191817',
        border: '1px solid #3c3935',
        boxShadow: '0 12px 32px rgba(0,0,0,0.5)',
        zIndex: 1001,
        overflow: 'hidden',
    },
    notificationHeader: {
        padding: '12px 14px',
        borderBottom: '1px solid rgba(255,255,255,0.08)',
        fontSize: '11px',
        fontWeight: '600',
        letterSpacing: '0.18em',
        color: '#c3bcb2',
        fontFamily: 'monospace',
    },
    notificationEmpty: {
        margin: 0,
        padding: '16px',
        fontSize: '13px',
        color: '#b3aea5',
        fontFamily: 'DM Sans, sans-serif',
    },
    notificationItem: {
        display: 'flex',
        flexDirection: 'column',
        gap: '4px',
        padding: '12px 14px',
        borderBottom: '1px solid rgba(255,255,255,0.06)',
        color: '#e7e0d5',
        fontSize: '13px',
        lineHeight: '1.4',
        textDecoration: 'none',
        fontFamily: 'DM Sans, sans-serif',
    },
    notificationTime: {
        color: '#b3aea5',
        fontSize: '11px',
    },
    writeBtn: {
        fontSize: '13px',
        fontWeight: '500',
        color: 'rgba(255,255,255,0.65)',
        display: 'inline-flex',
        alignItems: 'center',
        minHeight: 42,
        padding: '0 0',
        textDecoration: 'none',
        fontFamily: 'DM Sans, sans-serif',
    },
    ghostBtn: {
        fontSize: '13px',
        fontWeight: '500',
        color: '#e7e0d5',
        display: 'inline-flex',
        alignItems: 'center',
        minHeight: 42,
        padding: '0 14px',
        border: '1px solid #645f56',
        borderRadius: 3,
        textDecoration: 'none',
        fontFamily: 'DM Sans, sans-serif',
    },
    solidBtn: {
        fontSize: '13px',
        fontWeight: '500',
        color: '#1a1816',
        backgroundColor: '#f0e9df',
        display: 'inline-flex',
        alignItems: 'center',
        minHeight: 42,
        padding: '0 16px',
        borderRadius: 3,
        textDecoration: 'none',
        fontFamily: 'DM Sans, sans-serif',
    },
    logoutBtn: {
        fontSize: '13px',
        color: '#c4bfb6',
        background: 'none',
        border: 'none',
        cursor: 'pointer',
        minHeight: 42,
        padding: '0',
        fontFamily: 'DM Sans, sans-serif',
    },
    overlay: {
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(0,0,0,0.6)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 1000,
    },
    modal: {
        backgroundColor: '#1a1a1a',
        border: '1px solid rgba(255,255,255,0.1)',
        padding: '32px',
        width: '100%',
        maxWidth: '360px',
    },
    modalTitle: {
        fontFamily: 'Lora, serif',
        fontSize: '20px',
        fontWeight: '600',
        color: 'rgba(255,255,255,0.88)',
        marginBottom: '8px',
    },
    modalText: {
        fontSize: '14px',
        color: '#c4bfb6',
        marginBottom: '24px',
        lineHeight: '1.6',
        fontFamily: 'DM Sans, sans-serif',
    },
    modalActions: {
        display: 'flex',
        gap: '12px',
        justifyContent: 'flex-end',
    },
    cancelBtn: {
        padding: '8px 20px',
        backgroundColor: 'transparent',
        color: 'rgba(255,255,255,0.5)',
        border: '1px solid rgba(255,255,255,0.15)',
        cursor: 'pointer',
        fontSize: '13px',
        fontFamily: 'monospace',
        letterSpacing: '0.1em',
    },
    confirmBtn: {
        padding: '8px 20px',
        backgroundColor: 'rgba(255,255,255,0.9)',
        color: '#111',
        border: 'none',
        cursor: 'pointer',
        fontSize: '13px',
        fontFamily: 'monospace',
        letterSpacing: '0.1em',
    },
}

export default Navbar