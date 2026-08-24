import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from './api'
import type { AudioTrack, Cue, CueSet, Project, Run, SystemStatus, TranslationRun } from './types'

const ACTIVE_STATUSES = new Set(['queued', 'running'])
const RESUMABLE_STATUSES = new Set(['failed', 'interrupted', 'cancelled'])

function duration(milliseconds: number) {
  const total = Math.round(milliseconds / 1000)
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  return hours ? `${hours}h ${minutes}m` : `${minutes}m`
}

function bytes(value: number) {
  return `${(value / 1024 / 1024 / 1024).toFixed(1)} GB`
}

function cueTime(milliseconds: number) {
  const hours = Math.floor(milliseconds / 3_600_000)
  const minutes = Math.floor((milliseconds % 3_600_000) / 60_000)
  const seconds = Math.floor((milliseconds % 60_000) / 1000)
  const millis = milliseconds % 1000
  return `${hours.toString().padStart(2, '0')}:${minutes.toString().padStart(2, '0')}:${seconds
    .toString()
    .padStart(2, '0')}.${millis.toString().padStart(3, '0')}`
}

function parseCueTime(value: string) {
  const match = /^(\d{2}):(\d{2}):(\d{2})\.(\d{3})$/.exec(value)
  if (!match) return null
  const [, hours, minutes, seconds, millis] = match
  return ((Number(hours) * 60 + Number(minutes)) * 60 + Number(seconds)) * 1000 + Number(millis)
}

function trackName(track: AudioTrack) {
  const language = track.language?.toUpperCase() || 'UNTAGGED'
  const title = track.title ? ` · ${track.title}` : ''
  const channels = track.channel_layout || (track.channels ? `${track.channels} channels` : 'audio')
  return `${language} · ${track.codec_name.toUpperCase()} · ${channels}${title}`
}

