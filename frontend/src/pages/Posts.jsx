import { useState, useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { postAPI, errorMessage } from '../api/axios'
import { useAuth } from '../context/AuthContext'
import PostPreview from '../components/PostPreview'
import './Posts.css'

function Posts() {
    const [feed, setFeed] = useState(null)
    const [searchInput, setSearchInput] = useState('')
    const [tagInput, setTagInput] = useState('')
    const [query, setQuery] = useState({ search: '', tag: '', page: 1 })
    const [revision, setRevision] = useState(0)
    const [actionError, setActionError] = useState('')
    const [busy, setBusy] = useState(null)
    const { user, sessionId } = useAuth()
    const navigate = useNavigate()
    const [deleteConfirm, setDeleteConfirm] = useState(null)
    const key = JSON.stringify([query, revision, sessionId])
    const loading = feed?.key !== key
    const error = loading ? '' : feed.error
    const posts = loading ? [] : feed.data?.results || []
    const count = loading ? null : feed.data?.count

    useEffect(() => {
        const controller = new AbortController()
        postAPI.getPosts({ ...query, page_size: 20 }, controller.signal)
            .then(({ data }) => { if (!controller.signal.aborted) setFeed({ key, data }) })
            .catch(err => {
                if (!controller.signal.aborted) setFeed({ key, error: errorMessage(err, 'Could not load the feed.') })
            })
        return () => controller.abort()
    }, [key, query])

    const handleDelete = (e, postId) => {
        e.preventDefault()
        e.stopPropagation()
        setDeleteConfirm(postId)
    }

    const confirmDelete = async () => {
        setBusy(deleteConfirm)
        setActionError('')
        try {
            await postAPI.deletePost(deleteConfirm)
            if (posts.length === 1 && query.page > 1) setQuery(prev => ({ ...prev, page: prev.page - 1 }))
            else setRevision(prev => prev + 1)
        } catch (err) {
            setActionError(errorMessage(err, 'Failed to delete post.'))
        } finally {
            setBusy(null)
            setDeleteConfirm(null)
        }
    }

    const handleLike = async (e, post) => {
        e.preventDefault()
        e.stopPropagation()
        if (!user) { navigate('/login'); return }
        if (busy !== null) return
        setBusy(post.id)
        setActionError('')
        try {
            const { data } = await postAPI.toggleLike(post.id, !post.is_liked)
            setFeed(prev => prev?.key === key ? {
                ...prev, data: { ...prev.data, results: prev.data.results.map(p =>
                    p.id === post.id ? { ...p, likes_count: data.likes_count, is_liked: data.liked } : p
                ) }
            } : prev)
        } catch (err) {
            setActionError(errorMessage(err, 'Failed to update like.'))
        } finally { setBusy(null) }
    }

    const applyFilters = e => {
        e.preventDefault()
        setQuery({ search: searchInput.trim(), tag: tagInput.trim(), page: 1 })
        setActionError('')
    }

    return (
        <div className="folio-posts-page" style={styles.page}>
            {/* Film grain */}
            <div aria-hidden style={styles.grain} />

            {/* Hero */}
            <section className="folio-posts-hero" style={styles.hero}>
                <p style={styles.heroKicker}>THE FOLIO OBSERVER</p>
                <h1 style={styles.heroTitle}>Ideas worth reading</h1>
                <p style={styles.heroSub}>Thoughtful writing from the Folio community</p>
                {user && (
                    <div className="folio-actions folio-posts-hero-actions">
                        <Link to="/posts/create" className="folio-feed-action folio-feed-action-primary">Start writing →</Link>
                        <Link to="/posts/drafts" className="folio-feed-action folio-feed-action-secondary">My drafts</Link>
                    </div>
                )}
            </section>

            {/* Feed */}
            <div className="folio-feed-layout folio-posts-layout" style={styles.layout}>
                <main style={styles.feed}>
                    <form onSubmit={applyFilters} className="folio-filters folio-posts-filters">
                        <label>Search posts<input value={searchInput} onChange={e => setSearchInput(e.target.value)} placeholder="Title or article text" /></label>
                        <label>Tag<input value={tagInput} onChange={e => setTagInput(e.target.value)} placeholder="e.g. python" /></label>
                        <button type="submit" className="folio-feed-action folio-feed-action-primary">Search</button>
                        <button type="button" className="folio-feed-action folio-feed-action-secondary" onClick={() => {
                            setSearchInput(''); setTagInput(''); setQuery({ search: '', tag: '', page: 1 })
                        }}>Clear</button>
                    </form>
                    {actionError && <p className="folio-status-error" role="alert">{actionError}</p>}
                    {loading ? <p style={styles.loadingText}>Loading posts…</p> : error ? (
                        <div role="alert" style={styles.empty}><p>{error}</p><button style={styles.heroBtn} onClick={() => setRevision(prev => prev + 1)}>Retry</button></div>
                    ) : posts.length === 0 ? (
                        <div style={styles.empty}>
                            <p style={styles.emptyTitle}>Nothing here yet</p>
                            <p style={styles.emptySub}>{query.search || query.tag ? "Try a different search or tag." : "Be the first to publish on Folio"}</p>
                            {user && !query.search && !query.tag && (
                                <Link to="/posts/create" style={styles.heroBtn}>
                                    Write the first post
                                </Link>
                            )}
                        </div>
                    ) : (
                        posts.map((post, index) => (
                            <article
                                className="folio-post-preview"
                                key={post.id}
                                style={{ ...styles.card, ...(index === 0 && query.page === 1 ? styles.cardFirst : {}) }}
                            >
                                {index === 0 && query.page === 1 && (
                                    <span style={styles.featuredBadge}>✦ FEATURED</span>
                                )}
                                <div style={styles.cardMeta}>
                                    <Link
                                        to={`/profile/${post.author_username}`}
                                        style={styles.author}
                                        onClick={e => e.stopPropagation()}
                                    >
                                        @{post.author_username}
                                    </Link>
                                    <span style={styles.dot}>·</span>
                                    <span style={styles.date}>
                                        {new Date(post.created_at).toLocaleDateString('en-US', {
                                            month: 'short', day: 'numeric', year: 'numeric'
                                        })}
                                    </span>
                                </div>
                                <PostPreview post={post}>
                                    <h2 style={index === 0 && query.page === 1 ? styles.cardTitleLarge : styles.cardTitle}>
                                        {post.title}
                                    </h2>
                                    {post.excerpt && <p style={styles.excerpt}>{post.excerpt}</p>}
                                </PostPreview>
                                {!!post.tags?.length && <div className="folio-tags">{post.tags.map(tag => (
                                    <button key={tag} type="button" onClick={() => { setTagInput(tag); setQuery(prev => ({ ...prev, tag, page: 1 })) }}>{tag}</button>
                                ))}</div>}
                                <div style={styles.cardFooter}>
                                    <Link
                                        to={`/posts/${post.id}`}
                                        style={styles.readMore}
                                        onClick={e => e.stopPropagation()}
                                    >
                                        Read more →
                                    </Link>
                                    <div style={styles.footerRight}>
                                        <button
                                            onClick={(e) => handleLike(e, post)} aria-pressed={post.is_liked} disabled={busy !== null}
                                            style={{ ...styles.likeBtn, ...(post.is_liked ? styles.likeBtnActive : {}) }}
                                        >
                                            {post.is_liked ? '♥' : '♡'} {post.likes_count || 0}
                                        </button>
                                        {user && user.id === post.author_id && (
                                            <button
                                                onClick={(e) => handleDelete(e, post.id)} disabled={busy !== null}
                                                style={styles.deleteBtn}
                                            >
                                                Delete
                                            </button>
                                        )}
                                    </div>
                                </div>
                            </article>
                        ))
                    )}
                    {!loading && !error && count > 0 && (
                        <nav aria-label="Feed pagination" className="folio-pagination">
                            <button disabled={!feed.data.previous} onClick={() => setQuery(prev => ({ ...prev, page: prev.page - 1 }))}>Previous</button>
                            <span>Page {query.page} of {Math.ceil(count / 20)} · {count} posts</span>
                            <button disabled={!feed.data.next} onClick={() => setQuery(prev => ({ ...prev, page: prev.page + 1 }))}>Next</button>
                        </nav>
                    )}
                </main>

                {/* Sidebar */}
                <aside className="folio-posts-sidebar" style={styles.sidebar}>
                    <div style={styles.sideCard}>
                        <h3 style={styles.sideTitle}>About Folio</h3>
                        <p style={styles.sideText}>
                            A platform for developers and thinkers to share ideas.
                            Built with Django microservices and React.
                        </p>
                        {user ? (
                            <Link to="/posts/create" style={styles.sideBtn}>Write a post →</Link>
                        ) : (
                            <Link to="/register" style={styles.sideBtn}>Join Folio →</Link>
                        )}
                    </div>

                    <div style={styles.sideCard}>
                        <h3 style={styles.sideTitle}>Stats</h3>
                        <div style={styles.statRow}>
                            <span style={styles.statNum}>{count ?? "—"}</span>
                            <span style={styles.statLabel}>Matching posts</span>
                        </div>
                        <div style={styles.statRow}>
                            <span style={styles.statNum}>4</span>
                            <span style={styles.statLabel}>Microservices</span>
                        </div>
                        <div style={styles.statRow}>
                            <span style={styles.statNum}>AI</span>
                            <span style={styles.statLabel}>Powered by Groq</span>
                        </div>
                    </div>
                </aside>
            </div>

            {deleteConfirm && (
                <div style={styles.overlay}>
                    <div style={styles.modal}>
                        <h3 style={styles.modalTitle}>Delete post?</h3>
                        <p style={styles.modalText}>This action cannot be undone.</p>
                        <div style={styles.modalActions}>
                            <button onClick={() => setDeleteConfirm(null)} style={styles.cancelBtn}>Cancel</button>
                            <button onClick={confirmDelete} disabled={busy !== null} style={styles.confirmBtn}>Delete</button>
                        </div>
                    </div>
                </div>
            )}
        </div>
    )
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
    loadingScreen: {
        height: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        backgroundColor: '#111111',
    },
    loadingText: {
        color: '#bdb8b0',
        fontFamily: 'monospace',
        fontSize: 12,
        letterSpacing: '0.2em',
    },
    hero: {
        textAlign: 'center',
        padding: '42px 24px 36px',
        borderBottom: '1px solid #343230',
        position: 'relative',
        zIndex: 1,
    },
    heroKicker: {
        fontSize: 11,
        letterSpacing: '0.28em',
        color: '#c3bcb2',
        fontFamily: 'JetBrains Mono, monospace',
        marginBottom: 12,
    },
    heroTitle: {
        fontFamily: 'Lora, serif',
        fontSize: 'clamp(34px, 4.3vw, 48px)',
        fontWeight: 600,
        color: '#f3eee6',
        marginBottom: 10,
        lineHeight: 1.18,
        letterSpacing: '-0.9px',
    },
    heroSub: {
        fontSize: 16,
        color: '#c6c1b8',
        lineHeight: 1.6,
        marginBottom: 22,
        fontWeight: 400,
    },
    heroBtn: {
        display: 'inline-block',
        backgroundColor: 'rgba(255,255,255,0.92)',
        color: '#111',
        padding: '10px 24px',
        fontSize: 11,
        fontWeight: 700,
        fontFamily: 'monospace',
        letterSpacing: '0.15em',
        textDecoration: 'none',
    },
    layout: {
        maxWidth: '1100px',
        margin: '0 auto',
        display: 'grid',
        alignItems: 'start',
        position: 'relative',
        zIndex: 1,
    },
    feed: {
        display: 'flex',
        flexDirection: 'column',
        minWidth: 0,
    },
    empty: { textAlign: 'center', padding: '80px 20px' },
    emptyTitle: {
        fontFamily: 'Lora, serif',
        fontSize: 24,
        color: 'rgba(255,255,255,0.7)',
        marginBottom: 8,
    },
    emptySub: {
        color: '#c1bcb3',
        fontSize: 14,
        marginBottom: 24,
    },
    card: {
        padding: '27px 0',
        borderBottom: '1px solid #343230',
        overflowWrap: 'anywhere',
    },
    cardFirst: { paddingTop: 0, paddingBottom: 32 },
    featuredBadge: {
        display: 'inline-block',
        fontSize: 11,
        fontWeight: 600,
        color: '#d3c9b8',
        letterSpacing: '0.16em',
        fontFamily: 'JetBrains Mono, monospace',
        marginBottom: 10,
    },
    cardMeta: {
        display: 'flex',
        alignItems: 'center',
        gap: 8,
        flexWrap: 'wrap',
        marginBottom: 10,
    },
    author: {
        fontSize: 13,
        fontWeight: 500,
        color: '#d6d0c6',
        textDecoration: 'none',
    },
    dot: { color: '#8f8a82', fontSize: 13 },
    date: { fontSize: 13, color: '#b3aea5' },
    cardTitle: {
        fontFamily: 'Lora, serif',
        fontSize: 'clamp(22px, 2.2vw, 25px)',
        fontWeight: 600,
        color: '#f0eae1',
        marginBottom: 9,
        lineHeight: 1.35,
        letterSpacing: '-0.2px',
    },
    cardTitleLarge: {
        fontFamily: 'Lora, serif',
        fontSize: 'clamp(26px, 3vw, 34px)',
        fontWeight: 600,
        color: '#f3eee6',
        marginBottom: 11,
        lineHeight: 1.28,
        letterSpacing: '-0.6px',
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
    },
    readMore: {
        fontSize: 13,
        color: '#e7e0d5',
        fontWeight: 600,
        textDecoration: 'none',
    },
    footerRight: {
        display: 'flex',
        alignItems: 'center',
        gap: 12,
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
    deleteBtn: {
        fontSize: 12,
        color: '#f49a9a',
        background: 'none',
        border: 'none',
        cursor: 'pointer',
        padding: 0,
        fontFamily: 'DM Sans, sans-serif',
    },
    sidebar: {
        display: 'flex',
        flexDirection: 'column',
        gap: 16,
        minWidth: 0,
    },
    sideCard: {
        border: '1px solid #3c3935',
        padding: '22px',
        backgroundColor: '#191817',
    },
    sideTitle: {
        fontFamily: 'Lora, serif',
        fontSize: 18,
        fontWeight: 600,
        color: '#eee7dc',
        marginBottom: 12,
    },
    sideText: {
        fontSize: 14,
        color: '#c4bfb6',
        lineHeight: 1.65,
        marginBottom: 16,
        fontWeight: 400,
    },
    sideBtn: {
        display: 'inline-block',
        border: '1px solid #655f55',
        color: '#e7e0d5',
        padding: '10px 14px',
        fontSize: 11,
        fontFamily: 'JetBrains Mono, monospace',
        letterSpacing: '0.1em',
        textDecoration: 'none',
    },
    statRow: {
        display: 'flex',
        alignItems: 'center',
        gap: 12,
        padding: '11px 0',
        borderBottom: '1px solid #33312e',
    },
    statNum: {
        fontSize: 21,
        fontWeight: 600,
        color: '#f0eae1',
        minWidth: 42,
        fontFamily: 'Lora, serif',
    },
    statLabel: { fontSize: 13, color: '#c4bfb6' },
    overlay: {
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(0,0,0,0.7)',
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
        fontSize: 20,
        fontWeight: 600,
        color: 'rgba(255,255,255,0.88)',
        marginBottom: 8,
    },
    modalText: {
        fontSize: 13,
        color: 'rgba(255,255,255,0.4)',
        marginBottom: 24,
    },
    modalActions: {
        display: 'flex',
        gap: 12,
        justifyContent: 'flex-end',
    },
    cancelBtn: {
        padding: '8px 20px',
        backgroundColor: 'transparent',
        color: 'rgba(255,255,255,0.5)',
        border: '1px solid rgba(255,255,255,0.15)',
        cursor: 'pointer',
        fontSize: 12,
        fontFamily: 'monospace',
        letterSpacing: '0.1em',
    },
    confirmBtn: {
        padding: '8px 20px',
        backgroundColor: 'rgba(180,30,30,0.8)',
        color: '#fff',
        border: 'none',
        cursor: 'pointer',
        fontSize: 12,
        fontFamily: 'monospace',
        letterSpacing: '0.1em',
    },
}

export default Posts