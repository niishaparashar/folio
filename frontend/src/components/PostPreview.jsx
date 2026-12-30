import { useState } from 'react'
import { Link } from 'react-router-dom'

function Thumbnail({ url, postId, title }) {
    const [failed, setFailed] = useState(false)
    if (failed) return null
    return <Link to={`/posts/${postId}`} aria-label={`Open ${title}`} className="folio-preview-thumbnail">
        <img src={url} alt="" loading="lazy" decoding="async" onError={() => setFailed(true)} />
    </Link>
}

export default function PostPreview({ post, children }) {
    return <div className="folio-preview-row">
        <div className="folio-preview-text">{children}</div>
        {post.thumbnail_url && <Thumbnail key={post.thumbnail_url} url={post.thumbnail_url} postId={post.id} title={post.title} />}
    </div>
}
