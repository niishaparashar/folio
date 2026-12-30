import { useEffect, useState } from 'react'
import { postAPI } from '../../api/axios'

// Draft images are fetched with the owner's bearer token. A blob URL gives the
// browser a local preview without making the private image endpoint public.
export default function DraftImagePreview({ id, onRemove, disabled }) {
    const [src, setSrc] = useState('')
    const [failed, setFailed] = useState(false)

    useEffect(() => {
        const controller = new AbortController()
        let objectUrl = ''
        postAPI.getImage(id, controller.signal).then(({ data }) => {
            if (controller.signal.aborted) return
            objectUrl = URL.createObjectURL(data)
            setSrc(objectUrl)
        }).catch(() => {
            if (!controller.signal.aborted) setFailed(true)
        })
        return () => {
            controller.abort()
            if (objectUrl) URL.revokeObjectURL(objectUrl)
        }
    }, [id])

    return <div className="folio-editor-image-preview">
        {src ? <img src={src} alt="Uploaded article image preview" loading="lazy" />
            : <div className="folio-editor-image-placeholder">{failed ? 'Image unavailable' : 'Loading image…'}</div>}
        <button type="button" onClick={onRemove} disabled={disabled} className="folio-editor-image-remove">Remove from article</button>
    </div>
}
