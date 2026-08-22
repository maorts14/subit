export type AudioTrack = {
  stream_index: number
  codec_name: string
  language: string | null
  title: string | null
  channels: number | null
  channel_layout: string | null
  is_default: boolean
  is_commentary: boolean
}
export type Run = {
  id: string
  project_id: string
  status: string
  stage: string
  progress: number
  config: Record<string, unknown>
  message: string
  error_message: string | null
  cancel_requested: boolean
  created_at: string
  started_at: string | null
  completed_at: string | null
  cue_set_id: string | null
  cue_set_revision: number | null
}

export type TranslationRun = {
  id: string
  project_id: string
  source_cue_set_id: string
  source_revision: number
  output_cue_set_id: string | null
  target_language: string
  status: string
  stage: string
  progress: number
  message: string
  error_message: string | null
  cancel_requested: boolean
  total_cues: number
  failed_cues: number
  created_at: string
  started_at: string | null
  completed_at: string | null
}

export type Project = {
  id: string
  source_path: string
  display_name: string
  source_size: number
  source_modified_at: string
  duration_ms: number
  container_format: string
  selected_audio_track_index: number | null
  active_cue_set_id: string | null
  created_at: string
  updated_at: string
  audio_tracks: AudioTrack[]
  latest_run: Run | null
  translation_runs: TranslationRun[]
}

export type Cue = {
  id: string
  cue_set_id: string
  source_cue_id: string | null
  position: number
  start_ms: number
  end_ms: number
  text: string
  confidence: number | null
  warnings: string[]
}

export type CueSet = {
  id: string
  run_id: string | null
  language: string
  source_cue_set_id: string | null
  source_revision: number | null
  revision_cursor: number
  can_undo: boolean
  can_redo: boolean
  cues: Cue[]
}

export type SystemStatus = {
  ffmpeg_ready: boolean
  ffprobe_ready: boolean
  gpu: string | null
  model_dir: string
}
