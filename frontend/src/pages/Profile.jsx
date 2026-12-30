import { useState, useEffect, useRef } from 'react'
import { useParams, useNavigate, Link } from 'react-router-dom'
import { authAPI, postAPI, errorMessage } from '../api/axios'
import { useAuth } from '../context/AuthContext'
import PostPreview from '../components/PostPreview'
import { getSession } from '../api/session'
import BackButton from '../components/BackButton'
import OAuthOptions from '../components/OAuthOptions'
import './ProfileAuth.css'

function Profile() {
    const { username } = useParams()
    const { sessionId } = useAuth()
    return <ProfileContent key={JSON.stringify([username, sessionId])} username={username} />
}

function ProfileContent({ username }) {
    const { user, updateUser, sessionId } = useAuth()
    const navigate = useNavigate()
    const [profile, setProfile] = useState(null)
    const [feed, setFeed] = useState(null)
    const [query, setQuery] = useState({ page: 1, search: '', tag: '' })
    const [searchInput, setSearchInput] = useState('')
    const [tagInput, setTagInput] = useState('')
    const [revision, setRevision] = useState(0)
    const key = JSON.stringify([query, revision])
    const postsLoading = feed?.key !== key
    const posts = postsLoading ? [] : feed.data?.results || []
    const postsError = !postsLoading && feed.error
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState('')
    const [followData, setFollowData] = useState(null)
    const [followError, setFollowError] = useState('')
    const [followLoading, setFollowLoading] = useState(false)
    const [likeBusy, setLikeBusy] = useState(false)
    const [actionError, setActionError] = useState('')
    const [editing, setEditing] = useState(false)
    const [editBio, setEditBio] = useState('')
    const [editDisplayName, setEditDisplayName] = useState('')
    const [editLoading, setEditLoading] = useState(false)
    const [editError, setEditError] = useState('')
    const avatarInput = useRef(null)
    const [avatarBusy, setAvatarBusy] = useState(false)
    const [avatarError, setAvatarError] = useState('')
    const [avatarStatus, setAvatarStatus] = useState('')
    const [failedAvatar, setFailedAvatar] = useState(null)

    useEffect(() => {
        let active = true
        authAPI.publicProfile(username)
            .then(({ data }) => { if (active) setProfile(data) })
            .catch(err => { if (active) setError(errorMessage(err, 'Could not load profile.')) })
            .finally(() => { if (active) setLoading(false) })
        authAPI.followStatus(username)
            .then(({ data }) => { if (active) setFollowData(data) })
            .catch(err => { if (active) setFollowError(errorMessage(err, 'Could not load follow status.')) })
        return () => { active = false }
    }, [username])

    useEffect(() => {
        const controller = new AbortController()
        postAPI.getPostsByAuthor(username, { ...query, page_size: 20 }, controller.signal)
            .then(({ data }) => { if (!controller.signal.aborted) setFeed({ key, data }) })
            .catch(err => { if (!controller.signal.aborted) setFeed({ key, error: errorMessage(err, 'Could not load posts.') }) })
        return () => controller.abort()
    }, [username, key, query])

    const handleFollow = async () => {
        if (!user) { navigate('/login'); return }
        setFollowLoading(true)
        setFollowError('')
        try {
            const { data } = await authAPI.toggleFollow(username)
            setFollowData(prev => ({
                ...prev,
                is_following: data.following,
                followers_count: data.followers_count,
            }))
        } catch (err) { setFollowError(errorMessage(err, 'Failed to update follow status.')) }
        finally { setFollowLoading(false) }
    }

    const handleEditSave = async () => {
        setEditLoading(true)
        setEditError('')
        try {
            const { data } = await authAPI.updateProfile({ bio: editBio, display_name: editDisplayName })
            setProfile(prev => ({ ...prev, bio: data.bio, display_name: data.display_name }))
            updateUser(data)
            setEditing(false)
        } catch (err) {
            setEditError(errorMessage(err, 'Failed to update profile.'))
        } finally { setEditLoading(false) }
    }

    const changeAvatar = async (file) => {
        if (!file || avatarBusy || user?.username !== username) return
        setAvatarError('')
        setAvatarStatus('')
        if (file.size > 5 * 1024 * 1024) {
            setAvatarError('Choose a JPEG, PNG or WebP image up to 5 MB.')
            return
        }
        setAvatarBusy(true)
        try {
            const { data } = await authAPI.uploadAvatar(file)
            if (getSession()?.id !== sessionId) return
            setProfile(prev => ({ ...prev, avatar_url: data.avatar_url }))
            updateUser({ ...getSession()?.user, avatar_url: data.avatar_url })
            setFailedAvatar(null)
            setAvatarStatus('Profile photo updated.')
        } catch (err) {
            setAvatarError(errorMessage(err, 'Could not upload your profile photo.'))
        } finally { setAvatarBusy(false) }
    }

    const removeAvatar = async () => {
        if (avatarBusy || user?.username !== username) return
        setAvatarBusy(true)
        setAvatarError('')
        setAvatarStatus('')
        try {
            await authAPI.removeAvatar()
            if (getSession()?.id !== sessionId) return
            setProfile(prev => ({ ...prev, avatar_url: null }))
            updateUser({ ...getSession()?.user, avatar_url: null })
            setAvatarStatus('Profile photo removed.')
        } catch (err) {
            setAvatarError(errorMessage(err, 'Could not remove your profile photo.'))
        } finally { setAvatarBusy(false) }
    }

    const startEditing = () => {
        setEditBio(profile.bio || '')
        setEditDisplayName(profile.display_name || '')
        setEditing(true)
    }

    const handleLike = async (e, post) => {
        e.preventDefault(); e.stopPropagation()
        if (!user) { navigate('/login'); return }
        if (likeBusy) return
        setLikeBusy(true)
        setActionError('')
        try {
            const { data } = await postAPI.toggleLike(post.id, !post.is_liked)
            setFeed(prev => prev?.key === key ? { ...prev, data: { ...prev.data, results: prev.data.results.map(p => p.id === post.id
                ? { ...p, likes_count: data.likes_count, is_liked: data.liked } : p
            ) } } : prev)
        } catch (err) { setActionError(errorMessage(err, 'Failed to update like.')) }
        finally { setLikeBusy(false) }
    }

    if (loading) return (
        <div style={styles.center}>
            <p style={styles.loadingText}>Loading...</p>
        </div>
    )
    if (error) return (
        <div style={styles.center}>
            <p style={styles.loadingText}>{error}</p>
        </div>
    )
    if (!profile) return null

    const isOwnProfile = user && user.username === username
    const joinDate = new Date(profile.created_at).toLocaleDateString('en-US', { month: 'long', year: 'numeric' })

    return (
        <div className="folio-profile-page" style={styles.page}>
            <div aria-hidden style={styles.grain} />

            {/* Profile Header */}
            <div style={styles.headerWrap}>
                <div style={styles.headerInner}>
                    <div className="folio-profile-back" style={styles.backRow}><BackButton /></div>

                    {editing ? (
                        <div style={styles.editForm}>
                            {editError && <p style={styles.editError}>{editError}</p>}
                            <div style={styles.editField}>
                                <label style={styles.editLabel}>DISPLAY NAME</label>
                                <input
                                    value={editDisplayName}
                                    onChange={(e) => setEditDisplayName(e.target.value)}
                                    style={styles.editInput}
                                    placeholder="Display name"
                                />
                                <p style={styles.editHint}>Username @{profile.username} cannot be changed.</p>
                            </div>
                            <div style={styles.editField}>
                                <label style={styles.editLabel}>BIO</label>
                                <textarea
                                    value={editBio}
                                    onChange={(e) => setEditBio(e.target.value)}
                                    style={styles.editTextarea}
                                    placeholder="Tell the world about yourself..."
                                    rows={3}
                                />
                            </div>
                            <div style={styles.editActions}>
                                <button onClick={() => setEditing(false)} style={styles.editCancelBtn}>CANCEL</button>
                                <button onClick={handleEditSave} disabled={editLoading} style={styles.editSaveBtn}>
                                    {editLoading ? 'SAVING...' : 'SAVE →'}
                                </button>
                            </div>
                        </div>
                    ) : (
                        <div className="folio-profile-row" style={styles.profileRow}>
                            <div style={styles.info}>
                                <h1 style={styles.name}>{profile.display_name || profile.username}</h1>
                                <p style={styles.handle}>@{profile.username}</p>
                                <p style={styles.bio}>{profile.bio || 'No bio yet.'}</p>
                                <div style={styles.stats}>
                                    <span style={styles.stat}><strong>{postsLoading || postsError ? "—" : feed.data.count}</strong> matching posts</span>
                                    <span style={styles.statDot}>·</span>
                                    <span style={styles.stat}><strong>{followData?.followers_count ?? "—"}</strong> followers</span>
                                    <span style={styles.statDot}>·</span>
                                    <span style={styles.stat}><strong>{followData?.following_count ?? "—"}</strong> following</span>
                                </div>
                                {followError && <p className="folio-status-error" role="alert">{followError}</p>}
                                <p style={styles.joined}>Member since {joinDate}</p>
                                <div style={styles.actions}>
                                    {isOwnProfile ? (
                                        <button onClick={startEditing} style={styles.editBtn}>Edit profile</button>
                                    ) : user ? (
                                        <button
                                            onClick={handleFollow}
                                            disabled={followLoading || !followData}
                                            style={followData?.is_following ? styles.unfollowBtn : styles.followBtn}
                                        >
                                            {followLoading ? '...' : followData?.is_following ? 'Following' : 'Follow'}
                                        </button>
                                    ) : (
                                        <Link to="/login" style={styles.followBtn}>Follow</Link>
                                    )}
                                </div>
                                {isOwnProfile && <OAuthOptions linkMode />}
                            </div>

                            <div className="folio-profile-photo">
                                <div style={styles.avatar}>
                                    {profile.avatar_url && failedAvatar !== profile.avatar_url
                                        ? <img src={profile.avatar_url} alt={`Profile picture of @${username}`}
                                            onError={() => setFailedAvatar(profile.avatar_url)}
                                            style={{ width: '100%', height: '100%', borderRadius: '50%', objectFit: 'cover' }} />
                                        : username.charAt(0).toUpperCase()}
                                </div>
                                {isOwnProfile && <div className="folio-profile-photo-controls">
                                    <input ref={avatarInput} type="file" accept="image/jpeg,image/png,image/webp"
                                        aria-label="Upload profile picture" hidden
                                        onChange={event => {
                                            const file = event.target.files?.[0]
                                            event.target.value = ''
                                            if (file) changeAvatar(file)
                                        }} />
                                    <button type="button" style={styles.editBtn} disabled={avatarBusy}
                                        onClick={() => avatarInput.current?.click()}>
                                        {avatarBusy ? 'Updating…' : profile.avatar_url ? 'Change photo' : 'Upload photo'}
                                    </button>
                                    {profile.avatar_url && <button type="button" disabled={avatarBusy} className="folio-photo-remove" onClick={removeAvatar}>Remove photo</button>}
                                    <span className="folio-photo-status">JPEG, PNG or WebP · up to 5 MB</span>
                                </div>}
                                {avatarError && <p className="folio-status-error" role="alert">{avatarError}</p>}
                                {avatarStatus && <p className="folio-photo-status" role="status">{avatarStatus}</p>}
                            </div>
                        </div>
                    )}
                </div>
            </div>

            {/* Posts Feed */}
            <div style={styles.layout}>
                <main>
                    <p style={styles.feedKicker}>
                        {isOwnProfile ? 'YOUR DISPATCHES' : `DISPATCHES BY @${username.toUpperCase()}`}
                    </p>
                    <form className="folio-filters folio-profile-filters" onSubmit={e => { e.preventDefault(); setQuery({ page: 1, search: searchInput.trim(), tag: tagInput.trim() }) }}>
                        <label>Search dispatches<input value={searchInput} onChange={e => setSearchInput(e.target.value)} /></label>
                        <label>Tag<input value={tagInput} onChange={e => setTagInput(e.target.value)} /></label>
                        <button type="submit">Search</button>
                        <button type="button" onClick={() => { setSearchInput(''); setTagInput(''); setQuery({ page: 1, search: '', tag: '' }) }}>Clear</button>
                    </form>
                    {actionError && <p className="folio-status-error" role="alert">{actionError}</p>}
                    {postsLoading ? <p style={styles.loadingText}>Loading posts…</p> : postsError ? (
                        <div role="alert"><p className="folio-status-error">{postsError}</p><button onClick={() => setRevision(prev => prev + 1)}>Retry</button></div>
                    ) : posts.length === 0 ? (
                        <div style={styles.empty}>
                            <p style={styles.emptyText}>No posts yet.</p>
                            {isOwnProfile && (
                                <Link to="/posts/create" style={styles.emptyBtn}>Write your first post →</Link>
                            )}
                        </div>
                    ) : (
                        posts.map(post => (
                            <article
                                key={post.id}
                                style={styles.card}
                            >
                                <div style={styles.cardMeta}>
                                    <span style={styles.date}>
                                        {new Date(post.created_at).toLocaleDateString('en-US', {
                                            month: 'short', day: 'numeric', year: 'numeric'
                                        })}
                                    </span>
                                </div>
                                <PostPreview post={post}>
                                    <h3 style={styles.cardTitle}>{post.title}</h3>
                                    {post.excerpt && <p style={styles.excerpt}>{post.excerpt}</p>}
                                </PostPreview>
                                {!!post.tags?.length && <div className="folio-tags">{post.tags.map(tag => <button key={tag} onClick={() => { setTagInput(tag); setQuery(prev => ({ ...prev, tag, page: 1 })) }}>{tag}</button>)}</div>}
                                <div style={styles.cardFooter}>
                                    <Link
                                        to={`/posts/${post.id}`}
                                        style={styles.readMore}
                                        onClick={e => e.stopPropagation()}
                                    >
                                        Read more →
                                    </Link>
                                    <button
                                        onClick={(e) => handleLike(e, post)} disabled={likeBusy} aria-pressed={post.is_liked}
                                        style={{ ...styles.likeBtn, ...(post.is_liked ? styles.likeBtnActive : {}) }}
                                    >
                                        {post.is_liked ? '♥' : '♡'} {post.likes_count || 0}
                                    </button>
                                </div>
                            </article>
                        ))
                    )}
                    {!postsLoading && !postsError && feed.data.count > 0 && <nav className="folio-pagination" aria-label="Author post pagination">
                        <button disabled={!feed.data.previous} onClick={() => setQuery(prev => ({ ...prev, page: prev.page - 1 }))}>Previous</button>
                        <span>Page {query.page} of {Math.ceil(feed.data.count / 20)}</span>
                        <button disabled={!feed.data.next} onClick={() => setQuery(prev => ({ ...prev, page: prev.page + 1 }))}>Next</button>
                    </nav>}
                </main>
            </div>
        </div>
    )
}

