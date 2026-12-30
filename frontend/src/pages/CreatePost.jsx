import { useState, useRef, useEffect, useCallback } from 'react'
import { useNavigate, useParams, Link } from 'react-router-dom'
import { postAPI, aiAPI, errorMessage } from '../api/axios'
import { useAuth } from '../context/AuthContext'
import { getSession } from '../api/session'
import { draftKey, readDraftBackup, writeEditorBackup, stampDraft, removeDraftBackup, clearDraftCopies } from '../api/draftStorage'
import ResearchBrief from '../components/folio/ResearchBrief'
import DraftImagePreview from '../components/folio/DraftImagePreview'
import './EditorialWorkspace.css'

function CreatePost() {
    const { id, draftId } = useParams()
    const { user, sessionId } = useAuth()
    return <Editor key={JSON.stringify([id, draftId, sessionId])} userId={user.id} sessionId={sessionId} postId={id} routeDraftId={draftId} />
}

const payload = data => ({
    title: data.title.trim(), content: data.content,
    tags: [...new Set(data.tags.split(',').map(tag => tag.trim()).filter(Boolean))],
})
const trustedSourceUrl = value => {
    try {
        const url = new URL(value)
        return url.protocol === 'https:' && !url.username && !url.password ? url.href : null
    } catch { return null }
}
const fromRemote = data => ({ title: data.title || '', content: data.content || '', tags: (data.tags || []).join(', ') })
const imagePathPattern = /^\/api\/posts\/images\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/$/i
const imageMarkdownPattern = /!\[[^\]\r\n]*\]\(\/api\/posts\/images\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\/\)/gi
const imageIds = value => [...new Set([...value.matchAll(imageMarkdownPattern)].map(match => match[1].toLowerCase()))]

