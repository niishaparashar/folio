// Persist one session record atomically so rotated access/refresh pairs cannot diverge.
const KEY = 'folio_session'
let storage = null
try { storage = typeof window === 'undefined' ? null : window.localStorage } catch { /* blocked */ }
let persisted = Boolean(storage)
const listeners = new Set()

function readSession() {
    try {
        const stored = storage?.getItem(KEY)
        const value = stored ? JSON.parse(stored) : null
        if (value?.access && value?.refresh && value?.user?.id) return value
        // Migrate older Folio sessions, including the legacy access token key.
        if (!stored) {
            const access = storage?.getItem('access_token') || storage?.getItem('token')
            const refresh = storage?.getItem('refresh_token')
            const user = JSON.parse(storage?.getItem('user') || 'null')
            if (access && refresh && user?.id) {
                const session = { access, refresh, user, id: globalThis.crypto?.randomUUID?.() || Date.now().toString() }
                storage.setItem(KEY, JSON.stringify(session))
                return session
            }
        }
    } catch {
        // A corrupted or unreadable record is equivalent to being signed out.
    }
    return null
}

let current = readSession()
export const getSession = () => current
export function reconcileSession() {
    // In another tab the storage event may be queued after a Web Lock is granted.
    // Read the persisted record once the lock is held, never a stale rotating pair.
    if (persisted) {
        const stored = readSession()
        if (stored?.id !== current?.id || stored?.refresh !== current?.refresh) {
            current = stored
            notify()
        }
    }
    return current
}
export function subscribeSession(listener) {
    listeners.add(listener)
    return () => listeners.delete(listener)
}

function notify() {
    for (const listener of listeners) listener()
}

export function setSession(value) {
    current = value
    try {
        if (value) storage?.setItem(KEY, JSON.stringify(value))
        else storage?.removeItem(KEY)
        for (const key of ['access_token', 'refresh_token', 'token', 'user']) storage?.removeItem(key)
    } catch {
        persisted = false
        // Keep the in-memory session usable if storage is unavailable.
    }
    notify()
}

export function startSession(user, access, refresh) {
    setSession({ user, access, refresh, id: globalThis.crypto?.randomUUID?.() || Date.now().toString() })
}

export function updateSessionUser(user) {
    if (current && current.user.id === user.id) setSession({ ...current, user })
}

if (typeof window !== 'undefined') {
    window.addEventListener('storage', event => {
        if (event.key === KEY || event.key === null) {
            current = readSession()
            notify()
        }
    })
}
