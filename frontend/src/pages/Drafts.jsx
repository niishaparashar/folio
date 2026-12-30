import { useState, useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { postAPI, errorMessage } from '../api/axios'
import { useAuth } from '../context/AuthContext'
import { draftKey, readDraftBackup, clearDraftCopies } from '../api/draftStorage'
import './EditorialWorkspace.css'

export default function Drafts() {
    const { user, sessionId } = useAuth()
    return <DraftsList key={sessionId} userId={user.id} />
}

function DraftsList({ userId }) {
    const [drafts, setDrafts] = useState(null)
    const [error, setError] = useState('')
    const [actionError, setActionError] = useState('')
    const [busy, setBusy] = useState(false)
    const [revision, setRevision] = useState(0)
    const navigate = useNavigate()
    const local = readDraftBackup(draftKey(userId, 'new'))

    useEffect(() => {
        const controller = new AbortController()
        postAPI.getDrafts(controller.signal)
            .then(({ data }) => { if (!controller.signal.aborted) setDrafts(data) })
            .catch(err => { if (!controller.signal.aborted) setError(errorMessage(err, 'Unable to load drafts.')) })
        return () => controller.abort()
    }, [revision])

    async function newDraft() {
        setBusy(true)
        setActionError('')
        try {
            const { data } = await postAPI.createDraft({ title: '', content: '', tags: [] })
            navigate('/posts/drafts/' + data.id)
        } catch (err) { setActionError(errorMessage(err, 'Could not create a draft. You can use the local editor instead.')) }
        finally { setBusy(false) }
    }

    async function discard(id) {
        if (!window.confirm('Permanently delete this draft?')) return
        setBusy(true)
        setActionError('')
        try {
            await postAPI.deleteDraft(id)
            clearDraftCopies(userId, id)
            setDrafts(prev => prev.filter(draft => draft.id !== id))
        } catch (err) { setActionError(errorMessage(err, 'Could not delete this draft.')) }
        finally { setBusy(false) }
    }

    return <main className="folio-draft-list folio-drafts-page">
        <div className="folio-drafts-shell">
            <Link to="/posts" className="folio-link-button folio-workspace-action">← The Observer</Link>
            <header className="folio-drafts-heading">
                <h1>Your drafts</h1>
                <p>Private dispatches, visible only to your account.</p>
                <div className="folio-actions folio-drafts-primary-actions">
                    <button className="folio-workspace-action folio-workspace-action-primary" disabled={busy} onClick={newDraft}>New dispatch</button>
                    <Link className="folio-link-button folio-workspace-action" to="/posts/create">{local ? 'Resume local editor' : 'Open local editor'}</Link>
                </div>
            </header>
            <section className="folio-drafts-content">
                {local?.pending && <p role="status">A local recovery copy has unsynced changes. Open the local editor to resume.</p>}
                {actionError && <p className="folio-status-error" role="alert">{actionError}</p>}
                {error ? <div role="alert"><p className="folio-status-error">{error}</p><button className="folio-workspace-action" onClick={() => { setError(''); setDrafts(null); setRevision(prev => prev + 1) }}>Retry</button></div>
                    : drafts === null ? <p>Loading drafts…</p>
                    : drafts.length === 0 ? <p>No server drafts yet.</p>
                    : drafts.map(draft => <article key={draft.id} className="folio-draft-card">
                        <h2>{draft.title || 'Untitled dispatch'}</h2>
                        <p>{draft.excerpt || (draft.content ? 'Media or formatted draft' : 'Empty draft')}</p>
                        <small>Updated {new Date(draft.updated_at).toLocaleString()}</small>
                        <div className="folio-actions">
                            <Link className="folio-workspace-action folio-workspace-action-primary" to={'/posts/drafts/' + draft.id}>Continue writing →</Link>
                            <button className="folio-workspace-action folio-draft-delete" disabled={busy} onClick={() => discard(draft.id)}>Delete draft</button>
                        </div>
                    </article>)}
            </section>
        </div>
    </main>
}