function Editor({ userId, sessionId, postId, routeDraftId }) {
    const editing = Boolean(postId)
    const backupKey = draftKey(userId, editing ? 'post:' + postId : routeDraftId ? 'draft:' + routeDraftId : 'new')
    const [initialBackup] = useState(() => readDraftBackup(backupKey))
    const [document, setDocument] = useState(() => initialBackup || { title: '', content: '', tags: '' })
    const { title, content, tags } = document
    const latest = useRef(document)
    const draftId = useRef(routeDraftId || initialBackup?.draftId || null)
    const queue = useRef(Promise.resolve())
    const dirty = useRef(Boolean(initialBackup?.pending))
    const publishing = useRef(false)
    const mounted = useRef(true)
    const [ready, setReady] = useState(!postId && !routeDraftId && !initialBackup?.draftId)
    const [loadError, setLoadError] = useState('')
    const [saveStatus, setSaveStatus] = useState(initialBackup?.pending ? 'Recovered local copy' : '')
    const [topic, setTopic] = useState('')
    const [aiResult, setAiResult] = useState(null)
    const [aiTitle, setAiTitle] = useState('')
    const [aiDisclaimer, setAiDisclaimer] = useState('')
    const [activePanel, setActivePanel] = useState(null)
    const [sources, setSources] = useState(null)
    const [sourcesLoading, setSourcesLoading] = useState(false)
    const [sourcesError, setSourcesError] = useState('')
    const [loading, setLoading] = useState(false)
    const [aiLoading, setAiLoading] = useState(false)
    const [researchError, setResearchError] = useState('')
    const [error, setError] = useState('')
    const textareaRef = useRef(null)
    const imageInputRef = useRef(null)
    const imageUploading = useRef(false)
    const [imageLoading, setImageLoading] = useState(false)
    const [imageError, setImageError] = useState('')
    const [imageStatus, setImageStatus] = useState('')
    const attachedImages = imageIds(content)
    const navigate = useNavigate()

    useEffect(() => {
        mounted.current = true
        return () => { mounted.current = false }
    }, [])

    useEffect(() => {
        if (!postId && !draftId.current) return
        const controller = new AbortController()
        const request = postId ? postAPI.getPost(postId, controller.signal) : postAPI.getDraft(draftId.current, controller.signal)
        request.then(({ data }) => {
            if (controller.signal.aborted) return
            if (postId && data.author_id !== userId) {
                setLoadError('You can only edit your own post.')
                return
            }
            const initial = initialBackup?.pending ? initialBackup : fromRemote(data)
            latest.current = initial
            setDocument(initial)
            setReady(true)
        }).catch(err => {
            if (!controller.signal.aborted) {
                setLoadError(errorMessage(err, 'Unable to load this dispatch. Your local recovery copy has not been deleted.'))
            }
        })
        return () => controller.abort()
    }, [postId, userId, initialBackup])

    function change(field, value) {
        const next = stampDraft({ ...latest.current, [field]: value })
        latest.current = next
        dirty.current = true
        setDocument(next)
        const stored = writeEditorBackup(userId, backupKey, { ...next, draftId: draftId.current, pending: true })
        setSaveStatus(stored ? 'Local copy saved' : 'Local storage unavailable — keep this editor open')
    }
    const setContent = value => change('content', value)

    const saveDraft = useCallback(() => {
        const task = queue.current.catch(() => {}).then(async () => {
            if (publishing.current || !dirty.current || getSession()?.id !== sessionId) return
            const snapshot = latest.current
            if (!draftId.current && !snapshot.title.trim() && !snapshot.content.trim() && !snapshot.tags.trim()) return
            if (mounted.current) setSaveStatus('Saving draft…')
            try {
                const { data } = draftId.current
                    ? await postAPI.updateDraft(draftId.current, payload(snapshot))
                    : await postAPI.createDraft(payload(snapshot))
                draftId.current = data.id
                const stillDirty = latest.current !== snapshot
                dirty.current = stillDirty
                const newest = { ...latest.current, draftId: data.id, pending: stillDirty }
                // Don't overwrite a different draft opened in another tab.
                const stored = readDraftBackup(backupKey)
                if (getSession()?.id === sessionId && (!stored || !stored.draftId || String(stored.draftId) === String(data.id))) writeEditorBackup(userId, backupKey, newest)
                if (mounted.current) setSaveStatus(stillDirty ? 'New changes pending…' : 'Draft saved to Folio')
            } catch (err) {
                if (mounted.current) setSaveStatus(errorMessage(err, 'Draft not synced. Local copy retained; retry.'))
                throw err
            }
        })
        queue.current = task
        return task
    }, [backupKey, userId, sessionId])

    useEffect(() => {
        if (!ready || editing || !dirty.current) return
        const timer = setTimeout(() => saveDraft().catch(() => {}), 700)
        return () => clearTimeout(timer)
    }, [document, ready, editing, saveDraft])

    const insertFormat = (before, after = '') => {
        const textarea = textareaRef.current
        const start = textarea.selectionStart
        const end = textarea.selectionEnd
        const selected = content.substring(start, end)
        const newContent =
            content.substring(0, start) +
            before + selected + after +
            content.substring(end)
        setContent(newContent)
        setTimeout(() => {
            textarea.focus()
            textarea.selectionStart = start + before.length
            textarea.selectionEnd = end + before.length
        }, 0)
    }

    const uploadImage = async file => {
        if (!file || imageUploading.current || publishing.current) return
        setImageError('')
        setImageStatus('')
        if (file.size > 5 * 1024 * 1024) {
            setImageError('Choose a JPEG, PNG or WebP image up to 5 MB.')
            return
        }
        const current = latest.current.content
        const position = textareaRef.current?.selectionEnd ?? current.length
        const referenceLength = '\n\n![Image](/api/posts/images/00000000-0000-0000-0000-000000000000/)\n\n'.length
        if (current.length + referenceLength > 100000) {
            setImageError('Make a little room in the article before inserting an image.')
            return
        }
        imageUploading.current = true
        setImageLoading(true)
        try {
            const { data } = await postAPI.uploadImage(file)
            if (!mounted.current || getSession()?.id !== sessionId) return
            if (typeof data.url !== 'string' || !imagePathPattern.test(data.url)) throw new Error('Invalid image URL')
            const reference = `\n\n![Image](${data.url})\n\n`
            const latestContent = latest.current.content
            const at = latestContent === current ? position : latestContent.length
            if (latestContent.length + reference.length > 100000) {
                setImageError('The article is at its character limit; remove some text before adding the image.')
                return
            }
            setContent(latestContent.slice(0, at) + reference + latestContent.slice(at))
            setImageStatus('Image added. Edit its alt text in the Markdown if you like.')
            setTimeout(() => {
                if (mounted.current && textareaRef.current) {
                    textareaRef.current.focus()
                    textareaRef.current.setSelectionRange(at + reference.length, at + reference.length)
                }
            }, 0)
        } catch (err) {
            if (mounted.current) setImageError(errorMessage(err, 'Could not upload the image.'))
        } finally {
            imageUploading.current = false
            if (mounted.current) setImageLoading(false)
        }
    }

    const removeImage = id => {
        const next = latest.current.content.replace(imageMarkdownPattern, (reference, matchedId) =>
            matchedId.toLowerCase() === id ? '' : reference)
        setContent(next)
        setImageStatus('Image removed from this article.')
    }

    const toolbarButtons = [
        { label: 'B', title: 'Bold', before: '**', after: '**', style: { fontWeight: 'bold' } },
        { label: 'I', title: 'Italic', before: '*', after: '*', style: { fontStyle: 'italic' } },
        { label: 'H1', title: 'Heading 1', before: '# ', style: {} },
        { label: 'H2', title: 'Heading 2', before: '## ', style: {} },
        { label: '• List', title: 'Bullet List', before: '- ', style: {} },
        { label: '1. List', title: 'Numbered List', before: '1. ', style: {} },
        { label: '— Line', title: 'Divider', before: '\n---\n', style: {} },
        { label: '`Code`', title: 'Inline Code', before: '`', after: '`', style: { fontFamily: 'monospace' } },
    ]

    const handleGenerate = async () => {
        const trimmed = topic.trim()
        setActivePanel('research')
        if (aiLoading) return
        if (!trimmed) { setResearchError('Enter a topic to research'); return }
        // Reopen an existing brief without spending another AI request.
        if (activePanel !== 'research' && aiResult && aiTitle === trimmed) {
            setResearchError('')
            return
        }
        setAiLoading(true)
        setResearchError('')
        try {
            const response = await aiAPI.generateBlog(trimmed)
            if (response.data.content) {
                setAiResult(response.data)
                setAiTitle(trimmed)
                setAiDisclaimer(response.data.disclaimer || 'Check the original sources before citing.')
            } else {
                setResearchError('AI returned no content. Try a different topic.')
            }
        } catch (err) {
            setResearchError(errorMessage(err, 'AI research is unavailable. Try again.'))
        } finally {
            setAiLoading(false)
        }
    }

    const findSources = async () => {
        const trimmed = topic.trim()
        setActivePanel('sources')
        if (sourcesLoading) return
        if (!trimmed) { setSourcesError('Enter a topic to find sources.'); return }
        if (activePanel !== 'sources' && sources?.topic === trimmed) {
            setSourcesError('')
            return
        }
        setSourcesLoading(true)
        setSourcesError('')
        setSources(null)
        try {
            const { data } = await aiAPI.researchSources(trimmed)
            setSources(data)
        } catch (err) {
            setSourcesError(errorMessage(err, 'Source search failed. Try again or search independently.'))
        } finally { setSourcesLoading(false) }
    }

    const handleSubmit = async e => {
        e.preventDefault()
        if (publishing.current || imageUploading.current) return
        const data = payload(latest.current)
        if (!data.title || !data.content.trim()) { setError('Title and content are required'); return }
        publishing.current = true
        setLoading(true)
        setError('')
        try {
            // Serialize publishing behind any in-flight autosave so an old write cannot
            // recreate or overwrite a draft after publication.
            await queue.current.catch(() => {})
            if (getSession()?.id !== sessionId) throw new Error('Session ended. Your draft was retained.')
            const response = editing ? await postAPI.updatePost(postId, data)
                : draftId.current ? await postAPI.publishDraft(draftId.current, data) : await postAPI.createPost(data)
            dirty.current = false
            removeDraftBackup(backupKey)
            if (draftId.current) clearDraftCopies(userId, draftId.current)
            navigate(`/posts/${response.data.id}`)
        } catch (err) {
            setError(errorMessage(err, editing ? 'Failed to update this post.' : 'Failed to publish. Your draft has been retained.'))
        } finally {
            publishing.current = false
            setLoading(false)
        }
    }

    if (!ready) return <div className="folio-editor-page" style={styles.page}>
        <div style={styles.loadState}>
            <Link className="folio-link-button folio-workspace-action" to="/posts/drafts">← Back to drafts</Link>
            <p className={loadError ? 'folio-status-error' : ''} style={styles.saveStatus} role={loadError ? 'alert' : 'status'}>{loadError || 'Loading dispatch…'}</p>
        </div>
    </div>

    return (
        <div className="folio-editor-page" style={styles.page}>
            <div aria-hidden style={styles.grain} />

            <div className="folio-editor-top" style={styles.topBar}>
                <div style={styles.masthead}>
                    <span style={styles.mastheadTitle}>Folio</span>
                    <span style={styles.mastheadSub}> · {editing ? "edit dispatch" : "draft dispatch"}</span>
                </div>
                <div className="folio-editor-top-actions" style={styles.topBarRight}>
                    {!editing && <button type="button" onClick={() => saveDraft().catch(() => {})} disabled={loading} style={styles.cancelButton}>SAVE DRAFT</button>}
                    <button type="button" disabled={loading || imageLoading} onClick={() => navigate(editing ? `/posts/${postId}` : '/posts/drafts')} style={styles.cancelButton}>
                        CLOSE
                    </button>
                    <button onClick={handleSubmit} style={loading || imageLoading ? styles.buttonDisabled : styles.button} disabled={loading || imageLoading}>
                        {loading ? 'SAVING...' : editing ? 'SAVE CHANGES →' : 'PUBLISH →'}
                    </button>
                </div>
            </div>

            <div style={styles.divider} />

            {error && <div style={styles.error} role="alert">{error}</div>}
            <p style={styles.saveStatus} role="status">{saveStatus}</p>

            <div className="folio-editor-workspace" style={styles.workspace}>
                {/* Left — writing panel */}
                <div className="folio-editor-panel" style={styles.writePanel}>
                    <p style={styles.panelLabel}>YOUR DISPATCH</p>

                    <input
                        type="text"
                        value={title}
                        onChange={e => change("title", e.target.value)} maxLength={255} disabled={loading} aria-label="Headline"
                        placeholder="Headline"
                        style={styles.titleInput}
                    />

                    <label className="folio-field">Tags (comma separated)<input value={tags} onChange={e => change('tags', e.target.value)} disabled={loading} placeholder="python, essays" /></label>
                    <div className="folio-editor-toolbar" style={styles.toolbar}>
                        {toolbarButtons.map((btn) => (
                            <button
                                key={btn.label}
                                type="button"
                                title={btn.title}
                                onClick={() => insertFormat(btn.before, btn.after)}
                                disabled={loading || imageLoading}
                                style={{ ...styles.toolbarBtn, ...btn.style }}
                            >
                                {btn.label}
                            </button>
                        ))}
                        <input ref={imageInputRef} type="file" accept="image/jpeg,image/png,image/webp"
                            aria-label="Upload article image" hidden
                            onChange={event => {
                                const file = event.target.files?.[0]
                                event.target.value = ''
                                if (file) uploadImage(file)
                            }} />
                        <button type="button" style={styles.toolbarBtn} disabled={loading || imageLoading}
                            onClick={() => imageInputRef.current?.click()}>
                            {imageLoading ? 'Uploading…' : '+ Image'}
                        </button>
                    </div>

                    <textarea
                        ref={textareaRef}
                        value={content}
                        onChange={(e) => setContent(e.target.value)}
                        disabled={loading || imageLoading}
                        aria-label="Article content" maxLength={100000}
                        placeholder="Write your dispatch here. Use the research brief as a starting point, verify its sources and write in your own words…"
                        style={styles.textarea}
                        required
                    />
                    <p style={styles.hint}>
                        MARKDOWN SUPPORTED · **bold** · *italic* · # Heading · - list · Images up to 5 MB
                    </p>
                    {imageError && <p className="folio-status-error" role="alert">{imageError}</p>}
                    {imageStatus && <p className="folio-editor-image-status" role="status">{imageStatus}</p>}
                    {attachedImages.length > 0 && <section className="folio-editor-images" aria-label="Article images">
                        <p style={styles.panelLabel}>ARTICLE IMAGES</p>
                        <div className="folio-editor-image-grid">
                            {attachedImages.map(id => <DraftImagePreview key={id} id={id}
                                disabled={loading || imageLoading} onRemove={() => removeImage(id)} />)}
                        </div>
                    </section>}
                </div>

                {/* Right — AI research panel */}
                <div className="folio-editor-panel folio-editor-research" style={styles.aiPanel}>
                    <p style={styles.panelLabel}>AI RESEARCH DESK</p>
                    <p style={styles.aiDesc}>
                        Ask a question or enter a topic. AI Research answers directly with relevant clickable citations when available and labels unsourced model knowledge. Find Sources returns links alone. When Groq is configured, it turns your question into focused search terms for Wikipedia and Crossref. Your article is not sent.
                    </p>

                    <div style={styles.aiControls}>
                        <input
                            type="text"
                            value={topic}
                            onChange={(e) => setTopic(e.target.value)}
                            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); handleGenerate() } }}
                            maxLength={200}
                            aria-label="Research topic"
                            placeholder="e.g. How did the printing press change Europe?"
                            style={styles.aiInput}
                        />
                        <div style={styles.aiActions} data-testid="research-actions">
                            <button type="button" onClick={handleGenerate}
                                style={aiLoading && activePanel === 'research' ? styles.aiButtonDisabled : activePanel === 'sources' ? { ...styles.aiButton, ...styles.aiButtonSecondary } : styles.aiButton}
                                disabled={aiLoading && activePanel === 'research'}
                                aria-pressed={activePanel === 'research'}>
                                {aiLoading ? 'Researching…' : 'AI Research'}
                            </button>
                            <button type="button" onClick={findSources} disabled={sourcesLoading && activePanel === 'sources'}
                                aria-pressed={activePanel === 'sources'}
                                style={sourcesLoading && activePanel === 'sources' ? styles.aiButtonDisabled : activePanel === 'sources' ? styles.aiButton : { ...styles.aiButton, ...styles.aiButtonSecondary }}>
                                {sourcesLoading ? 'Finding sources…' : 'Find Sources'}
                            </button>
                        </div>
                    </div>
                    {activePanel === 'research' && researchError && <p className="folio-status-error" role="alert">{researchError}</p>}
                    {activePanel === 'sources' && sourcesError && <p className="folio-status-error" role="alert">{sourcesError}</p>}
                    {sources && <section className="folio-research-sources">
                        <button type="button" style={styles.resultToggle}
                            aria-expanded={activePanel === 'sources'} aria-controls="independent-source-results"
                            onClick={() => setActivePanel(current => current === 'sources' ? null : 'sources')}>
                            <span>Source results · {sources.topic}</span>
                            <span aria-hidden="true">{activePanel === 'sources' ? '−' : '+'}</span>
                        </button>
                        <div id="independent-source-results" hidden={activePanel !== 'sources'}>
                            {sources.search_query && <p><strong>Search terms:</strong> {sources.search_query}</p>}
                            <p>{sources.disclaimer}</p>
                            {sources.warnings?.map(warning => <p key={warning} role="status">{warning}</p>)}
                            {sources.sources?.length ? <ul>{sources.sources.map(source => {
                                const href = trustedSourceUrl(source.url)
                                return <li key={source.url}>
                                    {href ? <a href={href} target="_blank" rel="noopener noreferrer">{source.title}</a> : <span>{source.title}</span>}
                                    <small>{[source.provider, source.kind].filter(Boolean).join(' · ')}</small>
                                    {source.description && <p>{source.description}</p>}
                                </li>
                            })}</ul> : <p>No matching sources found. Try different search terms.</p>}
                        </div>
                    </section>}
                    {activePanel === 'sources' && sourcesLoading && (
                        <div style={styles.aiLoading} role="status">
                            <p style={styles.aiLoadingText}>Finding sources...</p>
                        </div>
                    )}
                    {activePanel === 'research' && aiLoading && (
                        <div style={styles.aiLoading} role="status">
                            <p style={styles.aiLoadingText}>Researching...</p>
                        </div>
                    )}

                    {aiResult && (
                        <div className="folio-editor-result" style={styles.aiResult}>
                            <button type="button" style={{ ...styles.aiResultHeader, ...styles.resultToggle }}
                                aria-expanded={activePanel === 'research'} aria-controls="ai-research-results"
                                onClick={() => setActivePanel(current => current === 'research' ? null : 'research')}>
                                <span style={styles.aiResultTitle}>{aiResult.generation === 'sources_only' ? 'SOURCE MATERIAL' : 'RESEARCH BRIEF'} · {aiTitle.toUpperCase()}</span>
                                <span aria-hidden="true">{activePanel === 'research' ? '−' : '+'}</span>
                            </button>
                            <div id="ai-research-results" hidden={activePanel !== 'research' || aiLoading}>
                                <div style={styles.aiResultBody}>
                                    <ResearchBrief result={aiResult} />
                                </div>
                                <div style={styles.aiResultFooter}>
                                    <p style={styles.aiWarning}>{aiDisclaimer}</p>
                                </div>
                            </div>
                        </div>
                    )}

                    {!aiResult && !sources && !aiLoading && !sourcesLoading && (
                        <div style={styles.aiEmpty}>
                            <p style={styles.aiEmptyText}>
                                Research a topic to get started.<br />A cited research brief appears here.
                            </p>
                        </div>
                    )}
                </div>
            </div>
        </div>
    )
}

