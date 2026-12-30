// Shared result view for the landing demo and published posts.
const COLORS = { human: '#4ade80', ai: '#fb923c' }

function formatMetric(metric) {
    if (metric.value == null) return 'More text needed'
    return metric.unit === '%' ? `${metric.value}%` : `${metric.value} ${metric.unit}`
}

export default function WritingAnalysisResults({ result }) {
    const hasScores = Number.isFinite(result.human_percent) && Number.isFinite(result.ai_percent)
    const criteria = Object.entries(result.criteria || {})
    return (
        <div style={styles.root} data-testid="writing-analysis-results">
            {hasScores && (
                <>
                    <p style={styles.kicker}>Weighted style estimate · 6 criteria</p>
                    <div style={styles.scoreRow}>
                        <div style={styles.scoreBlock}>
                            <span style={{ ...styles.score, color: COLORS.human }} data-testid="human-score">{result.human_percent}%</span>
                            <span style={styles.scoreLabel}>Human-like style</span>
                        </div>
                        <div style={styles.scoreBlock}>
                            <span style={{ ...styles.score, color: COLORS.ai }} data-testid="ai-score">{result.ai_percent}%</span>
                            <span style={styles.scoreLabel}>AI-like style</span>
                        </div>
                    </div>
                    <div role="img" aria-label={`Human-like score ${result.human_percent}%, AI-like score ${result.ai_percent}%`} style={styles.splitBar}>
                        <div style={{ background: COLORS.human, width: `${result.human_percent}%` }} />
                        <div style={{ background: COLORS.ai, width: `${result.ai_percent}%` }} />
                    </div>
                    <p style={styles.verdict}>{result.verdict}</p>
                </>
            )}
            <p style={styles.stats}>{result.word_count} words · {result.sentence_count} estimated sentences</p>
            {criteria.length > 0 && (
                <div style={styles.metrics} aria-label="Six criterion scores">
                    {criteria.map(([key, criterion]) => {
                        const percent = Math.round(criterion.score * 100)
                        return (
                            <div key={key} style={styles.metric} data-testid="analysis-criterion">
                                <div style={styles.metricHeader}>
                                    <span style={styles.metricLabel}>{criterion.label}</span>
                                    <span style={styles.detail}>Weight {criterion.weight}% · <strong style={styles.metricScore}>{percent}%</strong></span>
                                </div>
                                <div role="meter" aria-label={criterion.label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} style={styles.track}>
                                    <div style={{ ...styles.fill, width: `${percent}%` }} />
                                </div>
                                <p style={styles.metricDesc}>{criterion.description}</p>
                            </div>
                        )
                    })}
                </div>
            )}
            <p style={styles.disclaimer}>{result.disclaimer}</p>
            <details style={styles.details}>
                <summary style={styles.summary}>View descriptive metrics and revision suggestions</summary>
                <dl style={styles.metrics}>
                    {Object.entries(result.metrics || {}).map(([key, metric]) => (
                        <div key={key} style={styles.metric}>
                            <div style={styles.metricHeader}>
                                <dt style={styles.metricLabel}>{metric.label}</dt>
                                <dd style={{ ...styles.metricScore, margin: 0 }}>{formatMetric(metric)}</dd>
                            </div>
                            <dd style={styles.metricDesc}>{metric.description}</dd>
                        </div>
                    ))}
                </dl>
                {!!result.suggestions?.length && <ul style={styles.suggestions}>{result.suggestions.map(suggestion => <li key={suggestion}>{suggestion}</li>)}</ul>}
            </details>
        </div>
    )
}

const styles = {
    root: { color: '#e5e7eb', fontFamily: 'DM Sans, sans-serif', lineHeight: 1.6 },
    kicker: { color: '#d1d5db', textTransform: 'uppercase', fontFamily: 'monospace', fontSize: 11, letterSpacing: '.08em', margin: '0 0 10px' },
    scoreRow: { display: 'flex', flexWrap: 'wrap', gap: '20px 40px', alignItems: 'baseline', marginBottom: 14 },
    scoreBlock: { display: 'flex', flexDirection: 'column', gap: 3 },
    score: { fontSize: 'clamp(30px, 5vw, 48px)', lineHeight: 1.1, fontWeight: 700, fontFamily: 'Lora, serif' },
    scoreLabel: { fontSize: 13, color: '#e5e7eb', fontWeight: 600 },
    splitBar: { display: 'flex', height: 9, borderRadius: 5, overflow: 'hidden', background: '#404040' },
    verdict: { color: '#e5e7eb', fontSize: 14, fontWeight: 600, margin: '10px 0 6px' },
    stats: { color: '#c7c7c7', fontSize: 12, margin: '0 0 16px' },
    metrics: { display: 'grid', gap: 13, margin: '12px 0' },
    metric: { padding: '10px 0', borderTop: '1px solid #414141' },
    metricHeader: { display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' },
    metricLabel: { color: '#f1f1f1', fontSize: 14, fontWeight: 600 },
    detail: { color: '#c7c7c7', fontSize: 12, fontFamily: 'monospace' },
    metricScore: { color: '#f1f1f1', fontFamily: 'monospace', fontSize: 14 },
    track: { height: 6, borderRadius: 3, overflow: 'hidden', background: '#454545', margin: '7px 0 4px' },
    fill: { height: '100%', borderRadius: 3, background: '#4ade80' },
    metricDesc: { color: '#c7c7c7', fontSize: 13, margin: '3px 0 0' },
    disclaimer: { color: '#dedede', fontSize: 12, border: '1px solid #4a4a4a', background: '#202020', padding: 12, margin: '12px 0 16px', borderRadius: 4 },
    details: { color: '#d1d5db', fontSize: 13 },
    summary: { cursor: 'pointer', color: '#e5e7eb', textDecoration: 'underline' },
    suggestions: { color: '#dedede', paddingLeft: 20, marginTop: 12, lineHeight: 1.7 },
}
