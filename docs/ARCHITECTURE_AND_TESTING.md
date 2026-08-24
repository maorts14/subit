# Subit architecture, workflow, and test guide

This document describes the local POC as it exists on 2026-08-24, how a movie becomes
English and Hebrew subtitle files, how to run every test, and how transcription recall
will be improved. The system is deliberately optimized for quality and recoverability
over real-time speed.

## System boundary

Subit references a local MP4 or MKV and never changes the source movie. The browser UI
talks to one local FastAPI application. FastAPI persists durable state in PostgreSQL and
runs two in-process workers that share one GPU lock: one for English transcription and
one for English-to-Hebrew translation.

```mermaid
flowchart LR
    UI[React + Vite UI] --> API[FastAPI API]
    API <--> DB[(PostgreSQL)]
    API --> TR[Transcription runner]
    API --> TL[Translation runner]
    TR --> GPU[Shared GPU lock]
    TL --> GPU
    TR --> FF[FFmpeg / FFprobe]
    TR --> FW[Faster-Whisper Large-v3]
    TR --> WX[WhisperX aligner]
    TL --> TG[TranslateGemma 4B]
    TR --> FS[Generated artifacts under .data]
    TL --> FS
```

The one-process design is appropriate for a single-developer POC. PostgreSQL already
separates durable state from execution. When the product moves to Temporal, the two
runners become separate workflow/activity workers without changing the Project,
Processing Run, Cue Set, or Translation Run concepts.

## Main components

| Component | Responsibility | Main files |
| --- | --- | --- |
| React/Vite | Project library, audio-track choice, progress, cue review, translation controls | `frontend/src/` |
| FastAPI | Local API, validation, exports, edit operations | `backend/subit/api.py` |
| PostgreSQL | Projects, runs, chunks, cue sets, edits, translation batches | `backend/subit/models.py` |
| Media layer | Probe tracks and extract 16 kHz mono PCM | `backend/subit/media.py` |
| Transcription | Large-v3 loading/decoding and WhisperX alignment | `backend/subit/transcription.py` |
| Processing runner | Checkpointed transcription orchestration | `backend/subit/runner.py` |
| Cue builder | Sentence grouping, timing limits, warnings, SRT rendering | `backend/subit/cue_builder.py` |
| Translation | TranslateGemma provider and cue-boundary recovery | `backend/subit/translation.py` |
| Translation runner | Checkpointed batches, retry, OOM reduction, partial success | `backend/subit/translation_runner.py` |

## Persistent domain model

- A **Project** is one canonical source path and its probed media metadata.
- An **Audio Track** is one complete alternative soundtrack in that container. It is not
  a speaker. Two people talking in one scene are normally mixed into the same track.
- A **Processing Run** is one transcription attempt with an immutable configuration.
- A **Processing Chunk** is a checkpointed time range in a Processing Run.
- An **Artifact** is a generated WAV, SRT, or diagnostic JSON file.
- A **Cue Set** is an editable ordered subtitle collection in one language.
- A **Cue Revision** makes edit, split, merge, undo, and redo operations durable.
- A **Translation Run** snapshots one exact English Cue Set revision.
- A **Translation Batch** is a retryable consecutive source-cue range.

The complete vocabulary is in [`CONTEXT.md`](../CONTEXT.md).

## English transcription flow

1. **Open and probe.** FFprobe reads duration, container, and every audio stream. The UI
   recommends a non-commentary English track when metadata permits and the user makes the
   final choice.
2. **Create the run.** The API stores the selected stream and the model, chunk, and cue
   settings. A hash prevents incompatible checkpoints from being mixed.
3. **Extract audio.** FFmpeg maps only the selected stream and writes mono, 16 kHz,
   signed-16-bit PCM to `source.wav`.
4. **Create chunks.** The default outer checkpoint size is 600 seconds. Chunks currently
   touch exactly and do not overlap.
