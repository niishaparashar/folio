import { useState, useEffect } from 'react'
import { useParams, useNavigate, Link } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'

import { useAuth } from '../context/AuthContext'
import BackButton from '../components/BackButton'
import { postAPI, commentAPI, aiAPI, errorMessage } from '../api/axios'

function PostDetail() {
    const { id } = useParams()
    const { sessionId } = useAuth()
    return <PostDetailContent key={JSON.stringify([id, sessionId])} id={id} />
}

function PostDetailContent({ id }) {
    const navigate = useNavigate()
    const { user } = useAuth()
    const [analysis, setAnalysis] = useState(null)
    const [analyzing, setAnalyzing] = useState(false)
    const [analysisError, setAnalysisError] = useState('')
    const [post, setPost] = useState(null)
    const [comments, setComments] = useState([])
    const [newComment, setNewComment] = useState('')
    const [loading, setLoading] = useState(true)
    const [commentsLoading, setCommentsLoading] = useState(true)
    const [commentLoading, setCommentLoading] = useState(false)
    const [commentError, setCommentError] = useState('')
    const [commentsError, setCommentsError] = useState('')
    const [error, setError] = useState('')
    const [actionError, setActionError] = useState('')
    const [likeBusy, setLikeBusy] = useState(false)
    const [deleting, setDeleting] = useState(false)
    const [deleteConfirm, setDeleteConfirm] = useState(false)

    useEffect(() => {
        const controller = new AbortController()
        postAPI.getPost(id, controller.signal)
            .then(({ data }) => { if (!controller.signal.aborted) setPost(data) })
            .catch(err => { if (!controller.signal.aborted) setError(errorMessage(err, 'Could not load this post.')) })
            .finally(() => { if (!controller.signal.aborted) setLoading(false) })
        commentAPI.getComments(id, controller.signal)
            .then(({ data }) => { if (!controller.signal.aborted) setComments(data) })
            .catch(err => { if (!controller.signal.aborted) setCommentsError(errorMessage(err, 'Could not load responses.')) })
            .finally(() => { if (!controller.signal.aborted) setCommentsLoading(false) })
        return () => controller.abort()
    }, [id])

    const handleAddComment = async e => {
        e.preventDefault()
        if (!newComment.trim() || commentLoading) return
        setCommentLoading(true)
        setCommentError('')
        try {
            const { data } = await commentAPI.addComment({ post_id: Number(id), content: newComment.trim() })
            setComments(prev => [data, ...prev])
            setNewComment('')
        } catch (err) {
            setCommentError(errorMessage(err, 'Failed to add response.'))
        } finally { setCommentLoading(false) }
    }

    const handleAnalyze = async () => {
        setAnalyzing(true)
        setAnalysisError('')
        try {
            const { data } = await aiAPI.analyzeWriting(post.content)
            setAnalysis(data)
        } catch (err) {
            setAnalysisError(errorMessage(err, 'Writing analysis failed.'))
        } finally { setAnalyzing(false) }
    }

    const handleLike = async () => {
        if (!user) { navigate('/login'); return }
        setLikeBusy(true)
        setActionError('')
        try {
            const { data } = await postAPI.toggleLike(id, !post.is_liked)
            setPost(prev => ({ ...prev, likes_count: data.likes_count, is_liked: data.liked }))
        } catch (err) { setActionError(errorMessage(err, 'Failed to update like.')) }
        finally { setLikeBusy(false) }
    }

    const confirmDelete = async () => {
        setDeleting(true)
        setActionError('')
        try {
            await postAPI.deletePost(id)
            navigate('/posts')
        } catch (err) { setActionError(errorMessage(err, 'Failed to delete post.')) }
        finally { setDeleteConfirm(false); setDeleting(false) }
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
    if (!post) return null

    return (
        <div style={styles.page}>
            {/* Film grain */}
            <div aria-hidden style={styles.grain} />

            <div style={styles.container}>
                <BackButton />

                {/* Post */}
                <div style={styles.post}>
                    <div style={styles.postHeader}>
                        <h1 style={styles.title}>{post.title}</h1>
                        <div style={styles.meta}>
                            <Link to={`/profile/${post.author_username}`} style={styles.metaAuthor}>
                                @{post.author_username}
                            </Link>
                            <span style={styles.metaDot}>·</span>
                            <span style={styles.metaDate}>
                                {new Date(post.created_at).toLocaleDateString('en-US', {
                                    month: 'long', day: 'numeric', year: 'numeric'
                                })}
                            </span>
                            <button className="folio-link-button" onClick={handleLike} disabled={likeBusy} aria-pressed={post.is_liked}>
                                {post.is_liked ? '♥' : '♡'} {post.likes_count || 0}
                            </button>
                            {user && user.id === post.author_id && <>
                                <Link className="folio-link-button" to={`/posts/${post.id}/edit`}>Edit</Link>
                                <button onClick={() => setDeleteConfirm(true)} style={styles.deleteButton}>Delete</button>
                            </>}
                        </div>
                    </div>
                    {!!post.tags?.length && <div className="folio-tags">{post.tags.map(tag => <span key={tag}>{tag}</span>)}</div>}
                    {actionError && <p className="folio-status-error" role="alert">{actionError}</p>}
                    <div style={styles.content} className="folio-markdown">
                        <ReactMarkdown skipHtml>{post.content}</ReactMarkdown>
                    </div>
                </div>
                {/* Writing style metrics — descriptive, never an authorship score. */}
                <div style={analysisStyles.section}>
                    {analysisError && <p className="folio-status-error" role="alert">{analysisError}</p>}
                    {!analysis ? <button onClick={handleAnalyze} disabled={analyzing} style={analysisStyles.analyzeBtn}>
                        {analyzing ? 'Analyzing…' : 'Analyze writing style'}
                    </button> : <div style={analysisStyles.panel}>
                        <div style={analysisStyles.panelHeader}>
                            <h4 style={analysisStyles.panelTitle}>Writing style analysis</h4>
                            <button onClick={() => setAnalysis(null)} style={analysisStyles.closeBtn} aria-label="Close analysis">✕</button>
                        </div>
                        <div style={analysisStyles.stats}>
                            <span style={analysisStyles.stat}>{analysis.word_count} words</span>
                            <span style={analysisStyles.stat}>{analysis.sentence_count} sentences</span>
                        </div>
                        <div style={analysisStyles.metrics}>
                            {Object.values(analysis.metrics || {}).map(metric => <div key={metric.label} style={analysisStyles.metric}>
                                <div style={analysisStyles.metricHeader}>
                                    <span style={analysisStyles.metricLabel}>{metric.label}</span>
                                    <span style={analysisStyles.metricScore}>{metric.value == null ? 'Insufficient sample' : [metric.value, metric.unit].filter(Boolean).join(' ')}</span>
                                </div>
                                <span style={analysisStyles.metricDesc}>{metric.description}</span>
                            </div>)}
                        </div>
                        {!!analysis.suggestions?.length && <ul>{analysis.suggestions.map(suggestion => <li key={suggestion}>{suggestion}</li>)}</ul>}
                        <p style={analysisStyles.disclaimer}>{analysis.disclaimer}</p>
                    </div>}
                </div>

                {/* Comments */}
                <div style={styles.commentsSection}>
                    <p style={styles.commentsKicker}>RESPONSES{!commentsLoading && !commentsError ? ` · ${comments.length}` : ''}</p>
                    {commentError && <p className="folio-status-error" role="alert">{commentError}</p>}

                    {user ? (
                        <form onSubmit={handleAddComment} style={styles.commentForm}>
                            <textarea
                                value={newComment}
                                onChange={(e) => setNewComment(e.target.value)}
                                placeholder="Write a response..."
                                style={styles.textarea}
                                rows={3}
                            />
                            <button
                                type="submit"
                                style={commentLoading ? styles.buttonDisabled : styles.button}
                                disabled={commentLoading}
                            >
                                {commentLoading ? 'POSTING...' : 'POST →'}
                            </button>
                        </form>
                    ) : (
                        <p style={styles.loginPrompt}>
                            <Link to="/login" style={styles.loginLink}>Sign in</Link>
                            {' '}to leave a response
                        </p>
                    )}

                    <div style={styles.commentsList}>
                        {commentsLoading ? <p>Loading responses…</p> : commentsError ? <p className="folio-status-error" role="alert">{commentsError}</p> : comments.length === 0 ? (
                            <p style={styles.noComments}>No responses yet. Be the first.</p>
                        ) : (
                            comments.map(comment => (
                                <div key={comment.id} style={styles.comment}>
                                    <div style={styles.commentHeader}>
                                        <span style={styles.commentAuthor}>@{comment.author_username}</span>
                                        <span style={styles.commentDate}>
                                            {new Date(comment.created_at).toLocaleDateString('en-US', {
                                                month: 'short', day: 'numeric'
                                            })}
                                        </span>
                                    </div>
                                    <p style={styles.commentContent}>{comment.content}</p>
                                </div>
                            ))
                        )}
                    </div>
                </div>
            </div>

            {deleteConfirm && (
                <div style={styles.overlay}>
                    <div style={styles.modal}>
                        <h3 style={styles.modalTitle}>Delete post?</h3>
                        <p style={styles.modalText}>This action cannot be undone.</p>
                        <div style={styles.modalActions}>
                            <button onClick={() => setDeleteConfirm(false)} style={styles.cancelBtn}>Cancel</button>
                            <button onClick={confirmDelete} disabled={deleting} style={styles.confirmBtn}>Delete</button>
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
    container: {
        maxWidth: '780px',
        margin: '0 auto',
        padding: '40px 24px',
        position: 'relative',
        zIndex: 1,
    },
    center: {
        minHeight: '100vh',
        backgroundColor: '#111111',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
    },
    loadingText: {
        color: 'rgba(255,255,255,0.3)',
        fontFamily: 'monospace',
        fontSize: 11,
        letterSpacing: '0.2em',
    },
    post: {
        marginBottom: 48,
        paddingBottom: 48,
        borderBottom: '1px solid rgba(255,255,255,0.08)',
    },
    postHeader: {
        marginBottom: 32,
        paddingBottom: 20,
        borderBottom: '1px solid rgba(255,255,255,0.06)',
    },
    title: {
        fontFamily: 'Lora, serif',
        fontSize: 32,
        fontWeight: 600,
        color: 'rgba(255,255,255,0.92)',
        marginBottom: 16,
        lineHeight: '1.3',
        letterSpacing: '-0.3px',
    },
    meta: {
        display: 'flex',
        gap: 10,
        alignItems: 'center',
    },
    metaAuthor: {
        fontSize: 13,
        color: 'rgba(255,255,255,0.45)',
        textDecoration: 'none',
        fontWeight: 500,
    },
    metaDot: {
        color: 'rgba(255,255,255,0.2)',
        fontSize: 13,
    },
    metaDate: {
        fontSize: 13,
        color: 'rgba(255,255,255,0.3)',
    },
    deleteButton: {
        marginLeft: 'auto',
        background: 'none',
        border: '1px solid rgba(200,60,60,0.3)',
        color: 'rgba(200,80,80,0.7)',
        padding: '4px 10px',
        cursor: 'pointer',
        fontSize: 11,
        fontFamily: 'monospace',
        letterSpacing: '0.1em',
    },
    content: {
        color: 'rgba(255,255,255,0.72)',
        lineHeight: '1.9',
        fontSize: 16,
        fontFamily: 'DM Sans, sans-serif',
    },
    commentsSection: {
        display: 'flex',
        flexDirection: 'column',
        gap: 20,
    },
    commentsKicker: {
        fontSize: 9,
        letterSpacing: '0.3em',
        color: 'rgba(255,255,255,0.3)',
        fontFamily: 'monospace',
        marginBottom: 4,
    },
    commentForm: {
        display: 'flex',
        flexDirection: 'column',
        gap: 10,
    },
    textarea: {
        padding: '12px 14px',
        border: '1px solid rgba(255,255,255,0.1)',
        backgroundColor: 'rgba(255,255,255,0.04)',
        color: 'rgba(255,255,255,0.8)',
        fontSize: 14,
        resize: 'vertical',
        outline: 'none',
        fontFamily: 'DM Sans, sans-serif',
        lineHeight: '1.6',
        borderRadius: 0,
    },
    button: {
        alignSelf: 'flex-end',
        padding: '8px 20px',
        backgroundColor: 'rgba(255,255,255,0.9)',
        color: '#111',
        border: 'none',
        cursor: 'pointer',
        fontSize: 9,
        fontFamily: 'monospace',
        letterSpacing: '0.2em',
        fontWeight: 700,
    },
    buttonDisabled: {
        alignSelf: 'flex-end',
        padding: '8px 20px',
        backgroundColor: 'rgba(255,255,255,0.15)',
        color: 'rgba(255,255,255,0.3)',
        border: 'none',
        cursor: 'not-allowed',
        fontSize: 9,
        fontFamily: 'monospace',
        letterSpacing: '0.2em',
    },
    loginPrompt: {
        color: 'rgba(255,255,255,0.3)',
        fontSize: 13,
        fontFamily: 'DM Sans, sans-serif',
    },
    loginLink: {
        color: 'rgba(255,255,255,0.6)',
        textDecoration: 'underline',
        textUnderlineOffset: 3,
    },
    commentsList: {
        display: 'flex',
        flexDirection: 'column',
        gap: 0,
    },
    noComments: {
        color: 'rgba(255,255,255,0.2)',
        fontSize: 13,
        fontFamily: 'DM Sans, sans-serif',
        padding: '24px 0',
    },
    comment: {
        padding: '20px 0',
        borderBottom: '1px solid rgba(255,255,255,0.06)',
    },
    commentHeader: {
        display: 'flex',
        gap: 10,
        marginBottom: 8,
        alignItems: 'center',
    },
    commentAuthor: {
        fontWeight: 500,
        fontSize: 13,
        color: 'rgba(255,255,255,0.5)',
    },
    commentDate: {
        color: 'rgba(255,255,255,0.2)',
        fontSize: 12,
    },
    commentContent: {
        color: 'rgba(255,255,255,0.6)',
        fontSize: 14,
        lineHeight: '1.7',
        margin: 0,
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
        fontSize: 20,
        fontWeight: 600,
        color: 'rgba(255,255,255,0.88)',
        marginBottom: 8,
    },
    modalText: {
        fontSize: 13,
        color: 'rgba(255,255,255,0.4)',
        marginBottom: 24,
        fontFamily: 'DM Sans, sans-serif',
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
const analysisStyles = {
    section: {
        marginTop: '24px',
        paddingTop: '24px',
        borderTop: '1px solid rgba(255,255,255,0.08)',
    },
    analyzeBtn: {
        background: 'none',
        border: '1px solid rgba(255,255,255,0.12)',
        borderRadius: '4px',
        padding: '8px 16px',
        fontSize: '12px',
        color: 'rgba(255,255,255,0.4)',
        cursor: 'pointer',
        fontFamily: 'monospace',
        letterSpacing: '0.1em',
    },
    panel: {
        backgroundColor: 'rgba(255,255,255,0.03)',
        border: '1px solid rgba(255,255,255,0.08)',
        borderRadius: '4px',
        padding: '20px',
    },
    panelHeader: {
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        marginBottom: '16px',
    },
    panelTitle: {
        fontSize: '12px',
        fontWeight: '600',
        color: 'rgba(255,255,255,0.5)',
        margin: 0,
        fontFamily: 'monospace',
        letterSpacing: '0.1em',
        textTransform: 'uppercase',
    },
    closeBtn: {
        background: 'none',
        border: 'none',
        cursor: 'pointer',
        color: 'rgba(255,255,255,0.2)',
        fontSize: '14px',
        padding: '0',
    },
    scoreRow: {
        display: 'flex',
        alignItems: 'center',
        gap: '20px',
        marginBottom: '16px',
        flexWrap: 'wrap',
    },
    scoreBlock: {
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        gap: '2px',
    },
    scoreNum: {
        fontSize: '28px',
        fontWeight: '700',
        color: 'rgba(255,255,255,0.88)',
        fontFamily: 'Lora, serif',
    },
    scoreLabel: {
        fontSize: '10px',
        color: 'rgba(255,255,255,0.25)',
        textTransform: 'uppercase',
        letterSpacing: '0.1em',
    },
    scoreDivider: {
        width: '1px',
        height: '40px',
        backgroundColor: 'rgba(255,255,255,0.08)',
    },
    verdict: {
        marginLeft: 'auto',
    },
    verdictBadge: {
        fontSize: '11px',
        fontWeight: '600',
        padding: '4px 12px',
        borderRadius: '20px',
        fontFamily: 'monospace',
        letterSpacing: '0.05em',
    },
    barTrack: {
        height: '3px',
        backgroundColor: 'rgba(255,255,255,0.06)',
        borderRadius: '2px',
        marginBottom: '20px',
        overflow: 'hidden',
    },
    barFill: {
        height: '100%',
        backgroundColor: '#4ade80',
        borderRadius: '2px',
        transition: 'width 0.8s ease',
    },
    metrics: {
        display: 'flex',
        flexDirection: 'column',
        gap: '12px',
        marginBottom: '16px',
    },
    metric: {
        display: 'flex',
        flexDirection: 'column',
        gap: '4px',
    },
    metricHeader: {
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
    },
    metricLabel: {
        fontSize: '12px',
        fontWeight: '500',
        color: 'rgba(255,255,255,0.45)',
    },
    metricScore: {
        fontSize: '12px',
        color: 'rgba(255,255,255,0.25)',
    },
    metricTrack: {
        height: '3px',
        backgroundColor: 'rgba(255,255,255,0.06)',
        borderRadius: '2px',
        overflow: 'hidden',
    },
    metricFill: {
        height: '100%',
        borderRadius: '2px',
        transition: 'width 0.6s ease',
    },
    metricDesc: {
        fontSize: '11px',
        color: 'rgba(255,255,255,0.2)',
    },
    stats: {
        display: 'flex',
        gap: '16px',
        paddingTop: '12px',
        borderTop: '1px solid rgba(255,255,255,0.06)',
        marginBottom: '8px',
    },
    stat: {
        fontSize: '11px',
        color: 'rgba(255,255,255,0.25)',
        fontFamily: 'monospace',
    },
    disclaimer: {
        fontSize: '11px',
        color: 'rgba(255,255,255,0.15)',
        margin: 0,
        fontStyle: 'italic',
    },
}

export default PostDetail