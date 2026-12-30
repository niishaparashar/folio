import { useState } from "react";
import { motion } from "framer-motion";
import { aiAPI } from "@/api/axios";

const MAX_LENGTH = 20000;
const SAMPLE_TEXT = "I've been thinking about this for a while, and honestly, I don't think most people realize how much the way we consume information has changed. Back in 2015, if you wanted to know something, you'd read three different articles and form your own take. Now? You prompt a machine, skim the output, and hit publish. I'm guilty of it too. The thing is — the facts might be right. But the thought never happened. And that gap between information and thought is where everything interesting used to live.";

function formatMetric(metric) {
  if (metric.value == null) return "More text needed";
  return metric.unit === "%" ? `${metric.value}%` : `${metric.value} ${metric.unit}`;
}

export default function WritingAnalyzer() {
  const [text, setText] = useState("");
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const analyze = async (content) => {
    setResult(null);
    if (content.trim().length < 50) {
      setError("Paste at least 50 characters of English prose.");
      return;
    }
    if (content.length > MAX_LENGTH) {
      setError("Use at most 20,000 characters.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const res = await aiAPI.analyzeWriting(content);
      setResult(res.data);
    } catch (e) {
      const detail = e.response?.data?.error || e.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "Analysis is temporarily unavailable. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  const useSample = () => {
    setText(SAMPLE_TEXT);
    analyze(SAMPLE_TEXT);
  };

  return (
    <section style={s.section}>
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, margin: "-10%" }}
        transition={{ duration: 0.7, ease: [0.16, 1, 0.3, 1] }}
        style={s.inner}
      >
        <div style={s.eyebrow}>— TRY IT LIVE</div>
        <h2 style={s.title}>
          Discover your writing rhythm.{" "}
          <span style={s.titleAccent}>Keep your own voice.</span>
        </h2>
        <p style={s.subtitle}>
          Explore sentence length, vocabulary diversity and personal voice in a passage of English prose.
          These descriptive metrics help you reflect on style; they do not identify whether a person or an AI wrote something.
        </p>
        <form
          style={s.inputWrap}
          onSubmit={(event) => { event.preventDefault(); analyze(text); }}
        >
          <label htmlFor="folio-writing-sample" style={s.fieldLabel}>Your writing sample</label>
          <textarea
            id="folio-writing-sample"
            value={text}
            maxLength={MAX_LENGTH}
            onChange={(event) => { setText(event.target.value); setResult(null); setError(""); }}
            placeholder="Paste a passage from an article, a blog post or your own draft…"
            style={s.textarea}
            rows={6}
            disabled={loading}
          />
          <div style={s.inputFooter}>
            <button type="button" onClick={useSample} disabled={loading} style={s.sampleBtn}>
              Use sample text →
            </button>
            <span style={s.stat}>{text.length.toLocaleString()} / 20,000</span>
            <button type="submit" disabled={loading} style={loading ? { ...s.analyzeBtn, opacity: 0.5 } : s.analyzeBtn}>
              {loading ? "Analyzing..." : "Analyze writing"}
            </button>
          </div>
        </form>
        {error && <p role="alert" style={s.error}>{error}</p>}
        <div aria-live="polite" aria-busy={loading}>
          {result && (
            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5 }}
              style={s.results}
            >
              <div style={s.stats}>
                <div style={s.scoreBlock}>
                  <span style={s.scoreNum}>{result.word_count}</span>
                  <span style={s.scoreLabel}>Words</span>
                </div>
                <div style={s.scoreBlock}>
                  <span style={s.scoreNum}>{result.sentence_count}</span>
                  <span style={s.scoreLabel}>Estimated sentences</span>
                </div>
              </div>
              <dl style={s.metrics}>
                {Object.values(result.metrics).map((metric) => (
                  <div key={metric.label} style={s.metric}>
                    <div style={s.metricHeader}>
                      <dt style={s.metricLabel}>{metric.label}</dt>
                      <dd style={s.metricValue}>{formatMetric(metric)}</dd>
                    </div>
                    <dd style={s.metricDesc}>{metric.description}</dd>
                  </div>
                ))}
              </dl>
              <h3 style={s.suggestionTitle}>Ideas to consider when revising</h3>
              <ul style={s.suggestions}>
                {result.suggestions.map((suggestion) => <li key={suggestion}>{suggestion}</li>)}
              </ul>
              <p style={s.disclaimer}>{result.disclaimer}</p>
            </motion.div>
          )}
        </div>
      </motion.div>
    </section>
  );
}

