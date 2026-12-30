// Local recovery is scoped by account and editor route; server drafts remain authoritative
// once saved. If a request fails or a browser closes mid-debounce, the pending copy survives.
export const draftKey = (userId, editor) => 'folio-writing:' + userId + ':' + editor
export function readDraftBackup(key) {
    try {
        const value = JSON.parse(localStorage.getItem(key) || 'null')
        return value && typeof value.title === 'string' && typeof value.content === 'string' && typeof value.tags === 'string' ? value : null
    } catch { return null }
}
export function writeDraftBackup(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); return true }
    catch { return false }
}
export function removeDraftBackup(key) {
    try { localStorage.removeItem(key) } catch { /* storage blocked */ }
}
export function clearDraftCopies(userId, id) {
    removeDraftBackup(draftKey(userId, 'draft:' + id))
    const newKey = draftKey(userId, 'new')
    if (String(readDraftBackup(newKey)?.draftId) === String(id)) removeDraftBackup(newKey)
}

export function writeEditorBackup(userId, key, value) {
    const next = { ...value, savedAt: Date.now() }
    const current = readDraftBackup(key)
    // An old asynchronous autosave must not clobber a newer edit in another editor.
    if (current?.revision && value.revision && current.revision !== value.revision && current.savedAt > (value.savedAt || 0)) return false
    if (!writeDraftBackup(key, next)) return false
    if (value.draftId != null) {
        const canonical = draftKey(userId, 'draft:' + value.draftId)
        if (canonical !== key) writeDraftBackup(canonical, next)
        const alias = draftKey(userId, 'new')
        if (alias !== key && String(readDraftBackup(alias)?.draftId) === String(value.draftId)) writeDraftBackup(alias, next)
    }
    return true
}

export function stampDraft(value) {
    return { ...value, revision: globalThis.crypto?.randomUUID?.() || String(Date.now()), savedAt: Date.now() }
}