function App() {
  const [projects, setProjects] = useState<Project[]>([])
  const [activeProject, setActiveProject] = useState<Project | null>(null)
  const [system, setSystem] = useState<SystemStatus | null>(null)
  const [cueSet, setCueSet] = useState<CueSet | null>(null)
  const [screen, setScreen] = useState<'library' | 'project'>('library')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const refreshProjects = useCallback(async () => {
    const next = await api.projects()
    setProjects(next)
    return next
  }, [])

  const loadProject = useCallback(async (id: string) => {
    const project = await api.project(id)
    setActiveProject(project)
    setScreen('project')
    const englishCueSetId = project.latest_run?.cue_set_id || project.active_cue_set_id
    const latestTranslation = project.translation_runs.find((translation) =>
      translation.source_cue_set_id === englishCueSetId &&
      translation.source_revision === project.latest_run?.cue_set_revision &&
      ['ready', 'ready_with_warnings'].includes(translation.status),
    )
    const cueSetId = latestTranslation?.output_cue_set_id || englishCueSetId
    setCueSet(cueSetId ? await api.cueSet(cueSetId) : null)
  }, [])

  useEffect(() => {
    Promise.all([refreshProjects(), api.system()])
      .then(([, status]) => setSystem(status))
      .catch((reason: Error) => setError(reason.message))
      .finally(() => setLoading(false))
  }, [refreshProjects])

  useEffect(() => {
    const run = activeProject?.latest_run
    if (!run || !ACTIVE_STATUSES.has(run.status)) return
    const timer = window.setInterval(async () => {
      try {
        const current = await api.run(run.id)
        setActiveProject((project) => (project ? { ...project, latest_run: current } : project))
        if (!ACTIVE_STATUSES.has(current.status)) {
          await loadProject(activeProject.id)
          await refreshProjects()
        }
      } catch (reason) {
        setError((reason as Error).message)
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [activeProject?.id, activeProject?.latest_run?.id, activeProject?.latest_run?.status, loadProject, refreshProjects])

  useEffect(() => {
    const translation = activeProject?.translation_runs.find((run) => ACTIVE_STATUSES.has(run.status))
    if (!activeProject || !translation) return
    const timer = window.setInterval(async () => {
      try {
        const current = await api.translationRun(translation.id)
        setActiveProject((project) => project ? {
          ...project,
          translation_runs: project.translation_runs.map((run) => run.id === current.id ? current : run),
        } : project)
        if (!ACTIVE_STATUSES.has(current.status)) {
          await loadProject(activeProject.id)
          await refreshProjects()
        }
      } catch (reason) {
        setError((reason as Error).message)
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [activeProject?.id, activeProject?.translation_runs, loadProject, refreshProjects])

  async function createProject(sourcePath: string) {
    try {
      setError(null)
      const project = await api.createProject(sourcePath)
      await refreshProjects()
      await loadProject(project.id)
    } catch (reason) {
      setError((reason as Error).message)
    }
  }

  async function deleteProject(project: Project) {
    if (!window.confirm(`Delete generated data for ${project.display_name}?\n\nThe movie is never deleted.`)) return
    try {
      await api.deleteProject(project)
      setActiveProject(null)
      setCueSet(null)
      setScreen('library')
      await refreshProjects()
    } catch (reason) {
      setError((reason as Error).message)
    }
  }

  if (loading) return <div className="boot">Loading Subit…</div>

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <button className="brand" onClick={() => setScreen('library')} aria-label="Open project library">
          <span className="brand-mark">S</span>
          <span>
            <strong>SUBIT</strong>
            <small>LOCAL SUBTITLE STUDIO</small>
          </span>
        </button>

        <nav aria-label="Projects">
          <button className={screen === 'library' ? 'nav-item active' : 'nav-item'} onClick={() => setScreen('library')}>
            <span>Project library</span>
            <b>{projects.length.toString().padStart(2, '0')}</b>
          </button>
          <div className="project-nav">
            {projects.map((project) => (
              <button
                key={project.id}
                className={activeProject?.id === project.id && screen === 'project' ? 'project-link active' : 'project-link'}
                onClick={() => loadProject(project.id).catch((reason: Error) => setError(reason.message))}
              >
                <span className={`status-dot ${project.latest_run?.status || 'idle'}`} />
                <span title={project.display_name}>{project.display_name}</span>
              </button>
            ))}
          </div>
        </nav>

        <div className="system-readout">
          <span className={system?.ffmpeg_ready ? 'system-light ready' : 'system-light'} />
          <div>
            <strong>{system?.gpu || 'GPU unavailable'}</strong>
            <small>{system?.ffmpeg_ready ? 'Media tools ready' : 'Run setup.ps1'}</small>
          </div>
        </div>
      </aside>

      <main className="main-surface">
        {error && (
          <div className="error-banner" role="alert">
            <span>{error}</span>
            <button onClick={() => setError(null)}>Dismiss</button>
          </div>
        )}

        {screen === 'library' || !activeProject ? (
          <Library projects={projects} onCreate={createProject} onOpen={loadProject} />
        ) : (
          <ProjectWorkspace
            project={activeProject}
            cueSet={cueSet}
            onCueSet={setCueSet}
            onProject={(project) => {
              setActiveProject(project)
              refreshProjects().catch((reason: Error) => setError(reason.message))
            }}
            onDelete={() => deleteProject(activeProject)}
            onError={setError}
          />
        )}
      </main>
    </div>
  )
}

function Library({
  projects,
  onCreate,
  onOpen,
}: {
  projects: Project[]
  onCreate: (path: string) => Promise<void>
  onOpen: (id: string) => Promise<void>
}) {
  const [path, setPath] = useState('')
  const [creating, setCreating] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setCreating(true)
    try {
      await onCreate(path)
    } finally {
      setCreating(false)
    }
  }

  return (
    <section className="library view-enter">
      <header className="surface-header">
        <div>
          <span className="eyebrow">LOCAL WORKSPACE</span>
          <h1>Project library</h1>
          <p>Point Subit at an MP4 or MKV. The source stays exactly where it is.</p>
        </div>
      </header>

      <form className="new-project" onSubmit={submit}>
        <label htmlFor="source-path">Movie path</label>
        <div className="path-entry">
          <input
            id="source-path"
            value={path}
            onChange={(event) => setPath(event.target.value)}
            placeholder="C:\\Movies\\feature.mkv"
            required
            autoComplete="off"
          />
          <button className="primary" disabled={creating}>{creating ? 'Inspecting…' : 'Create project'}</button>
        </div>
        <small>Opening the same path refreshes its media metadata and preserves previous runs.</small>
      </form>

      <div className="project-table" role="table" aria-label="Subtitle projects">
        <div className="table-head" role="row">
          <span>Source</span><span>Duration</span><span>Latest run</span><span>Updated</span><span />
        </div>
        {projects.length === 0 ? (
          <div className="empty-state">No projects yet. Add a movie path above.</div>
        ) : projects.map((project) => (
          <button key={project.id} className="project-row" onClick={() => onOpen(project.id)} role="row">
            <span className="source-cell">
              <strong>{project.display_name}</strong>
              <small>{project.source_path}</small>
            </span>
            <span>{duration(project.duration_ms)}</span>
            <span className="run-cell">
              <i className={`status-dot ${project.latest_run?.status || 'idle'}`} />
              {project.latest_run?.status || 'Not processed'}
            </span>
            <span>{new Date(project.updated_at).toLocaleDateString()}</span>
            <span className="row-arrow">↗</span>
          </button>
        ))}
      </div>
    </section>
  )
}

function ProjectWorkspace({
  project,
  cueSet,
  onCueSet,
  onProject,
  onDelete,
  onError,
}: {
  project: Project
  cueSet: CueSet | null
  onCueSet: (cueSet: CueSet | null) => void
  onProject: (project: Project) => void
  onDelete: () => void
  onError: (error: string | null) => void
}) {
  const [trackIndex, setTrackIndex] = useState(project.selected_audio_track_index ?? project.audio_tracks[0]?.stream_index)
  const [advanced, setAdvanced] = useState(false)
  const [showNewRun, setShowNewRun] = useState(!project.latest_run)
  const [config, setConfig] = useState({
    model: 'large-v3', device: 'cuda', compute_type: 'int8_float16', chunk_seconds: 600,
    max_line_length: 42, max_cue_characters: 84, min_duration_ms: 1000,
    max_duration_ms: 7000, max_reading_speed: 20,
  })

  useEffect(() => {
    setTrackIndex(project.selected_audio_track_index ?? project.audio_tracks[0]?.stream_index)
  }, [project.id, project.selected_audio_track_index, project.audio_tracks])

  const run = project.latest_run
  const englishCueSetId = run?.cue_set_id || project.active_cue_set_id
  const englishRevision = cueSet?.id === englishCueSetId
    ? cueSet.revision_cursor
    : run?.cue_set_revision
  const translation = project.translation_runs.find(
    (item) => item.source_cue_set_id === englishCueSetId && item.source_revision === englishRevision,
  )

  async function start() {
    if (trackIndex === undefined) return
    try {
      onError(null)
      const nextRun = await api.startRun(project.id, { audio_track_index: trackIndex, ...config })
      onProject({ ...project, selected_audio_track_index: trackIndex, latest_run: nextRun })
      onCueSet(null)
      setShowNewRun(false)
    } catch (reason) {
      onError((reason as Error).message)
    }
  }

  async function runAction(action: 'cancel' | 'resume') {
    if (!run) return
    try {
      const next = action === 'cancel' ? await api.cancelRun(run.id) : await api.resumeRun(run.id)
      onProject({ ...project, latest_run: next })
    } catch (reason) {
      onError((reason as Error).message)
    }
  }

  function updateTranslation(next: TranslationRun) {
    onProject({
      ...project,
      translation_runs: [next, ...project.translation_runs.filter((item) => item.id !== next.id)],
    })
  }

  async function startTranslation() {
    if (!englishCueSetId) return
    try {
      onError(null)
      updateTranslation(await api.startTranslation(englishCueSetId, 'he'))
    } catch (reason) {
      onError((reason as Error).message)
    }
  }

  async function translationAction(action: 'cancel' | 'resume' | 'retry') {
    if (!translation) return
    try {
      onError(null)
      const next = action === 'cancel'
        ? await api.cancelTranslation(translation.id)
        : action === 'resume'
          ? await api.resumeTranslation(translation.id)
          : await api.retryFailedTranslation(translation.id)
      updateTranslation(next)
    } catch (reason) {
      onError((reason as Error).message)
    }
  }

  async function selectCueSet(id: string | null) {
    if (!id) return
    try {
      onError(null)
      onCueSet(await api.cueSet(id))
    } catch (reason) {
      onError((reason as Error).message)
    }
  }

  return (
    <section className="workspace view-enter">
      <header className="workspace-header">
        <div>
          <span className="eyebrow">PROJECT / {project.container_format.toUpperCase()}</span>
          <h1>{project.display_name}</h1>
          <p title={project.source_path}>{project.source_path}</p>
        </div>
        <div className="header-actions">
          <button onClick={() => setShowNewRun(true)}>New run</button>
          <button className="danger-quiet" onClick={onDelete}>Delete project</button>
        </div>
      </header>

      <div className="media-strip">
        <span><small>DURATION</small>{duration(project.duration_ms)}</span>
        <span><small>FILE SIZE</small>{bytes(project.source_size)}</span>
        <span><small>AUDIO TRACKS</small>{project.audio_tracks.length}</span>
        <span><small>ACTIVE CUES</small>{cueSet?.cues.length || '—'}</span>
      </div>

      {(showNewRun || !run) && (
        <section className="run-setup">
          <div className="section-title">
            <div><span className="eyebrow">INPUT</span><h2>Processing setup</h2></div>
            {run && <button onClick={() => setShowNewRun(false)}>Close</button>}
          </div>
          <label htmlFor="audio-track">Main English soundtrack</label>
          <select id="audio-track" value={trackIndex} onChange={(event) => setTrackIndex(Number(event.target.value))}>
            {project.audio_tracks.map((track) => (
              <option key={track.stream_index} value={track.stream_index}>
                {trackName(track)}{track.is_default ? ' · DEFAULT' : ''}{track.is_commentary ? ' · COMMENTARY' : ''}
              </option>
            ))}
          </select>
          <button className="advanced-toggle" onClick={() => setAdvanced(!advanced)}>
            Advanced settings <span>{advanced ? '−' : '+'}</span>
          </button>
          {advanced && (
            <div className="advanced-grid">
              {Object.entries(config).map(([key, value]) => (
                <label key={key}>{key.replaceAll('_', ' ')}
                  <input
                    value={value}
                    type={typeof value === 'number' ? 'number' : 'text'}
                    onChange={(event) => setConfig({ ...config, [key]: typeof value === 'number' ? Number(event.target.value) : event.target.value })}
                  />
                </label>
              ))}
            </div>
          )}
          <div className="setup-footer">
            <p>One local GPU job at a time. Progress is checkpointed between audio chunks.</p>
            <button className="primary" onClick={start}>Start processing</button>
          </div>
        </section>
      )}

      {run && !showNewRun && (
        <RunProgress run={run} onCancel={() => runAction('cancel')} onResume={() => runAction('resume')} />
      )}

      {englishCueSetId && run?.status === 'ready' && (
        <TranslationPanel
          translation={translation}
          selectedLanguage={cueSet?.language || 'en'}
          onStart={startTranslation}
          onCancel={() => translationAction('cancel')}
          onResume={() => translationAction('resume')}
          onRetry={() => translationAction('retry')}
          onEnglish={() => selectCueSet(englishCueSetId)}
          onHebrew={() => selectCueSet(translation?.output_cue_set_id || null)}
        />
      )}

      {cueSet && run && (
        <CueEditor cueSet={cueSet} onCueSet={onCueSet} onError={onError} />
      )}
    </section>
  )
}

function RunProgress({ run, onCancel, onResume }: { run: Run; onCancel: () => void; onResume: () => void }) {
  const stages = ['extracting', 'transcribing', 'aligning', 'building_cues', 'exporting', 'ready']
  const currentIndex = stages.indexOf(run.stage)
  return (
    <section className="run-progress">
      <div className="section-title">
        <div><span className="eyebrow">PROCESSING RUN</span><h2>{run.status === 'ready' ? 'Ready to review' : run.message}</h2></div>
        <span className={`run-badge ${run.status}`}>{run.status}</span>
      </div>
      <div className="progress-track"><i style={{ width: `${Math.round(run.progress * 100)}%` }} /></div>
      <div className="stage-rail">
        {stages.map((stage, index) => (
          <span key={stage} className={index < currentIndex ? 'complete' : index === currentIndex ? 'current' : ''}>
            <i />{stage.replace('_', ' ')}
          </span>
        ))}
      </div>
      <div className="run-message">
        <span>{Math.round(run.progress * 100)}%</span>
        <p>{run.error_message || run.message}</p>
        {ACTIVE_STATUSES.has(run.status) && <button onClick={onCancel}>Cancel safely</button>}
        {RESUMABLE_STATUSES.has(run.status) && <button className="primary small" onClick={onResume}>Resume</button>}
      </div>
    </section>
  )
}

function TranslationPanel({
  translation,
  selectedLanguage,
  onStart,
  onCancel,
  onResume,
  onRetry,
  onEnglish,
  onHebrew,
}: {
  translation: TranslationRun | undefined
  selectedLanguage: string
  onStart: () => void
  onCancel: () => void
  onResume: () => void
  onRetry: () => void
  onEnglish: () => void
  onHebrew: () => void
}) {
  const ready = translation && ['ready', 'ready_with_warnings'].includes(translation.status)
  return (
    <section className="translation-panel">
      <div className="section-title">
        <div><span className="eyebrow">TRANSLATION</span><h2>Hebrew subtitle pass</h2></div>
        {translation && <span className={`run-badge ${translation.status}`}>{translation.status.replaceAll('_', ' ')}</span>}
      </div>
      {!translation ? (
        <div className="translation-start">
          <label>Target language
            <select value="he" disabled><option value="he">Hebrew</option></select>
          </label>
          <p>Uses the saved English cue set directly. Timing and cue order stay unchanged.</p>
          <button className="primary" onClick={onStart}>Generate Hebrew subtitles</button>
        </div>
      ) : (
        <>
          <div className="progress-track"><i style={{ width: `${Math.round(translation.progress * 100)}%` }} /></div>
          <div className="translation-readout">
            <strong>{Math.round(translation.progress * 100)}%</strong>
            <p>{translation.error_message || translation.message}</p>
            {ACTIVE_STATUSES.has(translation.status) && <button onClick={onCancel}>Cancel safely</button>}
            {RESUMABLE_STATUSES.has(translation.status) && <button className="primary small" onClick={onResume}>Resume</button>}
            {translation.status === 'ready_with_warnings' && <button onClick={onRetry}>Retry {translation.failed_cues} failed</button>}
          </div>
          {ready && (
            <div className="language-switch" aria-label="Subtitle language">
              <button className={selectedLanguage === 'en' ? 'active' : ''} onClick={onEnglish}>English</button>
              <button className={selectedLanguage === 'he' ? 'active' : ''} onClick={onHebrew}>עברית</button>
              <button onClick={onStart}>New Hebrew run</button>
            </div>
          )}
        </>
      )}
    </section>
  )
}

function CueEditor({
  cueSet,
  onCueSet,
  onError,
}: {
  cueSet: CueSet
  onCueSet: (cueSet: CueSet) => void
  onError: (error: string | null) => void
}) {
  const [query, setQuery] = useState('')
  const [warningsOnly, setWarningsOnly] = useState(false)
  const [busy, setBusy] = useState(false)
  const visible = useMemo(() => cueSet.cues.filter((cue) => {
    if (warningsOnly && cue.warnings.length === 0) return false
    return !query || cue.text.toLowerCase().includes(query.toLowerCase())
  }), [cueSet.cues, query, warningsOnly])

  async function action(callback: () => Promise<CueSet>) {
    setBusy(true)
    try {
      onError(null)
      onCueSet(await callback())
    } catch (reason) {
      onError((reason as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className={`cue-editor ${cueSet.language === 'he' ? 'hebrew' : ''}`}>
      <div className="editor-toolbar">
        <div>
          <span className="eyebrow">{cueSet.language.toUpperCase()} CUE SET / {cueSet.cues.length} CUES</span>
          <h2>{cueSet.language === 'he' ? 'Hebrew subtitle review' : 'English subtitle review'}</h2>
        </div>
        <div className="toolbar-actions">
          <button disabled={!cueSet.can_undo || busy} onClick={() => action(() => api.undo(cueSet.id))}>Undo</button>
          <button disabled={!cueSet.can_redo || busy} onClick={() => action(() => api.redo(cueSet.id))}>Redo</button>
          <a className="export" href={`/api/cue-sets/${cueSet.id}/export/srt`}>Export SRT</a>
          <a href={`/api/cue-sets/${cueSet.id}/export/json`}>JSON</a>
        </div>
      </div>
      <div className="filter-bar">
        <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search dialogue" aria-label="Search dialogue" />
        <label><input type="checkbox" checked={warningsOnly} onChange={(event) => setWarningsOnly(event.target.checked)} /> Review warnings only</label>
        <span>{visible.length} shown</span>
      </div>
      <div className="cue-list">
        {visible.map((cue) => (
          <CueRow
            key={cue.id}
            cue={cue}
            onSave={(payload) => action(() => api.updateCue(cue.id, payload))}
            onSplit={() => action(() => api.splitCue(cue.id))}
            onMerge={() => action(() => api.mergeCue(cue.id))}
          />
        ))}
      </div>
    </section>
  )
}

function CueRow({
  cue,
  onSave,
  onSplit,
  onMerge,
}: {
  cue: Cue
  onSave: (payload: { start_ms: number; end_ms: number; text: string }) => Promise<void>
  onSplit: () => Promise<void>
  onMerge: () => Promise<void>
}) {
  const [text, setText] = useState(cue.text)
  const [start, setStart] = useState(cueTime(cue.start_ms))
  const [end, setEnd] = useState(cueTime(cue.end_ms))
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved'>('idle')
  const timer = useRef<number | null>(null)

  useEffect(() => {
    setText(cue.text)
    setStart(cueTime(cue.start_ms))
    setEnd(cueTime(cue.end_ms))
  }, [cue])

  useEffect(() => () => {
    if (timer.current) window.clearTimeout(timer.current)
  }, [])

  function schedule(nextText: string, nextStart: string, nextEnd: string) {
    setSaveState('idle')
    if (timer.current) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(async () => {
      const startMs = parseCueTime(nextStart)
      const endMs = parseCueTime(nextEnd)
      if (startMs === null || endMs === null || !nextText.trim()) return
      setSaveState('saving')
      await onSave({ start_ms: startMs, end_ms: endMs, text: nextText.trim() })
      setSaveState('saved')
    }, 500)
  }

  return (
    <article className={cue.warnings.length ? 'cue-row warning' : 'cue-row'}>
      <div className="cue-index">{cue.position.toString().padStart(4, '0')}</div>
      <div className="time-fields">
        <input value={start} onChange={(event) => { setStart(event.target.value); schedule(text, event.target.value, end) }} aria-label={`Cue ${cue.position} start`} />
        <span>→</span>
        <input value={end} onChange={(event) => { setEnd(event.target.value); schedule(text, start, event.target.value) }} aria-label={`Cue ${cue.position} end`} />
      </div>
      <textarea dir="auto" value={text} onChange={(event) => { setText(event.target.value); schedule(event.target.value, start, end) }} rows={2} aria-label={`Cue ${cue.position} text`} />
      <div className="cue-meta">
        <span>{cue.confidence === null ? '—' : `${Math.round(cue.confidence * 100)}%`}</span>
        <span className={`save-state ${saveState}`}>{saveState === 'idle' ? '' : saveState}</span>
        {cue.warnings.map((warning) => <i key={warning}>{warning.replace('_', ' ')}</i>)}
      </div>
      <div className="cue-actions">
        <button onClick={onSplit}>Split</button>
        <button onClick={onMerge}>Merge next</button>
      </div>
    </article>
  )
}

export default App