5. **Transcribe.** Faster-Whisper runs `large-v3` on CUDA with `int8_float16`, forced
   English, beam size 5, word timestamps, Silero VAD, no previous-window conditioning,
   and a short prompt copied from the previous outer chunk. The requested model may fall
   back visibly to `medium.en` if CUDA/model loading fails.
6. **Align.** WhisperX force-aligns words with the English wav2vec2 alignment model. If
   alignment becomes unavailable, Subit retains Faster-Whisper timestamps. Alignment can
   refine existing words; it cannot recover text omitted by VAD or Whisper.
7. **Build cues.** Aligned words are grouped on pauses, punctuation, duration, and
   character limits. Cues receive confidence and readability warnings.
8. **Persist and export.** The English Cue Set is stored in PostgreSQL. SRT and diagnostic
   JSON are written under `.data/projects/<project-id>/runs/<run-id>/`.
9. **Review.** The user can edit text/timing, split or merge cues, undo/redo, and download
   a fresh versioned export.

### Current warning meanings

| Warning | Meaning |
| --- | --- |
| `low_confidence` | Mean aligned-word confidence is below 0.65. |
| `alignment_fallback` | Faster-Whisper timestamps were retained because forced alignment was unavailable. |
| `fast_reading` | Characters per displayed second exceed the configured limit. |
| `long_line` | A rendered line exceeds the configured line limit. |
| `suspicious_repetition` | The ending has a low-diversity repeated-word pattern. |

Warnings identify generated cues that deserve review. They cannot identify a missing cue,
because no database object exists for speech that was removed before decoding. Speech
coverage instrumentation is therefore part of the transcription improvement plan below.

## Hebrew translation flow

1. The user selects an exact saved English Cue Set revision and Hebrew.
2. The API snapshots cue order, text, timestamps, and nearby context into translation
   batches of at most 16 cues and 2,500 source characters.
3. TranslateGemma 4B loads locally in NF4 4-bit precision with BF16 compute.
4. Each batch is translated with four neighboring cues as context. Tagged cue boundaries
   are parsed back into one result per source cue; individual cues are retried if a batch
   boundary is lost.
5. An out-of-memory error clears CUDA memory and reduces the active batch size.
6. Completed batches are checkpointed. Cancel/resume and failed-only retry never redo
   successful batches.
7. Hebrew cues keep the exact English timestamps and source-cue links. The translated Cue
   Set is independently editable and exportable.
8. Fewer than 5% failed cues produces a warning and preserves the partial translation;
   higher failure rates fail the run.

The transcription and translation workflows are separate and run in sequence. Translation
cannot repair English dialogue that was never transcribed.

## Why hard dialogue is currently missing

The failure is primarily **speech detection recall**, not WhisperX alignment or cue
formatting.

The current transcription call enables Faster-Whisper's Silero VAD without explicit VAD
parameters. In faster-whisper 1.2.1 that means a 0.5 speech threshold, a 160 ms minimum
silence for splitting, 400 ms padding, and 30-second internal speech windows. A region
rejected by this gate is never decoded. Hard movie conditions such as low-volume speech,
strong accents, music, effects, reverberation, shouting, and simultaneous speakers can
receive a speech probability below that threshold.

This was measured on the prepared AVA-Speech movie clip `ava-zC5Fh2tTS1U`:

| Measurement | Result |
| --- | ---: |
| Clip duration | 15:00 |
| Human-labeled speech | 10:53 |
| Large-v3 end-to-end time | 4:56 |
| Generated cues | 123 |
| Current VAD speech coverage | 39.3% |
| Finished subtitle speech coverage | 37.5% |
| VAD coverage for speech with music | 20.1% |
| VAD coverage for speech with noise | 41.0% |

The close 39.3% versus 37.5% result is strong evidence that the speech gate accounts for
most missing cues on this sample. The finished cue set had 106 low-confidence warnings,
which also confirms that it is a deliberately hard accented/noisy clip.

Lowering the VAD threshold helps, but a global setting creates a precision tradeoff:

| VAD profile | Speech coverage | Music | Noise | Activity inside `NO_SPEECH` |
| --- | ---: | ---: | ---: | ---: |
| Current: threshold 0.50, pad 400 ms | 39.3% | 20.1% | 41.0% | 10.1% |
| Permissive: threshold 0.35, pad 500 ms | 48.3% | 30.4% | 49.8% | 17.3% |
| Very permissive: threshold 0.25, pad 600 ms | 54.7% | 42.3% | 55.8% | 24.4% |

`NO_SPEECH` activity is not identical to hallucination: padding crosses label boundaries,
and subtitle display windows normally outlast phonation. It is still a useful warning that
a single aggressively permissive pass will admit substantially more non-speech audio.

### Other real failure modes

- The outer 10-minute chunks have no overlap, so words straddling a boundary can be cut.
- Whisper's `no_speech_threshold` and low-log-probability interaction can still discard a
  hard region that VAD admitted.
- Whisper produces one text stream. Diarization can label speakers but cannot recover a
  second simultaneous voice; overlapping speech may require actual source separation.
- Current extraction always downmixes to mono. In a 5.1 mix, using a dialogue-heavy center
  channel or a weighted downmix may outperform mixing effects and music equally. The
  current tested movie and AVA sample are stereo, so this does not explain those results.
- WhisperX can leave individual tokens unaligned. The cue builder currently skips words
  with no timestamps instead of interpolating or keeping their ASR timestamps.
- Proper names are a different problem from missing speech. Hotwords or a project glossary
  can improve spelling but will not improve speech detection.

## Recommended transcription improvement

The recommended design is a **high-precision first pass plus targeted recall rescue**. It
preserves the good POC output and spends extra compute only where speech appears uncued.

1. Persist the first-pass VAD intervals, Whisper segments, `no_speech_prob`, average log
   probability, and alignment status. Add a timeline diagnostic for speech with no cue.
2. Add 5–10 seconds of overlap to outer chunks and deduplicate aligned words in the overlap.
3. Keep the current pass as the precision baseline.
4. Run a second, more permissive speech detector and subtract the first-pass cue activity.
   Merge and pad only uncovered candidate regions.
5. Re-transcribe each candidate without VAD and with a more permissive `no_speech_threshold`.
   This bounds hallucination risk because the permissive decoder never scans the entire
   movie.
6. For candidates that still fail, try one alternate audio representation: dialogue/voice
   isolation for stereo, or center/weighted-center extraction for surround audio.
7. Forced-align rescue text, then merge it with the first pass using time overlap,
   confidence, repetition, and empty-text rules. Never replace a good first-pass cue merely
   because a rescue hypothesis exists.
8. Interpolate isolated unaligned tokens or retain their ASR timestamps instead of silently
   dropping them.
9. Mark rescue cues with provenance and confidence so the review UI can filter them.

This design suits the product goal: a two-hour movie may take close to two hours if that
materially improves subtitle completeness. It is also extendable to cloud workers because
each rescue region is an independent, checkpointable activity.

### Experiments to run in order

| Priority | Experiment | Pass condition |
| --- | --- | --- |
| P0 | Persist VAD/decoder gaps and add chunk overlap | No regression on existing WER; boundary omissions disappear. |
| P0 | Targeted no-VAD rescue on uncued speech | AVA hard speech coverage rises materially without obvious hallucination bursts. |
| P1 | Compare VAD 0.50/0.35/0.25 only as candidate generators | Choose by final rescued WER/coverage, not VAD recall alone. |
| P1 | Stereo dialogue isolation on rescue regions | Better AVA music/noise coverage and Blender WER than raw audio. |
| P1 | Surround center and weighted-center recipes | Better results on a future 5.1 fixture; unchanged stereo behavior. |
| P2 | Compare NVIDIA Parakeet TDT as a rescue recognizer | Wins on the same hard datasets and fits the 6 GB GPU workflow. |
| P2 | Add optional project glossary/hotwords | Proper-name substitutions fall without recall/timing regression. |
| Later | Overlapped-speech separation and speaker labeling | Secondary simultaneous speech improves enough to justify cost/complexity. |