const secondaryAction = {
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: 42,
    padding: '0 18px',
    border: '1px solid #6d675e',
    borderRadius: 3,
    background: 'transparent',
    color: '#e7e0d5',
    cursor: 'pointer',
    fontSize: 13,
    fontFamily: 'DM Sans, sans-serif',
    fontWeight: 600,
    lineHeight: 1.3,
    whiteSpace: 'nowrap',
}

const primaryAction = {
    ...secondaryAction,
    background: '#f0e9df',
    color: '#1a1816',
    borderColor: '#f0e9df',
}

const styles = {
    page: {
        minHeight: '100vh',
        backgroundColor: '#111111',
        color: '#c4bfb6',
        padding: '32px 24px 48px',
        boxSizing: 'border-box',
        position: 'relative',
        fontFamily: 'DM Sans, sans-serif',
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
    topBar: {
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        maxWidth: '1052px',
        margin: '0 auto 24px',
        position: 'relative',
        zIndex: 1,
        gap: 18,
    },
    masthead: { minWidth: 0, overflowWrap: 'anywhere' },
    mastheadTitle: {
        fontSize: 'clamp(26px, 3vw, 34px)',
        fontWeight: 600,
        color: '#f3eee6',
        letterSpacing: '-0.6px',
        fontFamily: 'Lora, Georgia, serif',
        lineHeight: 1.28,
    },
    mastheadSub: {
        fontSize: 16,
        color: '#c6c1b8',
        fontFamily: 'DM Sans, sans-serif',
        lineHeight: 1.6,
    },
    divider: {
        height: 1,
        background: '#343230',
        maxWidth: '1052px',
        margin: '0 auto 16px',
        position: 'relative',
        zIndex: 1,
    },
    topBarRight: {
        display: 'flex',
        gap: 10,
        alignItems: 'center',
        flexWrap: 'wrap',
    },
    cancelButton: secondaryAction,
    button: primaryAction,
    buttonDisabled: { ...primaryAction, cursor: 'not-allowed' },
    loadState: { maxWidth: '1052px', margin: '0 auto' },
    saveStatus: {
        color: '#c4bfb6',
        fontSize: 13,
        lineHeight: 1.6,
        maxWidth: '1052px',
        margin: '10px auto 18px',
        minHeight: 21,
        overflowWrap: 'anywhere',
    },
    error: {
        border: '1px solid #78484b',
        backgroundColor: '#261b1c',
        color: '#f49a9a',
        padding: '10px 14px',
        fontSize: 14,
        lineHeight: 1.6,
        fontFamily: 'DM Sans, sans-serif',
        maxWidth: '1052px',
        margin: '0 auto 16px',
        position: 'relative',
        zIndex: 1,
        overflowWrap: 'anywhere',
    },
    workspace: {
        display: 'grid',
        gridTemplateColumns: 'minmax(0, 1.15fr) minmax(0, 1fr)',
        gap: 24,
        maxWidth: '1052px',
        margin: '0 auto',
        alignItems: 'stretch',
        position: 'relative',
        zIndex: 1,
    },
    writePanel: {
        minWidth: 0,
        backgroundColor: '#191817',
        border: '1px solid #3c3935',
        padding: '22px',
        display: 'flex',
        flexDirection: 'column',
    },
    aiPanel: {
        minWidth: 0,
        backgroundColor: '#191817',
        border: '1px solid #3c3935',
        padding: '22px',
        display: 'flex',
        flexDirection: 'column',
        gap: 14,
    },
    panelLabel: {
        fontSize: 11,
        letterSpacing: '0.16em',
        fontWeight: 600,
        color: '#d3c9b8',
        fontFamily: 'JetBrains Mono, monospace',
        marginBottom: 12,
    },
    titleInput: {
        width: '100%',
        minHeight: 58,
        padding: '10px 0',
        border: 'none',
        borderBottom: '1px solid #3c3935',
        fontSize: 'clamp(26px, 3vw, 34px)',
        fontFamily: 'Lora, Georgia, serif',
        lineHeight: 1.28,
        fontWeight: 600,
        color: '#f3eee6',
        marginBottom: 20,
        backgroundColor: 'transparent',
        boxSizing: 'border-box',
        letterSpacing: '-0.6px',
    },
    toolbar: {
        display: 'flex',
        flexWrap: 'wrap',
        gap: 6,
        padding: '8px',
        backgroundColor: '#1b1918',
        border: '1px solid #59544d',
        borderBottom: 'none',
        borderRadius: '3px 3px 0 0',
    },
    toolbarBtn: {
        ...secondaryAction,
        minHeight: 36,
        padding: '0 10px',
        fontSize: 12,
        fontWeight: 500,
        borderColor: '#59544d',
    },
    textarea: {
        width: '100%',
        padding: '16px',
        border: '1px solid #59544d',
        borderTop: 'none',
        borderRadius: '0 0 3px 3px',
        fontSize: 15.5,
        resize: 'none',
        fontFamily: 'DM Sans, sans-serif',
        lineHeight: '1.72',
        color: '#e7e0d5',
        flex: 1,
        minHeight: '340px',
        boxSizing: 'border-box',
        backgroundColor: '#151413',
    },
    hint: {
        fontSize: 11,
        color: '#b3aea5',
        marginTop: 12,
        fontFamily: 'JetBrains Mono, monospace',
        lineHeight: 1.55,
        letterSpacing: '0.02em',
        overflowWrap: 'anywhere',
    },
    aiDesc: {
        fontSize: 14,
        color: '#c4bfb6',
        lineHeight: '1.65',
        marginTop: -8,
        fontFamily: 'DM Sans, sans-serif',
    },
    aiControls: { display: 'grid', gap: 10, minWidth: 0 },
    aiActions: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 132px), 1fr))', gap: 10 },
    aiInput: {
        width: '100%',
        boxSizing: 'border-box',
        minWidth: 0,
        minHeight: 42,
        padding: '0 12px',
        border: '1px solid #59544d',
        backgroundColor: '#1b1918',
        color: '#f2ece3',
        fontSize: 14,
        fontFamily: 'DM Sans, sans-serif',
        borderRadius: 3,
        lineHeight: 1.4,
    },
    aiButton: { ...primaryAction, width: '100%', padding: '9px 12px', whiteSpace: 'normal' },
    aiButtonSecondary: { background: 'transparent', color: '#e7e0d5', borderColor: '#6d675e' },
    aiButtonDisabled: { ...secondaryAction, width: '100%', padding: '9px 12px', whiteSpace: 'normal', cursor: 'not-allowed' },
    aiLoading: {
        flex: 1,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '40px 0',
    },
    aiLoadingText: {
        color: '#b3aea5',
        fontSize: 13,
        fontFamily: 'DM Sans, sans-serif',
    },
    aiEmpty: {
        flex: 1,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '40px 20px',
        textAlign: 'center',
        border: '1px dashed #59544d',
    },
    aiEmptyText: {
        color: '#b3aea5',
        fontSize: 14,
        lineHeight: '1.8',
        fontFamily: 'DM Sans, sans-serif',
    },
    aiResult: {
        flex: '0 0 auto',
        minWidth: 0,
        border: '1px solid #3c3935',
        overflow: 'hidden',
        display: 'flex',
        flexDirection: 'column',
    },
    aiResultHeader: {
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        padding: '10px 14px',
        borderBottom: '1px solid #3c3935',
        backgroundColor: '#1b1918',
    },
    aiResultTitle: {
        fontSize: 11,
        letterSpacing: '0.12em',
        color: '#d3c9b8',
        fontFamily: 'JetBrains Mono, monospace',
        overflowWrap: 'anywhere',
        minWidth: 0,
    },
    resultToggle: {
        width: '100%',
        display: 'flex',
        gap: 10,
        justifyContent: 'space-between',
        alignItems: 'center',
        textAlign: 'left',
        background: 'transparent',
        border: 0,
        color: '#e7e0d5',
        cursor: 'pointer',
        padding: '10px 14px',
        minHeight: 42,
        fontWeight: 600,
        fontSize: 13,
        overflowWrap: 'anywhere',
    },
    aiResultBody: {
        padding: '16px',
        overflowY: 'auto',
        maxHeight: '420px',
        fontSize: 14,
        lineHeight: '1.72',
        color: '#c4bfb6',
        fontFamily: 'DM Sans, sans-serif',
        minWidth: 0,
    },
    aiResultFooter: {
        padding: '10px 14px',
        borderTop: '1px solid #3c3935',
        backgroundColor: '#24201a',
    },
    aiWarning: {
        fontSize: 12,
        lineHeight: 1.6,
        color: '#d8c59a',
        margin: 0,
        fontFamily: 'DM Sans, sans-serif',
    },
}

export default CreatePost