const control = {
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: 42,
    padding: '0 18px',
    border: '1px solid #645f56',
    borderRadius: 3,
    fontFamily: 'DM Sans, sans-serif',
    fontSize: 13,
    fontWeight: 600,
    lineHeight: 1.3,
    textDecoration: 'none',
    whiteSpace: 'nowrap',
    cursor: 'pointer',
}
const primary = { ...control, backgroundColor: '#f0e9df', borderColor: '#f0e9df', color: '#1a1816' }
const secondary = { ...control, backgroundColor: 'transparent', color: '#e7e0d5' }
const field = {
    minWidth: 0,
    width: '100%',
    padding: '10px 12px',
    border: '1px solid #645f56',
    borderRadius: 3,
    backgroundColor: '#1b1918',
    color: '#f2ece3',
    fontSize: 15,
    lineHeight: 1.55,
    fontFamily: 'DM Sans, sans-serif',
}

const styles = {
    page: {
        minHeight: '100vh',
        backgroundColor: '#111111',
        fontFamily: 'DM Sans, sans-serif',
        position: 'relative',
    },
    grain: {
        pointerEvents: 'none',
        position: 'fixed',
        inset: 0,
        opacity: 0.04,
        mixBlendMode: 'overlay',
        zIndex: 0,
        backgroundImage: "url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='220' height='220'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0.7 0'/></filter><rect width='100%25' height='100%25' filter='url(%23n)'/></svg>\")",
    },
    center: {
        minHeight: '100vh',
        backgroundColor: '#111111',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 24,
    },
    loadingText: {
        color: '#bdb8b0',
        fontFamily: 'DM Sans, sans-serif',
        fontSize: 14,
    },
    headerWrap: {
        borderBottom: '1px solid #343230',
        padding: '24px 0 32px',
        position: 'relative',
        zIndex: 1,
    },
    headerInner: {
        maxWidth: '1100px',
        padding: '0 24px',
        margin: '0 auto',
    },
    backRow: { marginBottom: 8 },
    profileRow: {
        display: 'flex',
        alignItems: 'flex-start',
        justifyContent: 'space-between',
        gap: 24,
        maxWidth: 820,
    },
    info: { flex: 1, minWidth: 0, overflowWrap: 'anywhere' },
    avatar: {
        width: 80,
        height: 80,
        borderRadius: '50%',
        backgroundColor: '#191817',
        border: '1px solid #645f56',
        color: '#e7e0d5',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        fontSize: 28,
        fontFamily: 'Lora, serif',
        fontWeight: 600,
        flexShrink: 0,
    },
    name: {
        fontFamily: 'Lora, serif',
        fontSize: 'clamp(30px, 4vw, 42px)',
        fontWeight: 600,
        color: '#f3eee6',
        marginBottom: 8,
        lineHeight: 1.2,
        letterSpacing: '-0.6px',
    },
    handle: {
        fontSize: 14,
        color: '#b3aea5',
        marginBottom: 14,
    },
    bio: {
        fontSize: 15.5,
        color: '#c4bfb6',
        lineHeight: 1.72,
        marginBottom: 16,
        fontWeight: 400,
        maxWidth: 660,
        whiteSpace: 'pre-wrap',
    },
    stats: {
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: 8,
        marginBottom: 8,
    },
    stat: { fontSize: 13, color: '#c4bfb6' },
    statDot: { color: '#8f8a82', fontSize: 13 },
    joined: {
        fontSize: 13,
        color: '#b3aea5',
        marginBottom: 20,
        fontFamily: 'DM Sans, sans-serif',
    },
    actions: { display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' },
    followBtn: primary,
    unfollowBtn: secondary,
    editBtn: secondary,
    editForm: {
        display: 'flex',
        flexDirection: 'column',
        gap: 18,
        maxWidth: 620,
    },
    editField: { display: 'flex', flexDirection: 'column', gap: 7 },
    editLabel: {
        fontSize: 13,
        fontWeight: 500,
        color: '#d1c9be',
        fontFamily: 'DM Sans, sans-serif',
    },
    editInput: { ...field, minHeight: 42 },
    editHint: {
        fontSize: 13,
        color: '#b3aea5',
        margin: 0,
        fontFamily: 'DM Sans, sans-serif',
    },
    editTextarea: { ...field, minHeight: 100, resize: 'vertical' },
    editActions: { display: 'flex', gap: 10, flexWrap: 'wrap' },
    editCancelBtn: secondary,
    editSaveBtn: primary,
    editError: {
        fontSize: 14,
        color: '#f6a6a6',
        lineHeight: 1.5,
        overflowWrap: 'anywhere',
        fontFamily: 'DM Sans, sans-serif',
    },
    layout: {
        maxWidth: '1100px',
        margin: '0 auto',
        padding: '32px 24px 48px',
        position: 'relative',
        zIndex: 1,
    },
    feedKicker: {
        fontSize: 11,
        letterSpacing: '0.16em',
        color: '#d3c9b8',
        fontWeight: 600,
        fontFamily: 'JetBrains Mono, monospace',
        marginBottom: 18,
        paddingBottom: 14,
        borderBottom: '1px solid #343230',
        overflowWrap: 'anywhere',
    },
    empty: { textAlign: 'center', padding: '48px 0' },
    emptyText: {
        color: '#c4bfb6',
        fontSize: 15,
        marginBottom: 16,
    },
    emptyBtn: primary,
    card: {
        padding: '27px 0',
        borderBottom: '1px solid #343230',
        overflowWrap: 'anywhere',
    },
    cardMeta: { marginBottom: 10 },
    date: {
        fontSize: 13,
        color: '#b3aea5',
        fontFamily: 'DM Sans, sans-serif',
    },
    cardTitle: {
        fontFamily: 'Lora, serif',
        fontSize: 'clamp(22px, 2.2vw, 25px)',
        fontWeight: 600,
        color: '#f0eae1',
        marginBottom: 9,
        lineHeight: 1.35,
        letterSpacing: '-0.2px',
    },
    excerpt: {
        fontSize: 15.5,
        color: '#c4bfb6',
        lineHeight: 1.72,
        marginBottom: 17,
        fontWeight: 400,
    },
    cardFooter: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 12,
        flexWrap: 'wrap',
    },
    readMore: {
        fontSize: 13,
        color: '#e7e0d5',
        fontWeight: 600,
        textDecoration: 'none',
    },
    likeBtn: {
        fontSize: 14,
        color: '#bcb6ad',
        background: 'none',
        border: 'none',
        cursor: 'pointer',
        padding: 0,
        fontFamily: 'DM Sans, sans-serif',
    },
    likeBtnActive: { color: '#f36b94' },
}

export default Profile