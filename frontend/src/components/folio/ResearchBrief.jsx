import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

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
    const byUrl = new Map(sources.filter(source => trustedLink(source.url)).map(source => [trustedLink(source.url), source]))
    return (
        <section data-testid="research-brief" style={{ color: '#e5e7eb', lineHeight: 1.75, fontSize: 14, overflowWrap: 'anywhere' }}>
            <ReactMarkdown skipHtml remarkPlugins={[remarkGfm]} components={{
                a: ({ href, children }) => {
                    const url = trustedLink(href)
                    const source = byUrl.get(url)
                    // Model-created links are plain text. Only retrieved, cited links are clickable.
                    return source ? <a href={url} target="_blank" rel="noopener noreferrer" title={source.title}
                        aria-label={`Source ${source.id}: ${source.title}`}
                        style={{ color: '#a5d6ec', textDecoration: 'underline', marginRight: 4 }}>[{source.id}]</a> : <span>{children}</span>
                },
                img: ({ alt }) => <span>{alt}</span>,
                h1: ({ children }) => <h1 style={{ color: '#f7f5ef', fontFamily: 'Lora, serif', fontSize: 22, margin: '16px 0 8px' }}>{children}</h1>,
                h2: ({ children }) => <h2 style={{ color: '#f7f5ef', fontFamily: 'Lora, serif', fontSize: 19, margin: '16px 0 8px' }}>{children}</h2>,
                h3: ({ children }) => <h3 style={{ color: '#f7f5ef', fontFamily: 'Lora, serif', fontSize: 17, margin: '14px 0 8px' }}>{children}</h3>,
                p: ({ children }) => <p style={{ margin: '0 0 12px' }}>{children}</p>,
                ul: ({ children }) => <ul style={{ paddingLeft: 22, listStyle: 'disc', margin: '0 0 12px' }}>{children}</ul>,
                ol: ({ children }) => <ol style={{ paddingLeft: 22, listStyle: 'decimal', margin: '0 0 12px' }}>{children}</ol>,
                pre: ({ children }) => <pre style={{ overflowX: 'auto', padding: 10, background: '#080808' }}>{children}</pre>,
                table: ({ children }) => <div role="region" aria-label="Research answer table" tabIndex={0} style={{ maxWidth: '100%', overflowX: 'auto', margin: '12px 0 16px' }}>
                    <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, lineHeight: 1.5 }}>{children}</table>
                </div>,
                th: ({ children, align }) => <th scope="col" style={{ minWidth: 112, padding: '10px 12px', border: '1px solid #444', background: '#222', color: '#f7f5ef', textAlign: align || 'left', verticalAlign: 'top', overflowWrap: 'anywhere' }}>{children}</th>,
                td: ({ children, align }) => <td style={{ minWidth: 112, padding: '10px 12px', border: '1px solid #444', textAlign: align || 'left', verticalAlign: 'top', overflowWrap: 'anywhere' }}>{children}</td>,
            }}>{result.content || ''}</ReactMarkdown>
            {result.warnings?.map(warning => <p key={warning} role="status" style={{ color: '#e9cf8c', fontSize: 13, marginBottom: 8 }}>{warning}</p>)}
            {sources.length > 0 && (
                <section aria-label="Research brief sources" style={{ borderTop: '1px solid #4a4a4a', paddingTop: 14, marginTop: 20 }}>
                    <h3 style={{ color: '#f7f5ef', fontFamily: 'Lora, serif', fontSize: 18, fontWeight: 600 }}>Sources cited in this answer</h3>
                    <ol style={{ listStyle: 'none', padding: 0 }}>
                        {sources.map(source => {
                            const url = trustedLink(source.url)
                            return <li key={source.id} style={{ padding: '10px 0', borderBottom: '1px solid #333' }}>
                                {url ? <a href={url} target="_blank" rel="noopener noreferrer" style={{ color: '#e5e7eb', textDecoration: 'underline', fontWeight: 600 }}>
                                    [{source.id}] {source.title}
                                </a> : <span>[{source.id}] {source.title}</span>}
                                <p style={{ margin: '3px 0 0', color: '#c7c7c7', fontSize: 12 }}>
                                    {source.provider} · {source.kind}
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

