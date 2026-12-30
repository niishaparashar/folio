import axios from 'axios'
import { getSession, setSession, reconcileSession } from './session'

function base(value) {
    return (value || '').trim().replace(/\/$/, '').replace(/\/api$/, '')
}

const AUTH_URL = base(import.meta.env.VITE_AUTH_URL)
const POST_URL = base(import.meta.env.VITE_POST_URL)
const COMMENT_URL = base(import.meta.env.VITE_COMMENT_URL)
const AI_URL = base(import.meta.env.VITE_AI_URL)

const api = axios.create({ timeout: 20000 })
const publicApi = axios.create({ timeout: 20000 })
let refreshFlight = null

export function errorMessage(error, fallback) {
    const data = error.response?.data
    if (typeof data === 'string' && data.length < 300) return data
    if (typeof data?.detail === 'string') return data.detail
    if (typeof data?.error === 'string') return data.error
    if (data && typeof data === 'object') {
        const details = Object.values(data).flat().filter(value => typeof value === 'string')
        if (details.length) return details.join(' ')
    }
    return error.response?.status === 429 ? 'Too many requests. Please try again later.' : fallback
}

api.interceptors.request.use(config => {
    const session = getSession()
    if (session?.access) {
        config.headers.Authorization = 'Bearer ' + session.access
        config._sessionId = session.id
        config._access = session.access
    }
    return config
}, undefined, { synchronous: true })

async function refreshSession(session) {
    // Web Locks coordinates refresh rotation across tabs where supported.
    const run = async () => {
        const latest = reconcileSession()
        if (!latest || latest.id !== session.id) throw new Error('Session ended')
        if (latest.refresh !== session.refresh) return latest.access
        try {
            const response = await publicApi.post(AUTH_URL + '/api/auth/token/refresh/', { refresh: latest.refresh })
            const { access, refresh } = response.data
            if (!access || !refresh) throw new Error('Incomplete refresh response')
            const active = reconcileSession()
            if (!active || active.id !== session.id) {
                // A logout/new login occurred while the rotation was in progress.
                await publicApi.post(AUTH_URL + '/api/auth/logout/', { refresh }).catch(() => {})
                throw new Error('Session ended')
            }
            setSession({ ...active, access, refresh })
            return access
        } catch (error) {
            const active = reconcileSession()
            if (active?.id === session.id && active.refresh !== session.refresh) return active.access
            if (active?.id === session.id && (error.response?.status === 401 || error.response?.status === 400 || error.response?.status === 403)) setSession(null)
            throw error
        }
    }
    return globalThis.navigator?.locks ? globalThis.navigator.locks.request('folio-refresh-' + session.id, run) : run()
}

api.interceptors.response.use(response => response, async error => {
    const original = error.config
    const session = getSession()
    if (error.response?.status !== 401 || !original || original._retry || !original._sessionId || !session || original._sessionId !== session.id) throw error
    original._retry = true
    // Late 401s can reuse the token already obtained by a concurrent request.
    if (original._access === session.access) {
        if (!refreshFlight || refreshFlight.id !== session.id) {
            const flight = { id: session.id, promise: refreshSession(session) }
            refreshFlight = flight
            flight.promise.finally(() => { if (refreshFlight === flight) refreshFlight = null }).catch(() => {})
        }
        await refreshFlight.promise
    }
    if (getSession()?.id !== session.id) throw error
    return api(original)
})

export async function endSession() {
    const session = getSession()
    setSession(null)
    if (session?.refresh) {
        // Clear local state immediately. A late rotation revokes its own new token.
        await publicApi.post(AUTH_URL + '/api/auth/logout/', { refresh: session.refresh })
    }
}

