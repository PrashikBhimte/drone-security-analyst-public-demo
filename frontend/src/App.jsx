import React, { useEffect, useRef, useState } from 'react'
import { api, imageBlob } from './api'

const NAV = ['Overview', 'Analysis', 'Alerts', 'Frames', 'AI Analyst', 'Evaluation', 'Custom scenario']
const title = value => String(value || '—').replaceAll('_', ' ')
const time = value => `${Math.floor((value || 0) / 60).toString().padStart(2, '0')}:${((value || 0) % 60).toString().padStart(2, '0')}`
const pct = value => value == null ? '—' : `${Math.round(value * 100)}%`

function Metric({ label, value, note }) {
  return <div className="metric"><span>{label}</span><strong>{value ?? '—'}</strong><small>{note}</small></div>
}

function Tag({ children, tone = 'neutral' }) { return <span className={`tag ${tone}`}>{children}</span> }

function Empty({ title: heading, text }) { return <div className="empty"><div className="empty-mark">◇</div><strong>{heading}</strong><p>{text}</p></div> }

function SectionHead({ eyebrow, children, right }) { return <div className="section-head"><div><span className="eyebrow">{eyebrow}</span><h2>{children}</h2></div>{right}</div> }

function GuidedStory({ onOpen }) {
  const steps = [
    ['d1', 'Input', 'Authored text frame and car observation; flight location, altitude and battery are simulated.'],
    ['d2', 'Same visit', 'Another sighting of the hinted vehicle remains visit 1. An observation is not a new arrival.'],
    ['d5', 'Second visit', 'Frame d3 explicitly records an exit; the authored hint returns at d5, so this is visit 2.'],
    ['d6', 'Alert and evidence', 'The person has stayed at the gate for 120 seconds. The rule cites d2 and d6; open Alerts to inspect both.'],
  ]
  return <section className="panel guided-story" aria-label="Guided demonstration explanation">
    <div><span className="eyebrow">FOLLOW THE EVIDENCE</span><h3>How this run reaches its decisions</h3><p>Six authored frames supply object labels and continuity hints. There is no camera stream or visual identity matching in this scenario.</p></div>
    <div className="guided-steps">{steps.map(([id, heading, body], i) => <button key={id} onClick={() => onOpen(id)}><span>0{i + 1} · {id}</span><strong>{heading}</strong><small>{body}</small></button>)}</div>
    <p className="guided-legend"><strong>Evidence labels:</strong> confirmed = explicit authored observation; inferred = rule conclusion with a short visibility gap or simulated telemetry; uncertain = identity or presence cannot be proved. Missing detections alone never confirm an exit.</p>
  </section>
}

function CustomForm({ onSubmit, busy }) {
  const makeRow = index => ({ frame_id: `custom_${index + 1}`, timestamp_s: index * 60, description: '', object_type: 'person', zone: 'main_gate', activity: 'standing', entity_hint: 'person_1', altitude_m: 25, battery_pct: 80 })
  const [rows, setRows] = useState([makeRow(0), makeRow(1), makeRow(2)])
  const [error, setError] = useState('')
  function update(i, key, value) { setRows(old => old.map((row, n) => n === i ? { ...row, [key]: value } : row)) }
  function submit(event) {
    event.preventDefault()
    if (rows.length < 1 || rows.length > 20) return setError('Use between 1 and 20 frames.')
    const ids = new Set()
    let previous = -1
    const frames = []
    for (const row of rows) {
      const timestamp = Number(row.timestamp_s), altitude = Number(row.altitude_m), battery = Number(row.battery_pct)
      if (!/^[A-Za-z0-9_-]{1,64}$/.test(row.frame_id) || ids.has(row.frame_id)) return setError('Frame IDs must be unique and use letters, numbers, _ or -.')
      if (!Number.isInteger(timestamp) || timestamp < previous || timestamp < 0 || timestamp > 604800) return setError('Timestamps must be whole seconds, ordered from earliest to latest.')
      if (!Number.isFinite(altitude) || altitude < 0 || altitude > 10000 || !Number.isFinite(battery) || battery < 0 || battery > 100) return setError('Altitude must be 0–10,000 m and battery 0–100%.')
      if (!/^[A-Za-z0-9_]{1,64}$/.test(row.zone)) return setError('Zone must use letters, numbers or underscores.')
      ids.add(row.frame_id); previous = timestamp
      frames.push({ frame_id: row.frame_id, timestamp_s: timestamp, description: row.description.slice(0, 500),
        telemetry: { altitude_m: altitude, battery_pct: battery, location: row.zone, kind: 'simulated' },
        observations: row.object_type === 'none' ? [] : [{ object_type: row.object_type, zone: row.zone,
          activity: row.activity || 'present', entity_hint: row.entity_hint || null }] })
    }
    setError(''); onSubmit({ frames })
  }
  return <form onSubmit={submit} className="custom-form">
    <div className="notice">Each row is a simulated frame. Entity hints are authored by you; the system does not identify people or vehicles from appearance. Critical alerts use deterministic rules.</div>
    {rows.map((row, i) => <div className="form-row" key={i}>
      <div className="form-row-title"><strong>Frame {i + 1}</strong><button type="button" className="text-button" onClick={() => setRows(rows.filter((_, n) => n !== i))} disabled={rows.length === 1}>Remove</button></div>
      <label>Frame ID<input value={row.frame_id} onChange={e => update(i, 'frame_id', e.target.value)} maxLength={64} /></label>
      <label>Time (seconds)<input type="number" min="0" max="604800" value={row.timestamp_s} onChange={e => update(i, 'timestamp_s', e.target.value)} /></label>
      <label>Object<select value={row.object_type} onChange={e => update(i, 'object_type', e.target.value)}>{['none', 'person', 'car', 'truck', 'bus', 'motorcycle'].map(x => <option key={x}>{x}</option>)}</select></label>
      <label>Image-space zone<input value={row.zone} onChange={e => update(i, 'zone', e.target.value)} maxLength={64} /></label>
      <label>Activity<select value={row.activity} onChange={e => update(i, 'activity', e.target.value)}>{['standing', 'walking', 'entering', 'parked', 'present', 'exited_property'].map(x => <option key={x}>{x}</option>)}</select></label>
      <label>Authored entity hint<input value={row.entity_hint} onChange={e => update(i, 'entity_hint', e.target.value)} maxLength={64} /></label>
      <label>Drone altitude (m)<input type="number" min="0" max="10000" value={row.altitude_m} onChange={e => update(i, 'altitude_m', e.target.value)} /></label>
      <label>Drone battery (%)<input type="number" min="0" max="100" value={row.battery_pct} onChange={e => update(i, 'battery_pct', e.target.value)} /></label>
      <label className="wide">Observation note<input value={row.description} onChange={e => update(i, 'description', e.target.value)} maxLength={500} placeholder="What is visible in this frame?" /></label>
    </div>)}
    {error && <p className="form-error">{error}</p>}
    <div className="form-actions"><button type="button" className="button secondary" onClick={() => setRows([...rows, makeRow(rows.length)])} disabled={rows.length >= 20}>+ Add frame</button><button className="button primary" disabled={busy}>{busy ? 'Processing…' : 'Process custom scenario'}</button></div>
  </form>
}

