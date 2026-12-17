import React, { useEffect, useState } from 'react'
import { api, imageBlob } from './api'

const NAV = ['Overview', 'Analysis', 'Alerts', 'Frames', 'Evaluation', 'Custom scenario']
const title = value => String(value || '—').replaceAll('_', ' ')
const time = value => `${Math.floor((value || 0) / 60).toString().padStart(2, '0')}:${((value || 0) % 60).toString().padStart(2, '0')}`
const pct = value => value == null ? '—' : `${Math.round(value * 100)}%`

function Metric({ label, value, note }) {
  return <div className="metric"><span>{label}</span><strong>{value ?? '—'}</strong><small>{note}</small></div>
}

function Tag({ children, tone = 'neutral' }) { return <span className={`tag ${tone}`}>{children}</span> }

function Empty({ title: heading, text }) { return <div className="empty"><div className="empty-mark">◇</div><strong>{heading}</strong><p>{text}</p></div> }

function SectionHead({ eyebrow, children, right }) { return <div className="section-head"><div><span className="eyebrow">{eyebrow}</span><h2>{children}</h2></div>{right}</div> }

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

export default function App() {
  const [view, setView] = useState('Overview')
  const [ready, setReady] = useState(null)
  const [scenarios, setScenarios] = useState([])
  const [videos, setVideos] = useState({ items: [], yolox_available: false })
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

  useEffect(() => {
    Promise.allSettled([api('/ready'), api('/scenarios'), api('/videos'), api('/evaluation')]).then(([r, s, v, e]) => {
      if (r.status === 'fulfilled') setReady(r.value); else setError(r.reason.message)
      if (s.status === 'fulfilled') setScenarios(s.value.items)
      if (v.status === 'fulfilled') { setVideos(v.value); setVideoSource(v.value.items.find(x => x.available)?.name || '') }
      if (e.status === 'fulfilled') setEvaluation(e.value)
    })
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
      if (value.image_available) {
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

  async function start(path, body, next = 'Analysis') {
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

  const frames = result?.frames || []
  const events = result?.events || []
  const alerts = result?.alerts || []
  const tracks = result?.tracks || []
  const current = frames[selected]
  const currentEvents = events.filter(e => e.timestamp_s <= (current?.timestamp_s ?? -1))
  const currentAlerts = alerts.filter(a => a.timestamp_s <= (current?.timestamp_s ?? -1))
  const telemetry = detail?.telemetry || {}
  const sourceLabel = run?.source_type === 'scenario' || run?.source_type === 'custom' ? 'Authored simulation' : run?.source_type === 'local_video' ? 'Local video sample' : 'No run'
  const runScenario = name => start(`/runs/scenario/${name}`)
  const openFrame = id => { const index = frames.findIndex(f => f.frame_id === id); if (index >= 0) { setSelected(index); setPlaying(false); setView('Analysis') } }

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark">✦</div><div><strong>SENTINEL</strong><span>SECURITY ANALYST</span></div></div>
      <div className="side-label">WORKSPACE</div>
      <nav>{NAV.map((item, i) => <button key={item} className={`nav-item ${view === item ? 'active' : ''}`} onClick={() => setView(item)}><span className="nav-symbol">{['◫', '◎', '◇', '▦', '◧', '✚'][i]}</span>{item}{item === 'Alerts' && !!alerts.length && <b>{alerts.length}</b>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="system-state"><span className={`state-dot ${ready?.status === 'ready' ? 'online' : ''}`}></span><div><strong>{ready?.status === 'ready' ? 'System ready' : 'Checking service'}</strong><small>{ready?.persistence === 'supabase_postgres' ? 'Supabase Postgres' : ready?.persistence === 'local_sqlite' ? 'Local SQLite fallback' : 'API unavailable'}</small></div></div><p>Evidence-first analysis<br/>Batch replay • deterministic alerts</p></div>
    </aside>
    <main className="main">
      <header className="topbar"><div className="breadcrumbs">WORKSPACE <span>/</span> {view.toUpperCase()}</div><div className="top-meta"><Tag tone="blue">{run ? title(run.source_type) : 'DEMO READY'}</Tag><span className="top-run">{run ? `RUN ${run.run_id.slice(0, 8)}` : 'NO ACTIVE RUN'}</span></div></header>
      <div className="content">
        {error && <div className="banner error"><strong>Action needed</strong><span>{error}</span><button onClick={() => setError('')}>×</button></div>}
        {notice && <div className="banner info"><span>{notice}</span><button onClick={() => setNotice('')}>×</button></div>}
        {view === 'Overview' && <>
          <div className="hero"><div><span className="eyebrow">SECURITY OPERATIONS WORKSPACE</span><h1>Evidence you can trace.<br/><em>Decisions you can explain.</em></h1><p>Explore a stateful security analyst through authored scenarios, bounded video samples, and deterministic alerts. Processing runs in batches; the timeline replays recorded results.</p><button className="button primary large" disabled={busy || !scenarios.includes('guided_demo')} onClick={() => runScenario('guided_demo')}>{busy ? 'Processing…' : 'Run guided demonstration'} <span>↗</span></button></div><div className="hero-visual"><div className="radar"><span></span><span></span><span></span><i>✦</i></div><div className="radar-caption">FRAME → OBSERVATION → CONTEXT → EVIDENCE</div></div></div>
          <div className="section-head overview-head"><div><span className="eyebrow">CURRENT SESSION</span><h2>{run ? 'Run overview' : 'Ready to investigate'}</h2></div>{run && <Tag tone={run.status === 'completed' ? 'green' : 'amber'}>{title(run.status)}</Tag>}</div>
          <div className="metrics"><Metric label="FRAMES" value={frames.length} note="Indexed observations"/><Metric label="ENTITIES" value={tracks.length} note="Tracked within run"/><Metric label="EVENTS" value={events.length} note="Temporal transitions"/><Metric label="ALERTS" value={alerts.length} note="Rule decisions"/></div>
          <div className="overview-grid"><section className="panel"><SectionHead eyebrow="REPLAY LIBRARY" right={<Tag tone="blue">AUTHORED DATA</Tag>}>Demonstration scenarios</SectionHead><div className="scenario-list">{scenarios.length ? scenarios.map(name => <div className="scenario-row" key={name}><span className="scenario-icon">▤</span><div><strong>{name === 'guided_demo' ? 'Guided security investigation' : title(name)}</strong><small>{name === 'guided_demo' ? 'Vehicle return, gate loitering, cited evidence' : 'Deterministic scenario replay'}</small></div><button className="button small secondary" disabled={busy} onClick={() => runScenario(name)}>Run ↗</button></div>) : <p className="muted">Loading scenarios…</p>}</div></section>
          <section className="panel run-context"><SectionHead eyebrow="PROVENANCE">Processing context</SectionHead><dl><div><dt>Mode</dt><dd>{run ? sourceLabel : 'Select a scenario'}</dd></div><div><dt>Run state</dt><dd>{run ? title(run.status) : 'Awaiting input'}</dd></div><div><dt>Source</dt><dd>{run?.source_name || '—'}</dd></div><div><dt>Telemetry</dt><dd>{run?.source_type === 'local_video' ? 'Simulated flight telemetry' : run ? 'Authored / provided per frame' : '—'}</dd></div><div><dt>Persistence</dt><dd>{ready?.persistence === 'supabase_postgres' ? 'Supabase Postgres' : ready?.persistence === 'local_sqlite' ? 'Local fallback' : 'Checking'}</dd></div></dl><div className="context-note">No live drone feed is connected. Video mode processes a bounded local sample when the backend has the clip and model.</div></section></div>
          <section className="panel video-panel"><SectionHead eyebrow="OPTIONAL LOCAL INPUT" right={<Tag tone="amber">BOUNDED SAMPLE</Tag>}>Video perception</SectionHead><div className="video-controls"><label>Source<select value={videoSource} onChange={e => setVideoSource(e.target.value)}>{videos.items.filter(x => x.available).map(x => <option value={x.name} key={x.name}>{title(x.name)}</option>)}</select></label><label>Detector<select value={videoDetector} onChange={e => setVideoDetector(e.target.value)}><option value="none">No detector</option><option value="hog">HOG person</option><option value="yolox" disabled={!videos.yolox_available}>YOLOX-S person + vehicle</option></select></label><button className="button secondary" disabled={busy || !videoSource} onClick={() => start('/runs/video', { source: videoSource, detector: videoDetector, sample_interval_s: 2 })}>Process local sample ↗</button></div><p className="muted">{videos.items.some(x => x.available) ? 'Available only for clips present on the backend. Video object zones are image-space demonstration assumptions.' : 'No local video clips are available on this backend. Scenario replay remains fully available.'}</p></section>
        </>}

        {view === 'Analysis' && <><SectionHead eyebrow="RECORDED TIMELINE" right={run && <Tag tone="green">{title(run.status)}</Tag>}>Analysis workspace</SectionHead>{!run ? <Empty title="Start with a demonstration" text="Run the guided scenario from Overview to inspect frame-by-frame observations, tracks, events and alerts."/> : <>
          <div className="analysis-top"><div><strong>{title(run.source_name)}</strong><span>{sourceLabel} · {frames.length} frames · {run.run_id.slice(0, 12)}</span></div><Tag tone={run.source_type === 'local_video' ? 'amber' : 'blue'}>{run.source_type === 'local_video' ? 'BOUNDED VIDEO PROCESSING' : 'SIMULATED FRAMES'}</Tag></div>
          <div className="analysis-grid"><section className="panel frame-panel"><div className="panel-head"><div><span className="eyebrow">CURRENT EVIDENCE</span><h3>Frame {current?.frame_id}</h3></div><span className="mono">T+{time(current?.timestamp_s)}</span></div><div className={`frame-stage ${image ? 'with-image' : ''}`}>{image ? <div className="image-layer"><img src={image} alt={`Evidence frame ${current?.frame_id}`} /><div className="boxes">{detail?.observations.filter(o => o.bbox).map((o, i) => <div className="bbox" key={i} style={{ left: `${o.bbox[0] * 100}%`, top: `${o.bbox[1] * 100}%`, width: `${(o.bbox[2] - o.bbox[0]) * 100}%`, height: `${(o.bbox[3] - o.bbox[1]) * 100}%` }}><span>{o.object_type} {pct(o.confidence)}</span></div>)}</div></div> : <div className="sim-stage"><div className="sim-grid"></div><span className="sim-cross">✦</span><strong>{current?.description || 'No image associated with this frame'}</strong><small>{run.source_type === 'local_video' ? 'Sampled image unavailable on this backend' : 'Authored simulated observation · no camera image'}</small></div>}</div><div className="transport"><button className="icon-button" onClick={() => { setPlaying(false); setSelected(Math.max(0, selected - 1)) }} disabled={selected === 0}>‹</button><button className="button primary play" onClick={() => { if (selected === frames.length - 1) setSelected(0); setPlaying(!playing) }}>{playing ? 'Pause' : 'Replay'} {playing ? 'Ⅱ' : '▶'}</button><button className="icon-button" onClick={() => { setPlaying(false); setSelected(Math.min(frames.length - 1, selected + 1)) }} disabled={selected === frames.length - 1}>›</button><input type="range" min="0" max={Math.max(0, frames.length - 1)} value={selected} onChange={e => { setPlaying(false); setSelected(Number(e.target.value)) }} /><span className="mono">{selected + 1} / {frames.length}</span></div><div className="frame-strip">{frames.map((f, i) => <button key={f.frame_id} className={i === selected ? 'selected' : ''} onClick={() => { setPlaying(false); setSelected(i) }}><span>{f.frame_id}</span><small>{time(f.timestamp_s)}</small></button>)}</div></section>
          <div className="analysis-side"><section className="panel"><div className="panel-head"><div><span className="eyebrow">FRAME INTELLIGENCE</span><h3>Observation details</h3></div><Tag tone="blue">{detail?.source || current?.source}</Tag></div>{detail ? <><div className="detail-grid"><div><span>Visibility</span><strong>{title(detail.visibility)}</strong></div><div><span>Telemetry source</span><strong>{telemetry.kind === 'simulated' ? 'Simulated' : title(detail.telemetry_status)}</strong></div><div><span>Drone location</span><strong>{title(telemetry.location)}</strong></div><div><span>Object zones</span><strong>Image-space / authored</strong></div><div><span>Altitude</span><strong>{telemetry.altitude_m == null ? 'Unavailable' : `${telemetry.altitude_m} m`}</strong></div><div><span>Battery</span><strong>{telemetry.battery_pct == null ? 'Unavailable' : `${telemetry.battery_pct}%`}</strong></div></div><div className="object-list"><span className="eyebrow">OBJECTS · {detail.observations.length}</span>{detail.observations.length ? detail.observations.map((o, i) => <div className="object-row" key={i}><span className="object-icon">{o.object_type === 'person' ? '♙' : '▰'}</span><div><strong>{title(o.object_type)} <small>{o.confidence == null ? 'authored' : pct(o.confidence)}</small></strong><span>{title(o.zone)} · {title(o.activity)}</span><em>{o.association_status === 'authored_hint' ? `Authored hint: ${o.entity_hint}` : 'Identity uncertain'}</em></div></div>) : <p className="muted">No objects recorded in this frame.</p>}</div></> : <p className="muted">Loading frame details…</p>}</section><section className="panel"><div className="panel-head"><div><span className="eyebrow">ENTITY MEMORY</span><h3>Tracked entities</h3></div></div>{tracks.length ? tracks.map(t => <div className="track-row" key={t.key}><div><strong>{t.key}</strong><small>{title(t.object_type)} · {t.visit_count} visit{t.visit_count !== 1 ? 's' : ''}</small></div><Tag tone={t.identity_certain ? 'blue' : 'amber'}>{t.identity_certain ? 'Authored hint' : 'Uncertain'}</Tag><span>{title(t.state)}</span></div>) : <p className="muted">No entities tracked.</p>}</section></div></div>
          <section className="panel timeline-panel"><SectionHead eyebrow="TEMPORAL REASONING">Event timeline</SectionHead>{currentEvents.length ? <div className="timeline">{currentEvents.map((e, i) => <button className="timeline-event" key={i} onClick={() => openFrame(e.evidence_frames.at(-1))}><span className="timeline-time">{time(e.timestamp_s)}</span><span className={`timeline-dot ${e.evidence_status}`}></span><span><strong>{title(e.type)}</strong><small>{e.entity} · {title(e.zone)} · visit {e.visit_no}</small></span><Tag tone={e.evidence_status === 'confirmed' ? 'green' : 'amber'}>{e.evidence_status}</Tag></button>)}</div> : <p className="muted">No events by this frame.</p>}</section></> }</>}

        {view === 'Alerts' && <><SectionHead eyebrow="DETERMINISTIC DECISIONS" right={run && <Tag tone="blue">RULE VERSION v2</Tag>}>Security alerts</SectionHead><p className="section-intro">Alerts are tied to rule triggers and cited frames. This prototype does not record incident resolution; review each alert with a human before acting.</p>{!run ? <Empty title="No run selected" text="Process a scenario to inspect rule decisions and cited evidence."/> : alerts.length ? <div className="alert-list">{alerts.map((a, i) => <article className={`alert-card ${a.severity}`} key={i}><div className="alert-top"><div><Tag tone={a.severity === 'critical' ? 'red' : 'amber'}>{a.severity}</Tag><span className="mono">T+{time(a.timestamp_s)}</span></div><Tag tone="neutral">Resolution not recorded</Tag></div><h3>{title(a.rule_id)}</h3><p>{a.triggering_condition}</p><div className="alert-split"><div><span className="eyebrow">EVIDENCE STATUS</span><strong>{title(a.evidence_status)}</strong><small>{a.evidence_status === 'confirmed' ? 'Supported by authored observation or provided telemetry' : 'Review uncertainty and source provenance'}</small></div><div><span className="eyebrow">RECOMMENDED HUMAN ACTION</span><strong>{a.recommended_action}</strong></div></div><div className="evidence-links"><span>SUPPORTING FRAMES</span>{a.evidence_frames.map(id => <button key={id} onClick={() => openFrame(id)}>{id} ↗</button>)}</div></article>)}</div> : <Empty title="No alerts in this run" text="Normal activity produced no security or safety rule triggers."/>}</>}

        {view === 'Frames' && <><SectionHead eyebrow="SEARCHABLE EVIDENCE">Frame explorer</SectionHead>{!run ? <Empty title="No indexed frames" text="Run a scenario to search frames by time, object class and zone."/> : <><div className="panel filter-panel"><label>Start (seconds)<input type="number" min="0" value={filters.start} onChange={e => { setFramePage(old => ({ ...old, offset: 0 })); setFilters({ ...filters, start: e.target.value }) }} placeholder="Any" /></label><label>End (seconds)<input type="number" min="0" value={filters.end} onChange={e => { setFramePage(old => ({ ...old, offset: 0 })); setFilters({ ...filters, end: e.target.value }) }} placeholder="Any" /></label><label>Object<select value={filters.object} onChange={e => { setFramePage(old => ({ ...old, offset: 0 })); setFilters({ ...filters, object: e.target.value }) }}><option value="">All objects</option>{['person', 'car', 'truck', 'bus', 'motorcycle'].map(x => <option key={x}>{x}</option>)}</select></label><label>Zone<input value={filters.zone} onChange={e => { setFramePage(old => ({ ...old, offset: 0 })); setFilters({ ...filters, zone: e.target.value }) }} placeholder="e.g. main_gate" /></label><label>Evidence reference<input value={filters.evidence} onChange={e => { setFramePage(old => ({ ...old, offset: 0 })); setFilters({ ...filters, evidence: e.target.value }) }} placeholder="Run/frame or frame ID" /></label></div><div className="explorer-count">{framePage.total} matching frames <span>· evidence references open in Analysis</span></div>{framePage.items.length ? <div className="frame-table-wrap"><table className="frame-table"><thead><tr><th>FRAME</th><th>TIME</th><th>SOURCE</th><th>OBJECTS</th><th>VISIBILITY</th><th>EVIDENCE</th></tr></thead><tbody>{framePage.items.map(f => <tr key={f.frame_id} onClick={() => openFrame(f.frame_id)}><td><strong>{f.frame_id}</strong><small>{f.description}</small></td><td className="mono">{time(f.timestamp_s)}</td><td>{title(f.source)}</td><td>{f.objects.length ? f.objects.map(o => <Tag key={o} tone="blue">{o}</Tag>) : <span className="muted">None</span>}</td><td>{title(f.visibility)}</td><td><button className="text-button">Inspect ↗</button></td></tr>)}</tbody></table></div> : <Empty title="No frames match" text="Adjust time, object or zone filters to broaden the search."/>}<div className="pagination"><span>Showing {framePage.total ? framePage.offset + 1 : 0}–{Math.min(framePage.total, framePage.offset + framePage.limit)} of {framePage.total}</span><div><button disabled={framePage.offset === 0} onClick={() => setFramePage(old => ({ ...old, offset: Math.max(0, old.offset - old.limit) }))}>Previous</button><button disabled={framePage.offset + framePage.limit >= framePage.total} onClick={() => setFramePage(old => ({ ...old, offset: old.offset + old.limit }))}>Next</button></div></div></>}</>}

        {view === 'Evaluation' && <><SectionHead eyebrow="MEASURED EXPERIMENTS">Evaluation</SectionHead><div className="notice">Scenario scores use authored observations and independent expected labels. They measure temporal reasoning on seven constructed cases, not detector or field accuracy. Video scores come from a small, manually labelled frame sample.</div>{evaluation ? <><div className="eval-grid"><section className="panel"><span className="eyebrow">STATELESS VS CONTEXT-AWARE · {evaluation.scenario_cases} CASES</span><h3>Context changes the decision</h3><div className="eval-table"><div className="eval-header"><span>APPROACH</span><span>VISIT ERROR</span><span>FALSE ALERTS</span><span>MISSED ALERTS</span></div>{[['Naive frame baseline', evaluation.naive], ['Conservative frame baseline', evaluation.fair_stateless], ['Stateful context', evaluation.stateful]].map(([name, data]) => <div className="eval-row" key={name}><strong>{name}</strong><span>{data.visits_absolute_error}</span><span>{data.false_alerts}</span><span>{data.missed_alerts}</span></div>)}</div><p className="muted">Event labels predate explicit visibility-state events; event-count differences are not a clean improvement metric.</p></section><section className="panel"><span className="eyebrow">VIDEO PERCEPTION · {evaluation.video.sample_frames} FRAMES</span><h3>Detector sample</h3><div className="detector-rows">{Object.entries(evaluation.video.results).map(([name, data]) => <div className="detector-card" key={name}><div><strong>{name.toUpperCase()}</strong><small>CPU mean {data.mean_frame_s}s/frame · load {data.load_s}s</small></div><div><span>PERSON</span><strong>P {pct(data.counts.person.precision)} · R {pct(data.counts.person.recall)}</strong></div><div><span>VEHICLE</span><strong>P {pct(data.counts.vehicle.precision)} · R {pct(data.counts.vehicle.recall)}</strong></div></div>)}</div><p className="muted">{evaluation.video.matching}</p></section></div><section className="panel limitations"><SectionHead eyebrow="FAILURE ANALYSIS">Known limitations</SectionHead><div className="limits-grid">{evaluation.video.limitations.map((item, i) => <div key={i}><span>0{i + 1}</span><p>{item}</p></div>)}</div><details><summary>Scenario failure details</summary><div className="failure-grid"><div><strong>Stateful</strong>{evaluation.stateful_failures.map((f, i) => <p key={i}>{f}</p>)}</div><div><strong>Conservative baseline</strong>{evaluation.fair_failures.map((f, i) => <p key={i}>{f}</p>)}</div></div></details></section></> : <Empty title="Evaluation unavailable" text="The backend evaluation endpoint could not be loaded. Check the API service and retry."/>}</>}

        {view === 'Custom scenario' && <><SectionHead eyebrow="AUTHOR YOUR OWN INPUT">Custom scenario</SectionHead><p className="section-intro">Create up to 20 ordered frames, assign observations, and provide bounded drone telemetry. The same deterministic processor and evidence contract handle the result.</p><CustomForm onSubmit={payload => start('/runs/custom', payload)} busy={busy}/></>}
      </div>
    </main>
  </div>
}