const s = {
  section: { padding: "100px 8vw", borderTop: "1px solid rgba(255,255,255,0.06)" },
  inner: { maxWidth: 820, margin: "0 auto" },
  eyebrow: { fontFamily: "monospace", fontSize: 11, letterSpacing: "0.32em", color: "rgba(255,255,255,0.6)", marginBottom: 32 },
  title: { fontFamily: "Lora, serif", fontSize: "clamp(28px, 3.5vw, 52px)", fontWeight: 600, color: "#fff", lineHeight: 1.12, letterSpacing: "-0.02em", marginBottom: 20 },
  titleAccent: { fontStyle: "italic", color: "rgba(255,255,255,0.68)" },
  subtitle: { fontSize: 15, color: "rgba(255,255,255,0.72)", lineHeight: 1.75, maxWidth: 650, marginBottom: 32, fontWeight: 400 },
  inputWrap: { border: "1px solid rgba(255,255,255,0.2)", borderRadius: 4, overflow: "hidden", marginBottom: 16 },
  fieldLabel: { display: "block", padding: "16px 20px 4px", fontSize: 13, color: "rgba(255,255,255,0.75)" },
  textarea: { width: "100%", padding: "16px 20px", backgroundColor: "rgba(255,255,255,0.03)", border: "none", color: "rgba(255,255,255,0.86)", fontSize: 14, lineHeight: 1.75, fontFamily: "DM Sans, sans-serif", resize: "vertical", boxSizing: "border-box" },
  inputFooter: { display: "flex", flexWrap: "wrap", gap: 12, justifyContent: "space-between", alignItems: "center", padding: "12px 20px", borderTop: "1px solid rgba(255,255,255,0.12)", backgroundColor: "rgba(255,255,255,0.02)" },
  sampleBtn: { background: "none", border: "none", color: "rgba(255,255,255,0.7)", fontSize: 12, cursor: "pointer", fontFamily: "monospace", letterSpacing: "0.05em", padding: 0 },
  analyzeBtn: { backgroundColor: "#fff", color: "#080808", border: "none", borderRadius: 999, padding: "9px 22px", fontSize: 13, fontWeight: 600, cursor: "pointer", fontFamily: "DM Sans, sans-serif" },
  error: { fontSize: 14, color: "#fca5a5", marginBottom: 16 },
  results: { marginTop: 32, padding: "clamp(16px, 4vw, 32px)", backgroundColor: "rgba(255,255,255,0.03)", border: "1px solid rgba(255,255,255,0.12)", borderRadius: 4 },
  stats: { display: "flex", alignItems: "center", gap: 28, marginBottom: 24, flexWrap: "wrap" },
  scoreBlock: { display: "flex", flexDirection: "column", gap: 4 },
  scoreNum: { fontFamily: "Lora, serif", fontSize: 36, fontWeight: 700, color: "#fff", lineHeight: 1 },
  scoreLabel: { fontSize: 11, color: "rgba(255,255,255,0.7)", textTransform: "uppercase", letterSpacing: "0.1em", fontFamily: "monospace" },
  metrics: { display: "flex", flexDirection: "column", gap: 14, marginBottom: 24 },
  metric: { display: "flex", flexDirection: "column", gap: 6, borderTop: "1px solid rgba(255,255,255,0.1)", paddingTop: 12 },
  metricHeader: { display: "flex", flexWrap: "wrap", gap: 8, justifyContent: "space-between", alignItems: "center" },
  metricLabel: { fontSize: 14, color: "rgba(255,255,255,0.9)", fontWeight: 500 },
  metricValue: { fontSize: 14, color: "rgba(255,255,255,0.9)", fontFamily: "monospace", margin: 0 },
  metricDesc: { fontSize: 13, color: "rgba(255,255,255,0.67)", margin: 0 },
  stat: { fontSize: 11, color: "rgba(255,255,255,0.66)", fontFamily: "monospace" },
  suggestionTitle: { fontSize: 15, color: "#fff", marginBottom: 8 },
  suggestions: { color: "rgba(255,255,255,0.8)", paddingLeft: 20, lineHeight: 1.65, fontSize: 14 },
  disclaimer: { fontSize: 12, lineHeight: 1.6, color: "rgba(255,255,255,0.7)", borderTop: "1px solid rgba(255,255,255,0.1)", marginTop: 20, paddingTop: 16 },
};