Do not optimize beam size first. Beam 5 is already reasonable, and a decoder cannot recover
audio removed by VAD. Likewise, changing WhisperX cannot solve absent transcript text.

## Evaluation strategy

No single score represents subtitle quality, so the suite uses complementary metrics.

| Metric | Detects | Does not detect |
| --- | --- | --- |
| Word error rate (WER) | Insertions, deletions, substitutions against known text | Whether broad subtitle display windows match spoken boundaries |
| WER deletion count | Missing reference words | Missing speech when no transcript reference exists |
| Timing precision/recall/IoU | Subtitle activity overlap with reference cues | Exact word meaning |
| Speech coverage recall | Whether any cue/VAD activity covers human-labeled speech | Word correctness |
| No-speech activity rate | Hallucination/padding risk | Whether admitted speech text is correct |
| chrF++ and BLEU | Hebrew text similarity to a human translation | Whether the source English was correct |
| Manual movie review | Natural timing, meaning, omissions, usability | Repeatable automated regression by itself |

### Datasets in use

| Dataset | Local size | Purpose | Limitation |
| --- | ---: | --- | --- |
| Blender open movies | ~16 MB prepared | End-to-end English WER/timing under clean, music, effects, shouting, overlap | Official subtitle windows are broader than word-aligned output |
| AVA-Speech hard clip | ~48 MB prepared | Objective movie speech coverage under music/noise | Speech labels only; no reference words |
| Sintel trailer | ~7 MB | English-to-Hebrew timing and semantic review | Embedded Hebrew has reversed visual order/spelling issues |
| MTTT TED subset | 200 sentence pairs | Modern Hebrew chrF++/BLEU and manual semantics | Text translation, not movie audio |

The retained AVA sample is an English-language, heavily accented/noisy movie excerpt. AVA
provides 40 hours of dense movie speech labels in four classes. The source list, labels,
and hosted videos are CC BY 4.0. It is the best current dataset for the exact “there is no
subtitle at all” symptom, while the Blender clips remain the text-accuracy benchmark.

### Candidate datasets for later

- **AMI Meeting Corpus:** CC BY 4.0, 100 hours, far-field and close microphones, video,
  orthographic transcripts, natural overlap. Prepare a small official test-meeting subset
  when overlap/far-field recognition becomes the next target.
- **LibriCSS:** recorded, continuous, partially overlapping LibriSpeech replay with known
  transcripts. It isolates the effect of overlap and short turn-taking, but is less movie-like.
- **LibriSpeech plus MUSAN:** deterministic synthetic SNR/music/noise mixtures provide
  controlled causal regressions. MUSAN is an 11 GB download, so it is not needed for the
  lightweight POC yet.
- **CHiME-6:** excellent noisy, distant, overlapping conversations with transcripts, but
  the underlying CHiME-5 data requires a license. It is not the first choice for this POC.

## Running the tests

All commands are run from the repository root in PowerShell.

### Deterministic checks

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check backend tests scripts migrations
npm --prefix frontend run build
```

Run a single feature area while developing:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\subtitles
.\.venv\Scripts\python.exe -m pytest tests\pipeline -m "not model"
.\.venv\Scripts\python.exe -m pytest tests\persistence
.\.venv\Scripts\python.exe -m pytest tests\translation -m "not model"
.\.venv\Scripts\python.exe -m pytest tests\evaluation
```

### Real local model smoke tests

These tests load several gigabytes onto the GPU and are opt-in:

```powershell
$env:SUBIT_RUN_MODEL_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest -m model `
  tests\pipeline\test_model_smoke.py `
  tests\translation\test_translation_model_smoke.py
```

### Blender English evaluation

Start Subit first with `.\start.ps1`, then run:

```powershell
.\.venv\Scripts\python.exe tests\evaluation\run_dataset.py `
  .data\evaluation\blender-open-movies
.\.venv\Scripts\python.exe tests\evaluation\evaluate_srt.py `
  .data\evaluation\blender-open-movies
```

