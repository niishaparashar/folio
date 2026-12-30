import { Routes, Route, Navigate, useLocation, useParams } from 'react-router-dom'
import { lazy, Suspense } from 'react'
import { useAuth } from './context/AuthContext'
import Navbar from './components/Navbar'
const OAuthComplete = lazy(() => import('./components/OAuthOptions').then(module => ({ default: module.OAuthComplete })))
const Login = lazy(() => import('./pages/Login'))
const Register = lazy(() => import('./pages/Register'))
const Posts = lazy(() => import('./pages/Posts'))
const PostDetail = lazy(() => import('./pages/PostDetail'))
const CreatePost = lazy(() => import('./pages/CreatePost'))
const Drafts = lazy(() => import('./pages/Drafts'))
const Profile = lazy(() => import('./pages/Profile'))
const LandingPage = lazy(() => import('./pages/LandingPage'))

const ProtectedRoute = ({ children }) => {
    const { token, user } = useAuth()
    return token && user ? children : <Navigate replace to="/login" />
}

function PublishedPostRedirect() {
    const { id } = useParams()
    return <Navigate replace to={`/posts/${id}`} />
}

function App() {
    const location = useLocation()

    return (
        <>
            {!["/", "/login", "/register", "/oauth/complete", "/posts/create"].includes(location.pathname) && <Navbar />}
            <Suspense fallback={<main role="status" style={{ padding: 32, color: "#ddd" }}>Loading Folio…</main>}>
            <Routes>
                <Route path="/" element={<LandingPage />} />
                <Route path="/login" element={<Login />} />
                <Route path="/oauth/complete" element={<OAuthComplete />} />
                <Route path="/register" element={<Register />} />
                <Route path="/posts" element={<Posts />} />
                <Route path="/posts/:id" element={<PostDetail />} />
                <Route path="/profile/:username" element={<Profile />} />
                <Route path="/posts/drafts" element={<ProtectedRoute><Drafts /></ProtectedRoute>} />
                <Route path="/posts/drafts/:draftId" element={<ProtectedRoute><CreatePost /></ProtectedRoute>} />
                <Route path="/posts/:id/edit" element={<PublishedPostRedirect />} />
                <Route
                    path="/posts/create"
                    element={
                        <ProtectedRoute>
                            <CreatePost />
                        </ProtectedRoute>
                    }
                />
                <Route path="*" element={<Navigate replace to="/posts" />} />
            </Routes>
            </Suspense>
        </>
    )
}

export default App