function EvaluationExtras({ evaluation }) {
  const investigation = evaluation?.investigation
  if (!investigation) return null
  const methodNames = { full_context: 'Full-context LLM', tools: 'Evidence tools', fallback: 'Deterministic fallback' }
  return <div className="evaluation-extras"><section className="panel"><SectionHead eyebrow="INDEPENDENT SCENARIO LABELS">Alert and event outcomes</SectionHead><div className="eval-scroll"><table className="frame-table"><thead><tr><th>APPROACH</th><th>FALSE ALERTS</th><th>MISSED</th><th>DUPLICATE</th><th>EVENTS CORRECT</th><th>EVENTS MISSED</th></tr></thead><tbody>{[['Naive', evaluation.naive], ['Conservative', evaluation.fair_stateless], ['Stateful', evaluation.stateful]].map(([name, row]) => <tr key={name}><td>{name}</td><td>{row.false_alerts}</td><td>{row.missed_alerts}</td><td>{row.duplicate_alerts}</td><td>{row.event_correct}/{row.event_total}</td><td>{row.event_missed}</td></tr>)}</tbody></table></div><p className="muted">Current stateful processing emits explicit visibility events absent from the original expected event labels; event false/missed counts include this definition difference. Long occlusion still misses the independently expected alert.</p></section><section className="panel"><SectionHead eyebrow="NINE FIXED QUESTIONS · MANUAL REVIEW">Investigation comparison</SectionHead><p className="muted">Same run/question set, independently written expected facts. Correct grades require the requested conclusion; partial grades preserve omissions or misleading references. Provider fallback is counted separately.</p><div className="eval-scroll"><table className="frame-table"><thead><tr><th>APPROACH</th><th>CORRECT</th><th>PARTIAL</th><th>UNAVAILABLE</th><th>INVALID REFS</th><th>UNSUPPORTED CLAIM CASES</th><th>MEDIAN TIME</th><th>TOOLS</th><th>INPUT / OUTPUT TOKENS</th></tr></thead><tbody>{Object.entries(investigation.methods).map(([key, row]) => <tr key={key}><td>{methodNames[key]}</td><td>{row.grades.correct || 0}</td><td>{row.grades.partial || 0}</td><td>{row.grades.unavailable || 0}</td><td>{row.citation_grades.invalid || 0}</td><td>{row.unsupported_claim_cases.length}</td><td>{row.median_latency_s === 0 ? "<0.001s" : `${row.median_latency_s}s`}</td><td>{row.tool_calls}</td><td>{row.token_calls_reported ? `${row.input_tokens_reported} / ${row.output_tokens_reported} across ${row.token_calls_reported} calls` : 'Not available'}</td></tr>)}</tbody></table></div><p className="muted">Evidence-tool mode returned {investigation.methods.tools.provider_answers} provider answers and {investigation.methods.tools.fallback_answers} labeled fallbacks. Token totals include only successful provider calls; fallback and timed-out calls have no provider token usage. This small selected question set is not a general accuracy estimate.</p><details><summary>Question-by-question manual review</summary>{investigation.cases.map(c => <div className="investigation-case" key={c.id}><strong>{c.question}</strong><small>Expected: {c.expected}</small>{Object.entries(c.ratings).map(([key, rating]) => <p key={key}><b>{methodNames[key]}:</b> {rating.grade}; references {rating.citation_grade}. {rating.note}</p>)}</div>)}</details></section><section className="panel"><SectionHead eyebrow="LOCAL CPU + SQLITE">Ingestion and indexed retrieval</SectionHead><div className="eval-scroll"><table className="frame-table"><thead><tr><th>FRAMES</th><th>PROCESS</th><th>PERSIST</th><th>TIME QUERY MEDIAN</th><th>OBJECT + ZONE MEDIAN</th></tr></thead><tbody>{evaluation.scale.results.map(row => <tr key={row.frames}><td>{row.frames}</td><td>{row.process_s}s</td><td>{row.persist_s}s</td><td>{row.query_median_ms.time}ms</td><td>{row.query_median_ms.object_zone}ms</td></tr>)}</tbody></table></div><p className="muted">100 repetitions per indexed query. Local SQLite and synthetic frames only; excludes video decoding, model inference, network, PostgreSQL, concurrent drones and cold starts.</p></section></div>
}

