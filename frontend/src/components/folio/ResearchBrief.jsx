// Render only text and links built from actual retrieved source records.
function trustedLink(value) {
    try {
        const url = new URL(value)
        return url.protocol === 'https:' && ['en.wikipedia.org', 'doi.org'].includes(url.hostname)
            && !url.username && !url.password ? url.href : null
    } catch { return null }
}

export default function ResearchBrief({ result }) {
    const sources = result.sources || []
    const byId = new Map(sources.map(source => [source.id, source]))
    const sections = result.sections || []
    return (
        <section data-testid="research-brief" style={{ color: '#e5e7eb', lineHeight: 1.75, fontSize: 14 }}>
            {sections.length ? sections.map((section, sectionIndex) => (
                <section key={sectionIndex} style={{ marginBottom: 20 }}>
                    {section.title && <h3 style={{ color: '#f7f5ef', fontFamily: 'Lora, serif', fontSize: 18, margin: '0 0 8px', fontWeight: 600 }}>{section.title}</h3>}
                    {section.paragraphs.map((paragraph, index) => (
                        <p key={index} style={{ margin: '0 0 12px' }}>
                            {paragraph.text}{' '}
                            {paragraph.source_ids.length === 0 && <span style={{ color: '#e9cf8c', fontSize: 12 }}> (Model knowledge; not sourced.)</span>}
                            {paragraph.source_ids.map(id => {
                                const source = byId.get(id)
                                const url = trustedLink(source?.url)
                                return url ? <a key={id} href={url} target="_blank" rel="noopener noreferrer"
                                    title={source.title} aria-label={`Source ${id}: ${source.title}`}
                                    style={{ color: '#a5d6ec', textDecoration: 'underline', marginRight: 4 }}>[{id}]</a> : null
                            })}
                        </p>
                    ))}
                </section>
            )) : <p role="status" style={{ color: '#d1d5db' }}>{result.content}</p>}
            {result.warnings?.map(warning => <p key={warning} role="status" style={{ color: '#e9cf8c', fontSize: 13, marginBottom: 8 }}>{warning}</p>)}
            {sources.length > 0 && (
                <section aria-label="Research brief sources" style={{ borderTop: '1px solid #4a4a4a', paddingTop: 14, marginTop: 20 }}>
                    <h3 style={{ color: '#f7f5ef', fontFamily: 'Lora, serif', fontSize: 18, fontWeight: 600 }}>Sources and further reading</h3>
                    <ol style={{ listStyle: 'none', padding: 0 }}>
                        {sources.map(source => {
                            const url = trustedLink(source.url)
                            return <li key={source.id} style={{ padding: '10px 0', borderBottom: '1px solid #333' }}>
                                {url ? <a href={url} target="_blank" rel="noopener noreferrer" style={{ color: '#e5e7eb', textDecoration: 'underline', fontWeight: 600 }}>
                                    [{source.id}] {source.title}
                                </a> : <span>[{source.id}] {source.title}</span>}
                                <p style={{ margin: '3px 0 0', color: '#c7c7c7', fontSize: 12 }}>
                                    {source.provider} · {source.kind} · {source.evidence_available ? 'Excerpt provided to model' : 'Reading list only'}
                                </p>
                                {source.description && <p style={{ margin: '3px 0 0', color: '#c7c7c7', fontSize: 12 }}>{source.description}</p>}
                            </li>
                        })}
                    </ol>
                </section>
            )}
        </section>
    )
}
