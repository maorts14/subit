# Open-movie evaluation

This feature test uses five short clips cut from Blender Foundation's *Tears of Steel* and *Sintel*. Both films and their official English subtitles are CC BY 3.0. The media stays under `.data/evaluation/` and is not committed.

- `prepare_blender_clips.py` creates the MP4 clips and shifted reference SRT files from downloaded masters.
- `evaluate_srt.py` reports word error rate, subtitle-activity timing precision/recall/IoU, overlapping cues, and diagnostic warnings.
- `test_evaluate_srt.py` checks the SRT parser and word edit-distance calculation.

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