function AnalystView({ run, events, summary, messages, question, setQuestion, busy, error, ask, openFrame, setView }) {
  if (!run) return <Empty title="Select a completed run" text="Run the guided demonstration first, then ask questions about its stored evidence." />
  const citationButton = c => <button key={c} onClick={() => c.startsWith('frame:') ? openFrame(c.slice(6)) : c.startsWith('event:') ? openFrame(events[Number(c.slice(6))]?.evidence_frames?.at(-1)) : setView('Alerts')}>{c} ↗</button>
  return <div className="analyst-layout"><section className="panel analyst-main"><p className="section-intro">Answers use only this run’s stored evidence. Review cited frames before acting. Simulation includes authored entity hints and telemetry.</p><div className="analyst-summary"><span className="eyebrow">RUN SUMMARY · {summary?.mode === 'provider' ? 'AI GENERATED' : 'DETERMINISTIC'}</span><p>{summary?.answer || 'Loading summary…'}</p>{summary?.citations?.map(citationButton)}</div><div className="analyst-messages">{messages.length ? messages.map((m, i) => <div className={`analyst-message ${m.role}`} key={i}><strong>{m.role === 'assistant' ? (m.mode === 'provider' ? `AI answer · ${m.provider}` : 'Deterministic fallback') : 'You'}</strong><p>{m.text}</p>{m.citations?.length > 0 && <div className="evidence-links">{m.citations.map(citationButton)}</div>}{m.tool_trace?.length > 0 && <details><summary>Retrieval trace</summary>{m.tool_trace.map((t, n) => <small key={n}>{t.tool}: {t.status}{t.evidence?.length ? ` · ${t.evidence.join(', ')}` : ''}<br /></small>)}</details>}</div>) : <p className="muted">Choose a suggested question or ask about this run.</p>}</div>{busy && <p role="status">Retrieving evidence and preparing answer…</p>}{error && <p className="banner error">{error}</p>}<form className="analyst-form" onSubmit={e => { e.preventDefault(); ask() }}><input aria-label="Ask about run evidence" value={question} maxLength={1000} onChange={e => setQuestion(e.target.value)} placeholder="Ask about visits, alerts or evidence…" /><button className="button primary" disabled={busy || question.trim().length < 3}>Ask ↗</button></form></section><aside className="panel analyst-suggestions"><span className="eyebrow">SUGGESTED QUESTIONS</span>{['Why did the loitering alert trigger?', 'How many visits did the vehicle make?', 'What evidence supports the alerts?'].map(q => <button key={q} disabled={busy} onClick={() => ask(q)}>{q} ↗</button>)}<p className="muted">Generic video detections do not establish identity or intent. This is a batch analysis, not a live feed.</p></aside></div>
}

