# Subit

Subit is a local, accuracy-first proof of concept for generating editable English subtitles from MP4 and MKV movies. It keeps the movie untouched, processes one soundtrack in checkpointed chunks, aligns words to the media timeline, and exports SRT plus diagnostic JSON.

## What is included

- React/Vite project library and dense cue-review UI
- One FastAPI application with an in-process background processor
- PostgreSQL persistence through Docker Compose
- FFmpeg/FFprobe media probing and 16 kHz mono extraction
- Faster-whisper Large-v3 transcription with visible GPU fallback
- WhisperX forced alignment with ASR-timestamp fallback
- Deterministic two-line cue construction and review warnings
- Safe cancellation, manual resume, chunk checkpoints, and versioned exports
- Debounced cue editing, split/merge, undo, and redo

The POC intentionally excludes translation, speaker diarization, synchronized video playback, accessibility sound captions, authentication, cloud workers, and Temporal.

## Requirements

- Windows 11
- Python 3.12
- Node.js and npm
- Docker Desktop
- NVIDIA GPU recommended; CPU fallback is available but slow
- Approximately 8 GB free for Python packages, models, and runtime tools

## Setup

The setup script creates an isolated Python environment, installs frontend dependencies, downloads a project-local FFmpeg build, immediately downloads Large-v3 and English alignment models, and runs a real GPU inference check.

```powershell
.\setup.ps1
```

Optional switches:

```powershell
.\setup.ps1 -SkipModels
.\setup.ps1 -SkipGpuTest
```

Generated tools, models, artifacts, logs, secrets, and database files are ignored by Git.

## Run

Start Postgres, apply migrations, and run the backend and frontend:

```powershell
.\start.ps1
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). Press `Ctrl+C` in the launcher to stop the application.

Run services separately when debugging:

```powershell
docker compose up -d postgres
.\start.ps1 -BackendOnly
.\start.ps1 -FrontendOnly -SkipDocker
```

Backend logs are written to `.data/logs/` when using the combined launcher.

## Workflow

1. Enter the absolute path to an MP4 or MKV.
2. Inspect the detected soundtracks and select the main English track. Commentary and dubbed tracks are alternative complete soundtracks, not individual speakers.
3. Start processing. Subit queues one GPU job and checkpoints each 5–10 minute chunk.
4. Review confidence warnings and edit cue text or timestamps.
5. Export SRT and load it alongside the original movie in VLC.

Opening the same source path refreshes the same Project. If its file metadata changed, Subit creates a new Processing Run and never mixes old chunks with the new media.

## Tests and checks

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check backend tests scripts migrations
npm --prefix frontend run build
```

The real local model test is opt-in because it loads several gigabytes onto the GPU:

```powershell
$env:SUBIT_RUN_MODEL_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest -m model tests\pipeline\test_model_smoke.py
```

See [tests/README.md](tests/README.md) for the feature test layout.

## Persistence interactions

- Opening the library uses one project query plus select-in reads for tracks and runs.
- Starting a run inserts one run and updates the selected track in one transaction.
- Progress performs one rate-limited write per stage or chunk checkpoint.
- A settled cue edit reads its neighbors, updates the cue, inserts one revision, and advances the revision cursor in one transaction.
- Export reads the active cue set once, writes a versioned file, and updates one artifact reference.

The straightforward ORM shape is intentional: these are low-frequency local interactions, so raw SQL would add complexity without improving the user experience.

## Data and safety

- Source movie files are referenced, never copied, modified, or deleted.
- Generated data lives under `.data/projects/<project-id>/`.
- Project deletion validates that the generated path remains beneath `.data/projects/` before removing it.
- The API and Vite server bind to `127.0.0.1` only.
- Existing embedded subtitles are ignored by the generation pipeline.

Domain terminology is recorded in [CONTEXT.md](CONTEXT.md). The deliberate Postgres decision is recorded in [ADR 0001](docs/adr/0001-postgres-for-local-poc.md).
