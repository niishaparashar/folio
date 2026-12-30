import { createContext, useContext, useSyncExternalStore } from 'react'
import { endSession } from '../api/axios'
import { getSession, startSession, subscribeSession, updateSessionUser } from '../api/session'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
    const session = useSyncExternalStore(subscribeSession, getSession)
    return (
        <AuthContext.Provider value={{
            user: session?.user ?? null,
            token: session?.access ?? null,
            sessionId: session?.id ?? null,
            login: startSession,
            logout: endSession,
            updateUser: updateSessionUser,
            loading: false,
        }}>
            {children}
        </AuthContext.Provider>
    )
}

// The hook intentionally resides alongside its provider.
// eslint-disable-next-line react-refresh/only-export-components
export const useAuth = () => useContext(AuthContext)