const userPath = username => encodeURIComponent(username)
const imageForm = file => {
    const data = new FormData()
    data.append('image', file)
    return data
}
export const authAPI = {
    oauthConfig: () => api.get(AUTH_URL + '/api/auth/oauth/config/'),
    oauthStart: (provider, data) => api.post(AUTH_URL + '/api/auth/oauth/' + provider + '/start/', data),
    oauthExchange: data => api.post(AUTH_URL + '/api/auth/oauth/exchange/', data),
    register: data => publicApi.post(AUTH_URL + '/api/auth/register/', data),
    emailOtpConfig: signal => publicApi.get(AUTH_URL + '/api/auth/email-otp/config/', { signal }),
    requestSignupOtp: data => publicApi.post(AUTH_URL + '/api/auth/email-otp/signup/request/', data),
    requestResetOtp: data => publicApi.post(AUTH_URL + '/api/auth/email-otp/reset/request/', data),
    completePasswordReset: data => publicApi.post(AUTH_URL + '/api/auth/email-otp/reset/complete/', data),
    login: data => publicApi.post(AUTH_URL + '/api/auth/login/', data),
    profile: () => api.get(AUTH_URL + '/api/auth/profile/'),
    updateProfile: data => api.put(AUTH_URL + '/api/auth/profile/', data),
    uploadAvatar: file => api.post(AUTH_URL + '/api/auth/profile/avatar/', imageForm(file), { timeout: 30000 }),
    removeAvatar: () => api.delete(AUTH_URL + '/api/auth/profile/avatar/'),
    publicProfile: username => api.get(AUTH_URL + '/api/auth/users/' + userPath(username) + '/'),
    followStatus: username => api.get(AUTH_URL + '/api/auth/users/' + userPath(username) + '/follow-status/'),
    toggleFollow: username => api.post(AUTH_URL + '/api/auth/users/' + userPath(username) + '/follow/', {}),
}

const posts = POST_URL + '/api/posts/'
const drafts = posts + 'drafts/'
export const postAPI = {
    getPosts: (params = {}, signal) => api.get(posts, { params, signal }),
    getPostsByAuthor: (username, params = {}, signal) => api.get(posts, { params: { ...params, author: username }, signal }),
    getPost: (id, signal) => api.get(posts + id + '/', { signal }),
    createPost: data => api.post(posts + 'create/', data),
    deletePost: id => api.delete(posts + id + '/'),
    toggleLike: (id, liked) => api.post(posts + id + '/like/', { liked }),
    getDrafts: signal => api.get(drafts, { signal }),
    createDraft: data => api.post(drafts, data),
    getDraft: (id, signal) => api.get(drafts + id + '/', { signal }),
    updateDraft: (id, data) => api.patch(drafts + id + '/', data),
    deleteDraft: id => api.delete(drafts + id + '/'),
    publishDraft: (id, data) => api.post(drafts + id + '/publish/', data),
    uploadImage: file => api.post(posts + 'images/', imageForm(file), { timeout: 30000 }),
    getImage: (id, signal) => api.get(posts + 'images/' + encodeURIComponent(id) + '/', { responseType: 'blob', signal }),
}

export const commentAPI = {
    getComments: (postId, signal) => api.get(COMMENT_URL + '/api/comments/' + postId + '/', { signal }),
    addComment: data => api.post(COMMENT_URL + '/api/comments/', data),
}

export const aiAPI = {
    generateBlog: topic => api.post(AI_URL + '/api/ai/generate-blog/', { topic }, { timeout: 45000 }),
    researchSources: topic => api.post(AI_URL + '/api/ai/research-sources/', { topic }, { timeout: 30000 }),
    analyzeWriting: content => api.post(AI_URL + '/api/ai/analyze-writing/', { content }),
}

export const notificationAPI = {
    getAll: async () => {
        const [authNotifications, postNotifications] = await Promise.all([
            api.get(AUTH_URL + '/api/auth/notifications/'),
            api.get(POST_URL + '/api/posts/notifications/'),
        ])
        return {
            notifications: [...authNotifications.data.notifications, ...postNotifications.data.notifications]
                .sort((a, b) => new Date(b.created_at) - new Date(a.created_at)),
            unread_count: authNotifications.data.unread_count + postNotifications.data.unread_count,
        }
    },
    markRead: () => Promise.all([
        api.post(AUTH_URL + '/api/auth/notifications/read/', {}),
        api.post(POST_URL + '/api/posts/notifications/read/', {}),
    ]),
}
