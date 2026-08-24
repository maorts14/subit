import type { CueSet, Project, Run, SystemStatus, TranslationRun } from './types'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json', ...init.headers } : init?.headers,
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({ detail: response.statusText }))
    throw new Error(payload.detail || response.statusText)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}
export const api = {
  system: () => request<SystemStatus>('/api/system'),
  projects: () => request<Project[]>('/api/projects'),
  project: (id: string) => request<Project>(`/api/projects/${id}`),
  createProject: (source_path: string) =>
    request<Project>('/api/projects', {
      method: 'POST',
      body: JSON.stringify({ source_path }),
    }),
  deleteProject: (project: Project) =>
    request<void>(`/api/projects/${project.id}`, {
      method: 'DELETE',
      body: JSON.stringify({ confirm_source_path: project.source_path }),
    }),
  startRun: (projectId: string, payload: Record<string, unknown>) =>
    request<Run>(`/api/projects/${projectId}/runs`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  run: (id: string) => request<Run>(`/api/runs/${id}`),
  cancelRun: (id: string) => request<Run>(`/api/runs/${id}/cancel`, { method: 'POST' }),
  resumeRun: (id: string) => request<Run>(`/api/runs/${id}/resume`, { method: 'POST' }),
  cueSet: (id: string) => request<CueSet>(`/api/cue-sets/${id}`),
  startTranslation: (cueSetId: string, target_language = 'he') =>
    request<TranslationRun>(`/api/cue-sets/${cueSetId}/translations`, {
      method: 'POST',
      body: JSON.stringify({ target_language }),
    }),
  translationRun: (id: string) => request<TranslationRun>(`/api/translation-runs/${id}`),
  cancelTranslation: (id: string) =>
    request<TranslationRun>(`/api/translation-runs/${id}/cancel`, { method: 'POST' }),
  resumeTranslation: (id: string) =>
    request<TranslationRun>(`/api/translation-runs/${id}/resume`, { method: 'POST' }),
  retryFailedTranslation: (id: string) =>
    request<TranslationRun>(`/api/translation-runs/${id}/retry-failed`, { method: 'POST' }),
  updateCue: (id: string, payload: { start_ms: number; end_ms: number; text: string }) =>
    request<CueSet>(`/api/cues/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  splitCue: (id: string) =>
    request<CueSet>(`/api/cues/${id}/split`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),
  mergeCue: (id: string) => request<CueSet>(`/api/cues/${id}/merge-next`, { method: 'POST' }),
  undo: (id: string) => request<CueSet>(`/api/cue-sets/${id}/undo`, { method: 'POST' }),
  redo: (id: string) => request<CueSet>(`/api/cue-sets/${id}/redo`, { method: 'POST' }),
}