Current aggregate result: 21.3% strict WER over 328 reference words. Clean dialogue is
about 14–15% WER; the music/shouting/overlap control-room clip is 37.2% WER.

### AVA-Speech hard movie coverage evaluation

Download the official small metadata plus the selected source movie:

```powershell
New-Item -ItemType Directory -Force .data\evaluation\ava-speech
curl.exe -L https://s3.amazonaws.com/ava-dataset/annotations/ava_speech_labels_v1.csv `
  --output .data\evaluation\ava-speech\ava_speech_labels_v1.csv
curl.exe -L https://s3.amazonaws.com/ava-dataset/annotations/ava_speech_file_names_v1.txt `
  --output .data\evaluation\ava-speech\ava_speech_file_names_v1.txt
curl.exe -L https://s3.amazonaws.com/ava-dataset/trainval/zC5Fh2tTS1U.mp4 `
  --output .data\evaluation\ava-speech\zC5Fh2tTS1U.mp4
```

Prepare the 15-minute, ~48 MB fixture and shifted labels:

```powershell
.\.venv\Scripts\python.exe tests\evaluation\prepare_ava_speech.py `
  .data\evaluation\ava-speech `
  .data\evaluation\ava-speech `
  .runtime\ffmpeg\bin\ffmpeg.exe
```

With Subit running, generate subtitles and calculate coverage:

```powershell
.\.venv\Scripts\python.exe tests\evaluation\run_dataset.py `
  .data\evaluation\ava-speech
.\.venv\Scripts\python.exe tests\evaluation\evaluate_speech_coverage.py `
  .data\evaluation\ava-speech
.\.venv\Scripts\python.exe tests\evaluation\evaluate_vad_coverage.py `
  .data\evaluation\ava-speech --name current
```

Compare permissive candidate VAD profiles without rerunning Large-v3:

```powershell
.\.venv\Scripts\python.exe tests\evaluation\evaluate_vad_coverage.py `
  .data\evaluation\ava-speech --threshold 0.35 --speech-pad-ms 500 `
  --name permissive-035
.\.venv\Scripts\python.exe tests\evaluation\evaluate_vad_coverage.py `
  .data\evaluation\ava-speech --threshold 0.25 --speech-pad-ms 600 `
  --name permissive-025
```

The full downloaded source is ~178 MB and can be deleted after the fixture is prepared;
the prepared clip, labels, generated subtitles, and reports are sufficient to repeat local
metrics.

### Hebrew evaluation

```powershell
.\.venv\Scripts\python.exe tests\evaluation\run_sintel_translation.py `
  .data\evaluation\sintel
.\.venv\Scripts\python.exe tests\evaluation\run_mttt_translation.py `
  .data\evaluation\mttt\reference
```

Current MTTT result is chrF++ 41.39 and BLEU 16.39 over 200 sentence pairs with zero
failed cues. These are regression baselines, not a production-quality claim.

## Research basis

- [Whisper paper](https://arxiv.org/abs/2212.04356) and
  [official inference code](https://github.com/openai/whisper/blob/main/whisper/transcribe.py)
- [Faster-Whisper repository](https://github.com/SYSTRAN/faster-whisper)
- [WhisperX paper](https://arxiv.org/abs/2303.00747) and
  [repository](https://github.com/m-bain/whisperX)
- [Silero VAD repository](https://github.com/snakers4/silero-vad)
- [AVA-Speech paper](https://arxiv.org/abs/1808.00606) and
  [official download page](https://sites.research.google/gr/ava/download/)
- [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/)
- [LibriCSS paper and dataset link](https://arxiv.org/abs/2001.11482)
- [MUSAN on OpenSLR](https://www.openslr.org/17/)
- [CHiME-6 data description](https://chimechallenge.github.io/chime6/track1_data.html)
- [Cinematic Sound Demixing Challenge paper](https://arxiv.org/abs/2308.06981)
- [NVIDIA NeMo ASR documentation](https://docs.nvidia.com/nemo/speech/nightly/asr/intro.html)
