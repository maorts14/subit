# Open-movie evaluation

This feature test uses five short clips cut from Blender Foundation's *Tears of Steel* and *Sintel*. Both films and their official English subtitles are CC BY 3.0. The media stays under `.data/evaluation/` and is not committed.

- `prepare_blender_clips.py` creates the MP4 clips and shifted reference SRT files from downloaded masters.
- `evaluate_srt.py` reports word error rate, subtitle-activity timing precision/recall/IoU, overlapping cues, and diagnostic warnings.
- `prepare_ava_speech.py` prepares one 15-minute, heavily noisy English movie excerpt from
  Google's CC BY 4.0 AVA-Speech dataset.
- `evaluate_speech_coverage.py` measures whether generated cues cover human-labeled clean,
  music-masked, and noise-masked movie speech.
- `evaluate_vad_coverage.py` measures the current or experimental Silero VAD profile against
  the same labels without rerunning Large-v3.
- `test_evaluate_srt.py` checks the SRT parser and word edit-distance calculation.
- `test_evaluate_speech_coverage.py` checks category coverage and no-speech activity metrics.

Run the metric unit test:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\evaluation
```

Run the completed local evaluation:

```powershell
.\.venv\Scripts\python.exe tests\evaluation\run_dataset.py .data\evaluation\blender-open-movies
.\.venv\Scripts\python.exe tests\evaluation\evaluate_srt.py .data\evaluation\blender-open-movies
```

Sources: [Tears of Steel downloads](https://mango.blender.org/download/), [Sintel downloads](https://durian.blender.org/wp-content/content/download.html), [Sintel sharing terms](https://durian.blender.org/sharing/).

To rebuild the local dataset from scratch, download the official source files into
`.data/evaluation/blender-open-movies/sources/`, extract the Sintel archive, then run:

```powershell
.\.venv\Scripts\python.exe tests\evaluation\prepare_blender_clips.py `
  .data\evaluation\blender-open-movies\sources `
  .data\evaluation\blender-open-movies\clips `
  .runtime\ffmpeg\bin\ffmpeg.exe
```

The clip manifest records the source URL, movie offset, duration, and license for
every sample. The retained five-clip dataset is about 16 MB; full movie masters can
be deleted after preparation.

## English-to-Hebrew reference

The official 7 MB Sintel trailer contains aligned embedded English and Hebrew SRT
tracks. Prepare it and run the real local translator with:

```powershell
.\.venv\Scripts\python.exe tests\evaluation\prepare_sintel_translation_reference.py `
  .data\evaluation\sintel .runtime\ffmpeg\bin\ffmpeg.exe
.\.venv\Scripts\python.exe tests\evaluation\run_sintel_translation.py `
  .data\evaluation\sintel
```

The embedded 2010 Hebrew track is useful for aligned semantic review, but it stores
visual word order in reverse and includes spelling errors. The evaluation reports
that limitation and never treats the raw strings as a modern-Hebrew quality target.

## Modern English-to-Hebrew quality reference

The Johns Hopkins Multitarget TED Talks Task provides a stronger human-translated Hebrew
reference: its shared test split contains about 2,000 aligned sentences from 30 talks.
Download its archive, retain a compact deterministic 200-sentence subset, and evaluate with:

```powershell
curl.exe -L https://www.cs.jhu.edu/~kevinduh/a/multitarget-tedtalks/multitarget-ted.tgz `
  --output .data\evaluation\mttt\multitarget-ted.tgz
.\.venv\Scripts\python.exe tests\evaluation\prepare_mttt_reference.py `
  .data\evaluation\mttt\multitarget-ted.tgz .data\evaluation\mttt\reference
.\.venv\Scripts\python.exe tests\evaluation\run_mttt_translation.py `
  .data\evaluation\mttt\reference
```

This benchmark measures translation text quality with chrF++ and BLEU. Sintel remains the
video/timing check; MTTT is the modern-Hebrew language-quality check.

Source: [Multitarget TED Talks Task](https://www.cs.jhu.edu/~kevinduh/a/multitarget-tedtalks/).

## Hard movie speech-coverage reference

AVA-Speech densely labels real movie speech as clean, under music, under noise, or no
speech. It has no reference words, so use it for missing-cue coverage and keep the Blender
open movies for WER. The complete download, preparation, run, and comparison commands are
in [the architecture and test guide](../../docs/ARCHITECTURE_AND_TESTING.md#ava-speech-hard-movie-coverage-evaluation).