export default function App() {
  const [view, setView] = useState('Overview')
  const [ready, setReady] = useState(null)
  const [bootState, setBootState] = useState('connecting')
  const [scenarios, setScenarios] = useState([])
  const [videos, setVideos] = useState({ items: [], yolox_available: false })
  const [replays, setReplays] = useState([])
  const [evaluation, setEvaluation] = useState(null)
  const [run, setRun] = useState(null)
  const [result, setResult] = useState(null)
  const [selected, setSelected] = useState(0)
  const [detail, setDetail] = useState(null)
  const [image, setImage] = useState(null)
  const [busy, setBusy] = useState(false)
  const [playing, setPlaying] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [filters, setFilters] = useState({ start: '', end: '', object: '', zone: '', evidence: '' })
  const [framePage, setFramePage] = useState({ items: [], total: 0, offset: 0, limit: 8 })
  const [videoSource, setVideoSource] = useState('')
  const [videoDetector, setVideoDetector] = useState('none')
  const [analystSummary, setAnalystSummary] = useState(null)
  const [analystMessages, setAnalystMessages] = useState([])
  const [analystQuestion, setAnalystQuestion] = useState('')
  const [analystBusy, setAnalystBusy] = useState(false)
  const [analystError, setAnalystError] = useState('')
  const [streamScenario, setStreamScenario] = useState('security')
  const [streamIntervalMs, setStreamIntervalMs] = useState(1500)
  const [streamState, setStreamState] = useState(null)
  const streamSending = useRef(false)

  async function loadStartup() {
    setBootState('connecting'); setError('')
    const [r, s, v, e, p] = await Promise.allSettled([
      api('/ready', { onRetry: (attempt, total) => setBootState(`waking ${attempt}/${total}`) }),
      api('/scenarios'), api('/videos'), api('/evaluation'), api('/replays'),
    ])
    if (r.status === 'fulfilled') setReady(r.value); else setReady(null)
    if (s.status === 'fulfilled') setScenarios(s.value.items)
    if (v.status === 'fulfilled') { setVideos(v.value); setVideoSource(v.value.items.find(x => x.available)?.name || '') }
    if (e.status === 'fulfilled') setEvaluation(e.value)
    if (p.status === 'fulfilled') setReplays(p.value.items)
    if (r.status === 'rejected' || s.status === 'rejected') {
      setBootState('error')
      setError(r.status === 'rejected' ? r.reason.message : 'Scenario list unavailable. Select Retry connection to try again.')
    } else setBootState('ready')
  }

  useEffect(() => {
    loadStartup()
    const previous = sessionStorage.getItem('analyst_run_id')
    if (previous) api(`/runs/${previous}/results`).then(data => { setRun(data); setResult(data.result) }).catch(() => sessionStorage.removeItem('analyst_run_id'))
  }, [])

  useEffect(() => {
    const frame = result?.frames[selected]
    if (!frame || !run) { setDetail(null); setImage(null); return }
    let active = true
    setDetail(null); setImage(null)
    api(`/runs/${run.run_id}/frames/${frame.frame_id}`).then(async value => {
      if (!active) return
      setDetail(value)
      if (value.image_url) setImage(value.image_url)
      else if (value.image_available) {
        const url = await imageBlob(run.run_id, frame.frame_id)
        if (active) setImage(url); else if (url) URL.revokeObjectURL(url)
      }
    }).catch(e => active && setError(e.message))
    return () => { active = false }
  }, [result, selected, run])

  useEffect(() => { if (!playing || !result?.frames.length) return
    const id = setInterval(() => setSelected(old => old >= result.frames.length - 1 ? (setPlaying(false), old) : old + 1), 1200)
    return () => clearInterval(id)
  }, [playing, result])

  useEffect(() => { if (!run) return
    const params = new URLSearchParams({ limit: '8', offset: String(framePage.offset) })
    if (filters.start) params.set('start_s', filters.start)
    if (filters.end) params.set('end_s', filters.end)
    if (filters.object) params.set('object_type', filters.object)
    if (filters.zone) params.set('zone', filters.zone)
    if (filters.evidence) params.set('evidence_ref', filters.evidence)
    api(`/runs/${run.run_id}/frames?${params}`).then(setFramePage).catch(e => setError(e.message))
  }, [run, filters, framePage.offset])

  useEffect(() => {
    setAnalystMessages([]); setAnalystSummary(null); setAnalystError('')
    if (!run?.run_id) return
    let active = true
    api(`/runs/${run.run_id}/analyst/summary`, { timeoutMs: 60000 }).then(value => { if (active) setAnalystSummary(value) })
      .catch(e => { if (active) setAnalystError(e.message) })
    return () => { active = false }
  }, [run?.run_id])

  async function askAnalyst(question = analystQuestion) {
    const trimmed = question.trim()
    if (!run || trimmed.length < 3 || analystBusy) return
    setAnalystBusy(true); setAnalystError(''); setAnalystQuestion('')
    const history = analystMessages.slice(-4).map(m => ({ role: m.role === 'assistant' ? 'model' : 'user', text: m.text }))
    setAnalystMessages(old => [...old, { role: 'user', text: trimmed }])
    try {
      const response = await api(`/runs/${run.run_id}/analyst/ask`, { method: 'POST', timeoutMs: 60000, body: JSON.stringify({ question: trimmed, history }) })
      setAnalystMessages(old => [...old, { role: 'assistant', text: response.answer, ...response }])
    } catch (e) { setAnalystError(e.message) }
    finally { setAnalystBusy(false) }
  }

  async function start(path, body, next = 'Analysis') {
    if (run?.source_type === 'simulated_stream' && run.status === 'processing') {
      setError('Stop the current simulated stream before opening another run.'); setView('Analysis'); return
    }
    setBusy(true); setError(''); setNotice(''); setPlaying(false)
    try {
      const started = await api(path, { method: 'POST', ...(body ? { body: JSON.stringify(body) } : {}) })
      const data = await api(`/runs/${started.run_id}/results`)
      sessionStorage.setItem('analyst_run_id', started.run_id)
      setRun({ ...data, run_id: started.run_id }); setResult(data.result); setSelected(0); setFramePage(old => ({ ...old, offset: 0 }))
      setView(next); setNotice(started.replayed ? 'Opened existing idempotent run.' : 'Batch processing complete. Replay the recorded frames below.')
    } catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }

  async function startStream() {
    if (run?.source_type === 'simulated_stream' && run.status === 'processing') {
      setError('Stop the current simulated stream before creating another.'); setView('Analysis'); return
    }
    setBusy(true); setError(''); setNotice(''); setPlaying(false)
    try {
      const feed = await api(`/stream-scenarios/${streamScenario}/frames`)
      const created = await api('/streams', { method: 'POST', body: JSON.stringify({ scenario: streamScenario }) })
      const data = await api(`/runs/${created.run_id}/results`)
      sessionStorage.setItem('analyst_run_id', created.run_id)
      setRun(data); setResult(data.result || { frames: [], events: [], alerts: [], tracks: [] }); setSelected(0)
      setStreamState({ runId: created.run_id, frames: feed.frames, next: 0, paused: true,
        intervalMs: streamIntervalMs, lastLatencyMs: null, newEvents: [], newAlerts: [] })
      setView('Analysis'); setNotice('Incremental simulated stream ready. Select Step or Start to send the first observation.')
    } catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }

  async function stepStream() {
    const state = streamState
    if (!state || state.next >= state.frames.length || streamSending.current) return
    streamSending.current = true
    setBusy(true)
    try {
      const update = await api(`/streams/${state.runId}/frames`, { method: 'POST', body: JSON.stringify(state.frames[state.next]) })
      const data = await api(`/runs/${state.runId}/results`)
      setRun(data); setResult(data.result); setSelected(Math.max(0, update.received_frames - 1))
      setStreamState(old => old?.runId === state.runId ? { ...old, next: update.received_frames,
        lastLatencyMs: update.processing_ms, newEvents: update.new_events, newAlerts: update.new_alerts } : old)
      if (state.next + 1 === state.frames.length) {
        await api(`/streams/${state.runId}/complete`, { method: 'POST' })
        const completed = await api(`/runs/${state.runId}/results`)
        setRun(completed); setStreamState(old => old?.runId === state.runId ? { ...old, paused: true } : old)
        setNotice('Simulated stream completed; all observations and decisions are persisted.')
      }
    } catch (e) { setError(e.message); setStreamState(old => old ? { ...old, paused: true } : old) }
    finally { streamSending.current = false; setBusy(false) }
  }

  async function stopStream() {
    if (!run || run.source_type !== 'simulated_stream' || run.status !== 'processing' || streamSending.current) return
    setStreamState(old => old ? { ...old, paused: true } : old)
    try {
      await api(`/streams/${run.run_id}/cancel`, { method: 'POST' })
      setRun(await api(`/runs/${run.run_id}/results`))
      setNotice('Simulated stream stopped. Its recorded observations remain available for inspection.')
    } catch (e) { setError(e.message) }
  }

  useEffect(() => {
    if (!streamState || streamState.paused || streamState.next >= streamState.frames.length ||
        run?.run_id !== streamState.runId || run?.status !== 'processing') return
    const timer = setTimeout(() => stepStream(), streamState.intervalMs)
    return () => clearTimeout(timer)
  }, [streamState, run?.run_id, run?.status])

  const frames = result?.frames || []
  const events = result?.events || []
  const alerts = result?.alerts || []
  const tracks = result?.tracks || []
  const current = frames[selected]
  const currentEvents = events.filter(e => e.timestamp_s <= (current?.timestamp_s ?? -1))
  const currentAlerts = alerts.filter(a => a.timestamp_s <= (current?.timestamp_s ?? -1))
  const telemetry = detail?.telemetry || {}
  const sourceLabel = run?.source_type === 'scenario' || run?.source_type === 'custom' ? 'Authored simulation' : run?.source_type === 'simulated_stream' ? 'Incremental simulated stream' : run?.source_type === 'local_video' ? 'Local video sample' : run?.source_type === 'preprocessed_video' ? 'Preprocessed real-video replay' : 'No run'
  const runScenario = name => start(`/runs/scenario/${name}`)
  const openFrame = id => { const index = frames.findIndex(f => f.frame_id === id); if (index >= 0) { setSelected(index); setPlaying(false); setView('Analysis') } }

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark">✦</div><div><strong>SENTINEL</strong><span>SECURITY ANALYST</span></div></div>
      <div className="side-label">WORKSPACE</div>
      <nav>{NAV.map((item, i) => <button key={item} className={`nav-item ${view === item ? 'active' : ''}`} onClick={() => setView(item)}><span className="nav-symbol">{['◫', '◎', '◇', '▦', '✧', '◧', '✚'][i]}</span>{item}{item === 'Alerts' && !!alerts.length && <b>{alerts.length}</b>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="system-state"><span className={`state-dot ${ready?.status === 'ready' ? 'online' : ''}`}></span><div><strong>{ready?.status === 'ready' ? 'System ready' : bootState === 'error' ? 'Connection needs retry' : 'Starting backend'}</strong><small>{ready?.persistence === 'supabase_postgres' ? 'Supabase Postgres' : ready?.persistence === 'local_sqlite' ? 'Local SQLite fallback' : bootState.startsWith('waking') ? `Free host waking · ${bootState.slice(7)}` : 'Checking API and database'}</small></div></div><p>Evidence-first analysis<br/>{run?.source_type === 'simulated_stream' ? 'Incremental simulation' : 'Batch replay'} • deterministic alerts</p></div>
    </aside>
    <main className="main">
      <header className="topbar"><div className="breadcrumbs">WORKSPACE <span>/</span> {view.toUpperCase()}</div><div className="top-meta"><Tag tone="blue">{run ? title(run.source_type) : 'DEMO READY'}</Tag><span className="top-run">{run ? `RUN ${run.run_id.slice(0, 8)}` : 'NO ACTIVE RUN'}</span></div></header>
      <div className="content">
        {error && <div className="banner error"><strong>Action needed</strong><span>{error}</span>{bootState === 'error' && <button className="retry-button" onClick={loadStartup}>Retry connection</button>}<button aria-label="Dismiss error" onClick={() => setError('')}>×</button></div>}
        {notice && <div className="banner info"><span>{notice}</span><button onClick={() => setNotice('')}>×</button></div>}
        {view === 'Overview' && <>
          <div className="hero"><div><span className="eyebrow">SECURITY OPERATIONS WORKSPACE</span><h1>Evidence you can trace.<br/><em>Decisions you can explain.</em></h1><p>Start with six authored text frames and simulated drone telemetry. See how observations become visits and events, then inspect a deterministic alert and its cited frames. Processing is batched; the timeline replays recorded results.</p><button className="button primary large" disabled={busy || !scenarios.includes('guided_demo')} onClick={() => runScenario('guided_demo')}>{busy ? 'Processing…' : 'Run guided demonstration'} <span>↗</span></button>{bootState !== 'ready' && <p className="startup-hint" role="status">{bootState === 'error' ? 'Backend unavailable. Use Retry connection above.' : 'Starting the free backend; the first visit may take about a minute.'}</p>}</div><div className="hero-visual"><div className="radar"><span></span><span></span><span></span><i>✦</i></div><div className="radar-caption">FRAME → OBSERVATION → CONTEXT → EVIDENCE</div></div></div>
          <div className="section-head overview-head"><div><span className="eyebrow">CURRENT SESSION</span><h2>{run ? 'Run overview' : 'Ready to investigate'}</h2></div>{run && <Tag tone={run.status === 'completed' ? 'green' : 'amber'}>{title(run.status)}</Tag>}</div>
          <div className="metrics"><Metric label="FRAMES" value={frames.length} note="Indexed observations"/><Metric label="ENTITIES" value={tracks.length} note="Tracked within run"/><Metric label="EVENTS" value={events.length} note="Temporal transitions"/><Metric label="ALERTS" value={alerts.length} note="Rule decisions"/></div>
          <div className="overview-grid"><section className="panel"><SectionHead eyebrow="REPLAY LIBRARY" right={<Tag tone="blue">AUTHORED DATA</Tag>}>Demonstration scenarios</SectionHead><div className="scenario-list">{scenarios.length ? scenarios.map(name => <div className="scenario-row" key={name}><span className="scenario-icon">▤</span><div><strong>{name === 'guided_demo' ? 'Guided security investigation' : title(name)}</strong><small>{name === 'guided_demo' ? 'Vehicle return, gate loitering, cited evidence' : 'Deterministic scenario replay'}</small></div><button className="button small secondary" disabled={busy} onClick={() => runScenario(name)}>Run ↗</button></div>) : <p className="muted">Loading scenarios…</p>}</div></section>
          <section className="panel run-context"><SectionHead eyebrow="PROVENANCE">Processing context</SectionHead><dl><div><dt>Mode</dt><dd>{run ? sourceLabel : 'Select a scenario'}</dd></div><div><dt>Run state</dt><dd>{run ? title(run.status) : 'Awaiting input'}</dd></div><div><dt>Source</dt><dd>{run?.source_name || '—'}</dd></div><div><dt>Telemetry</dt><dd>{['local_video', 'preprocessed_video', 'simulated_stream'].includes(run?.source_type) ? 'Simulated flight telemetry' : run ? 'Authored / provided per frame' : '—'}</dd></div><div><dt>Persistence</dt><dd>{ready?.persistence === 'supabase_postgres' ? 'Supabase Postgres' : ready?.persistence === 'local_sqlite' ? 'Local fallback' : 'Checking'}</dd></div></dl><div className="context-note">No live drone feed is connected. Video mode processes a bounded local sample when the backend has the clip and model.</div></section></div>
          <section className="panel stream-panel"><SectionHead eyebrow="ARRIVING OBSERVATIONS" right={<Tag tone="blue">SIMULATED STREAM</Tag>}>Incremental drone simulation</SectionHead><p>Send authored frames one at a time. Each request indexes its frame and evaluates rules before the next arrives. Drone telemetry is simulated; no physical drone or live video is connected.</p><div className="video-controls"><label>Scenario<select value={streamScenario} onChange={e => setStreamScenario(e.target.value)}>{scenarios.map(name => <option key={name} value={name}>{title(name)}</option>)}</select></label><label>Replay interval<select value={streamIntervalMs} onChange={e => setStreamIntervalMs(Number(e.target.value))}><option value={500}>0.5 seconds</option><option value={1500}>1.5 seconds</option><option value={3000}>3 seconds</option></select></label><button className="button secondary" disabled={busy || !scenarios.includes(streamScenario)} onClick={startStream}>Create stream ↗</button></div><p className="muted">Security duration uses each frame's original timestamp, regardless of replay interval. The security scenario alerts at frame 3 of 4.</p></section>
          <section className="panel video-panel"><SectionHead eyebrow="OPTIONAL LOCAL INPUT" right={<Tag tone="amber">BOUNDED SAMPLE</Tag>}>Video perception</SectionHead><div className="video-controls"><label>Source<select value={videoSource} onChange={e => setVideoSource(e.target.value)}>{videos.items.filter(x => x.available).map(x => <option value={x.name} key={x.name}>{title(x.name)}</option>)}</select></label><label>Detector<select value={videoDetector} onChange={e => setVideoDetector(e.target.value)}><option value="none">No detector</option><option value="hog">HOG person</option><option value="yolox" disabled={!videos.yolox_available}>YOLOX-S person + vehicle</option></select></label><button className="button secondary" disabled={busy || !videoSource} onClick={() => start('/runs/video', { source: videoSource, detector: videoDetector, sample_interval_s: 2 })}>Process local sample ↗</button></div><p className="muted">{videos.items.some(x => x.available) ? 'Available only for clips present on the backend. Video object zones are image-space demonstration assumptions.' : 'No local video clips are available on this backend. Scenario replay remains fully available.'}</p></section>
        </>}

        {view === 'Analysis' && run?.source_type === 'simulated_stream' && <section className="panel stream-control"><SectionHead eyebrow="INCREMENTAL OBSERVATIONS" right={<Tag tone="blue">SIMULATED STREAM</Tag>}>Stream control</SectionHead><p>Frames arrive through separate API requests. Security duration uses authored observation timestamps; playback speed only changes the wait between requests. No real drone or live video is connected.</p><div className="stream-status"><strong>{frames.length} / {streamState?.frames.length || '?'} frames indexed</strong><span>State: {run.error === 'cancelled_by_user' ? 'stopped' : run.error === 'interrupted_by_restart' ? 'interrupted by backend restart' : run.status === 'processing' ? streamState?.paused ? 'paused' : 'running' : run.status}</span><span>Latest request: {streamState?.lastLatencyMs == null ? '—' : `${streamState.lastLatencyMs} ms`}</span></div><div className="stream-actions">{run.status === 'processing' && streamState && <><button className="button secondary" disabled={busy || streamState.next >= streamState.frames.length} onClick={() => setStreamState(old => ({ ...old, paused: !old.paused }))}>{streamState.paused ? 'Start / resume' : 'Pause'}</button><button className="button secondary" disabled={busy || !streamState.paused || streamState.next >= streamState.frames.length} onClick={stepStream}>Step one frame</button></>}{run.status === 'processing' && <button className="button secondary" disabled={busy} onClick={stopStream}>Stop stream</button>}</div>{run.status === 'processing' && !streamState && <p className="muted">The browser controller was lost after a reload. Stop this run and create a new stream; replay from the middle is not supported.</p>}{streamState?.newEvents.length > 0 && <p className="stream-new">New events: {streamState.newEvents.map(e => `${title(e.type)} (${e.entity})`).join(', ')}</p>}{streamState?.newAlerts.length > 0 && <p className="stream-new alert">New alert: {streamState.newAlerts.map(a => `${title(a.rule_id)} at observation ${a.timestamp_s}s`).join(', ')} — inspect its cited frames in Alerts.</p>}</section>}
        {view === 'Analysis' && <><SectionHead eyebrow={run?.source_type === 'simulated_stream' ? 'ARRIVING TIMELINE' : 'RECORDED TIMELINE'} right={run && <Tag tone="green">{title(run.status)}</Tag>}>Analysis workspace</SectionHead>{!run ? <Empty title="Start with a demonstration" text="Run the guided scenario from Overview to inspect frame-by-frame observations, tracks, events and alerts."/> : <>
          <div className="analysis-top"><div><strong>{title(run.source_name)}</strong><span>{sourceLabel} · {frames.length} frames · {run.run_id.slice(0, 12)}</span></div><Tag tone={['local_video', 'preprocessed_video'].includes(run.source_type) ? 'amber' : 'blue'}>{run.source_type === 'local_video' ? 'BOUNDED VIDEO PROCESSING' : run.source_type === 'preprocessed_video' ? 'PREPROCESSED VIDEO REPLAY' : run.source_type === 'simulated_stream' ? 'INCREMENTAL SIMULATION' : 'SIMULATED FRAMES'}</Tag></div>
          {run.source_name === 'guided_demo' && run.source_type !== 'simulated_stream' && <GuidedStory onOpen={openFrame} />}
          <div className="analysis-grid"><section className="panel frame-panel"><div className="panel-head"><div><span className="eyebrow">CURRENT EVIDENCE</span><h3>Frame {current?.frame_id || 'pending'}</h3></div><span className="mono">T+{time(current?.timestamp_s)}</span></div><div className={`frame-stage ${image ? 'with-image' : ''}`}>{image ? <div className="image-layer"><img src={image} alt={`Evidence frame ${current?.frame_id}`} /><div className="boxes">{detail?.observations.filter(o => o.bbox).map((o, i) => <div className="bbox" key={i} style={{ left: `${o.bbox[0] * 100}%`, top: `${o.bbox[1] * 100}%`, width: `${(o.bbox[2] - o.bbox[0]) * 100}%`, height: `${(o.bbox[3] - o.bbox[1]) * 100}%` }}><span>{o.object_type} {pct(o.confidence)}</span></div>)}</div></div> : <div className="sim-stage"><div className="sim-grid"></div><span className="sim-cross">✦</span><strong>{current?.description || (run.source_type === 'simulated_stream' ? 'Waiting for the first observation' : 'No image associated with this frame')}</strong><small>{run.source_type === 'local_video' ? 'Sampled image unavailable on this backend' : 'Authored simulated observation · no camera image'}</small></div>}</div><div className="transport"><button className="icon-button" onClick={() => { setPlaying(false); setSelected(Math.max(0, selected - 1)) }} disabled={selected === 0}>‹</button><button className="button primary play" disabled={!frames.length} onClick={() => { if (selected === frames.length - 1) setSelected(0); setPlaying(!playing) }}>{playing ? 'Pause' : 'Replay'} {playing ? 'Ⅱ' : '▶'}</button><button className="icon-button" onClick={() => { setPlaying(false); setSelected(Math.min(frames.length - 1, selected + 1)) }} disabled={selected >= frames.length - 1}>›</button><input type="range" min="0" max={Math.max(0, frames.length - 1)} value={selected} onChange={e => { setPlaying(false); setSelected(Number(e.target.value)) }} /><span className="mono">{frames.length ? selected + 1 : 0} / {frames.length}</span></div><div className="frame-strip">{frames.map((f, i) => <button key={f.frame_id} className={i === selected ? 'selected' : ''} onClick={() => { setPlaying(false); setSelected(i) }}><span>{f.frame_id}</span><small>{time(f.timestamp_s)}</small></button>)}</div></section>
          <div className="analysis-side"><section className="panel"><div className="panel-head"><div><span className="eyebrow">FRAME INTELLIGENCE</span><h3>Observation details</h3></div><Tag tone="blue">{detail?.source || current?.source}</Tag></div>{detail ? <><div className="detail-grid"><div><span>Visibility</span><strong>{title(detail.visibility)}</strong></div><div><span>Telemetry source</span><strong>{run?.source_type === 'simulated_stream' || telemetry.kind === 'simulated' ? 'Simulated' : title(detail.telemetry_status)}</strong></div><div><span>Drone location</span><strong>{title(telemetry.location)}</strong></div><div><span>Object zones</span><strong>Image-space / authored</strong></div><div><span>Altitude</span><strong>{telemetry.altitude_m == null ? 'Unavailable' : `${telemetry.altitude_m} m`}</strong></div><div><span>Battery</span><strong>{telemetry.battery_pct == null ? 'Unavailable' : `${telemetry.battery_pct}%`}</strong></div></div><div className="object-list"><span className="eyebrow">OBJECTS · {detail.observations.length}</span>{detail.observations.length ? detail.observations.map((o, i) => <div className="object-row" key={i}><span className="object-icon">{o.object_type === 'person' ? '♙' : '▰'}</span><div><strong>{title(o.object_type)} <small>{o.confidence == null ? 'authored' : pct(o.confidence)}</small></strong><span>{title(o.zone)} · {title(o.activity)}</span><em>{o.association_status === 'authored_hint' ? `Authored hint: ${o.entity_hint}` : 'Identity uncertain'}</em></div></div>) : <p className="muted">No objects recorded in this frame.</p>}</div></> : <p className="muted">{frames.length ? 'Loading frame details…' : 'Awaiting the first observation.'}</p>}</section><section className="panel"><div className="panel-head"><div><span className="eyebrow">ENTITY MEMORY</span><h3>Tracked entities</h3></div></div>{tracks.length ? tracks.map(t => <div className="track-row" key={t.key}><div><strong>{t.key}</strong><small>{title(t.object_type)} · {t.visit_count} visit{t.visit_count !== 1 ? 's' : ''}</small></div><Tag tone={t.identity_certain ? 'blue' : 'amber'}>{t.identity_certain ? 'Authored hint' : 'Uncertain'}</Tag><span>{title(t.state)}</span></div>) : <p className="muted">No entities tracked.</p>}</section></div></div>
          <section className="panel timeline-panel"><SectionHead eyebrow="TEMPORAL REASONING">Event timeline</SectionHead>{currentEvents.length ? <div className="timeline">{currentEvents.map((e, i) => <button className="timeline-event" key={i} onClick={() => openFrame(e.evidence_frames.at(-1))}><span className="timeline-time">{time(e.timestamp_s)}</span><span className={`timeline-dot ${e.evidence_status}`}></span><span><strong>{title(e.type)}</strong><small>{e.entity} · {title(e.zone)} · visit {e.visit_no}</small></span><Tag tone={e.evidence_status === 'confirmed' ? 'green' : 'amber'}>{e.evidence_status}</Tag></button>)}</div> : <p className="muted">No events by this frame.</p>}</section></> }</>}

        {view === 'Alerts' && <><SectionHead eyebrow="DETERMINISTIC DECISIONS" right={run && <Tag tone="blue">RULE VERSION v2</Tag>}>Security alerts</SectionHead><p className="section-intro">Alerts are tied to rule triggers and cited frames. This prototype does not record incident resolution; review each alert with a human before acting.</p>{!run ? <Empty title="No run selected" text="Process a scenario to inspect rule decisions and cited evidence."/> : alerts.length ? <div className="alert-list">{alerts.map((a, i) => <article className={`alert-card ${a.severity}`} key={i}><div className="alert-top"><div><Tag tone={a.severity === 'critical' ? 'red' : 'amber'}>{a.severity}</Tag><span className="mono">T+{time(a.timestamp_s)}</span></div><Tag tone="neutral">Resolution not recorded</Tag></div><h3>{title(a.rule_id)}</h3><p>{a.triggering_condition}</p><div className="alert-split"><div><span className="eyebrow">EVIDENCE STATUS</span><strong>{title(a.evidence_status)}</strong><small>{a.evidence_status === 'confirmed' ? 'Supported by authored observation or provided telemetry' : 'Review uncertainty and source provenance'}</small></div><div><span className="eyebrow">RECOMMENDED HUMAN ACTION</span><strong>{a.recommended_action}</strong></div></div><div className="evidence-links"><span>SUPPORTING FRAMES</span>{a.evidence_frames.map(id => <button key={id} onClick={() => openFrame(id)}>{id} ↗</button>)}</div></article>)}</div> : <Empty title="No alerts in this run" text="Normal activity produced no security or safety rule triggers."/>}</>}

        {view === 'Frames' && <><SectionHead eyebrow="SEARCHABLE EVIDENCE">Frame explorer</SectionHead>{!run ? <Empty title="No indexed frames" text="Run a scenario to search frames by time, object class and zone."/> : <><div className="panel filter-panel"><label>Start (seconds)<input type="number" min="0" value={filters.start} onChange={e => { setFramePage(old => ({ ...old, offset: 0 })); setFilters({ ...filters, start: e.target.value }) }} placeholder="Any" /></label><label>End (seconds)<input type="number" min="0" value={filters.end} onChange={e => { setFramePage(old => ({ ...old, offset: 0 })); setFilters({ ...filters, end: e.target.value }) }} placeholder="Any" /></label><label>Object<select value={filters.object} onChange={e => { setFramePage(old => ({ ...old, offset: 0 })); setFilters({ ...filters, object: e.target.value }) }}><option value="">All objects</option>{['person', 'car', 'truck', 'bus', 'motorcycle'].map(x => <option key={x}>{x}</option>)}</select></label><label>Zone<input value={filters.zone} onChange={e => { setFramePage(old => ({ ...old, offset: 0 })); setFilters({ ...filters, zone: e.target.value }) }} placeholder="e.g. main_gate" /></label><label>Evidence reference<input value={filters.evidence} onChange={e => { setFramePage(old => ({ ...old, offset: 0 })); setFilters({ ...filters, evidence: e.target.value }) }} placeholder="Run/frame or frame ID" /></label></div><div className="explorer-count">{framePage.total} matching frames <span>· evidence references open in Analysis</span></div>{framePage.items.length ? <div className="frame-table-wrap"><table className="frame-table"><thead><tr><th>FRAME</th><th>TIME</th><th>SOURCE</th><th>OBJECTS</th><th>VISIBILITY</th><th>EVIDENCE</th></tr></thead><tbody>{framePage.items.map(f => <tr key={f.frame_id} onClick={() => openFrame(f.frame_id)}><td><strong>{f.frame_id}</strong><small>{f.description}</small></td><td className="mono">{time(f.timestamp_s)}</td><td>{title(f.source)}</td><td>{f.objects.length ? f.objects.map(o => <Tag key={o} tone="blue">{o}</Tag>) : <span className="muted">None</span>}</td><td>{title(f.visibility)}</td><td><button className="text-button">Inspect ↗</button></td></tr>)}</tbody></table></div> : <Empty title="No frames match" text="Adjust time, object or zone filters to broaden the search."/>}<div className="pagination"><span>Showing {framePage.total ? framePage.offset + 1 : 0}–{Math.min(framePage.total, framePage.offset + framePage.limit)} of {framePage.total}</span><div><button disabled={framePage.offset === 0} onClick={() => setFramePage(old => ({ ...old, offset: Math.max(0, old.offset - old.limit) }))}>Previous</button><button disabled={framePage.offset + framePage.limit >= framePage.total} onClick={() => setFramePage(old => ({ ...old, offset: old.offset + old.limit }))}>Next</button></div></div></>}</>}

        {view === 'Evaluation' && <><SectionHead eyebrow="MEASURED EXPERIMENTS">Evaluation</SectionHead><div className="notice">Scenario scores use authored observations and independent expected labels. They measure temporal reasoning on seven constructed cases, not detector or field accuracy. Video scores come from a small, manually labelled frame sample.</div>{evaluation ? <><div className="eval-grid"><section className="panel"><span className="eyebrow">STATELESS VS CONTEXT-AWARE · {evaluation.scenario_cases} CASES</span><h3>Context changes the decision</h3><div className="eval-table"><div className="eval-header"><span>APPROACH</span><span>VISIT ERROR</span><span>FALSE ALERTS</span><span>MISSED ALERTS</span></div>{[['Naive frame baseline', evaluation.naive], ['Conservative frame baseline', evaluation.fair_stateless], ['Stateful context', evaluation.stateful]].map(([name, data]) => <div className="eval-row" key={name}><strong>{name}</strong><span>{data.visits_absolute_error}</span><span>{data.false_alerts}</span><span>{data.missed_alerts}</span></div>)}</div><p className="muted">Event labels predate explicit visibility-state events; event-count differences are not a clean improvement metric.</p></section><section className="panel"><span className="eyebrow">VIDEO PERCEPTION · {evaluation.video.sample_frames} FRAMES</span><h3>Detector sample</h3><div className="detector-rows">{Object.entries(evaluation.video.results).map(([name, data]) => <div className="detector-card" key={name}><div><strong>{name.toUpperCase()}</strong><small>CPU mean {data.mean_frame_s}s/frame · load {data.load_s}s</small></div><div><span>PERSON</span><strong>P {pct(data.counts.person.precision)} · R {pct(data.counts.person.recall)}</strong></div><div><span>VEHICLE</span><strong>P {pct(data.counts.vehicle.precision)} · R {pct(data.counts.vehicle.recall)}</strong></div></div>)}</div><p className="muted">{evaluation.video.matching}</p></section></div>{evaluation.stateful.missed_alerts > 0 && <p className="notice evaluation-caveat">The long-occlusion case remains a missed expected loiter alert: a long visibility gap cannot prove continuous presence. Its independent expected label is unchanged.</p>}<section className="panel limitations"><SectionHead eyebrow="FAILURE ANALYSIS">Known limitations</SectionHead><div className="limits-grid">{evaluation.video.limitations.map((item, i) => <div key={i}><span>0{i + 1}</span><p>{item}</p></div>)}</div><details><summary>Scenario failure details</summary><div className="failure-grid"><div><strong>Stateful</strong>{evaluation.stateful_failures.map((f, i) => <p key={i}>{f}</p>)}</div><div><strong>Conservative baseline</strong>{evaluation.fair_failures.map((f, i) => <p key={i}>{f}</p>)}</div></div></details></section></> : <Empty title="Evaluation unavailable" text="The backend evaluation endpoint could not be loaded. Check the API service and retry."/>}</>}

        {view === 'Custom scenario' && <><SectionHead eyebrow="AUTHOR YOUR OWN INPUT">Custom scenario</SectionHead><p className="section-intro">Create up to 20 ordered frames, assign observations, and provide bounded drone telemetry. The same deterministic processor and evidence contract handle the result.</p><CustomForm onSubmit={payload => start('/runs/custom', payload)} busy={busy}/></>}
        {view === 'AI Analyst' && <><SectionHead eyebrow="READ-ONLY EVIDENCE ASSISTANT">AI Analyst</SectionHead><AnalystView run={run} events={events} summary={analystSummary} messages={analystMessages} question={analystQuestion} setQuestion={setAnalystQuestion} busy={analystBusy} error={analystError} ask={askAnalyst} openFrame={openFrame} setView={setView} /></>}
        {view === 'Overview' && replays.length > 0 && <section className="panel replay-panel"><SectionHead eyebrow="REAL FOOTAGE · OFFLINE INFERENCE" right={<Tag tone="amber">PREPROCESSED REPLAY</Tag>}>Video evidence sample</SectionHead><p>Replay sampled frames from an aerial walking clip. YOLOX-S predictions were computed locally and stored without manual correction. Drone telemetry is simulated, zones are image-space assumptions, and identity associations remain uncertain. No live detection or drone connection is running.</p><button className="button secondary" disabled={busy} onClick={() => start('/runs/replay/people_walk')}>Open real-video replay ↗</button><p className="muted">Footage: <a href={replays[0].source_url} target="_blank" rel="noreferrer">{replays[0].creator} on Pexels</a> · <a href={replays[0].license_url} target="_blank" rel="noreferrer">usage license</a> · {replays[0].sampling_interval_s} second sampling · model {replays[0].model_version}</p></section>}
        {view === 'Analysis' && run?.source_type === 'preprocessed_video' && <p className="notice">Preprocessed real-video replay: boxes are actual YOLOX-S predictions on sampled frames. Telemetry is simulated; zones are assumed image-space regions. Repeated detections do not establish identity or intent. No alert means no configured rule triggered on this sampled evidence. Footage: <a href={replays[0]?.source_url} target="_blank" rel="noreferrer">{replays[0]?.creator || "Pexels"}</a>.</p>}
        {view === 'Evaluation' && <EvaluationExtras evaluation={evaluation} />}
      </div>
    </main>
  </div>
}
