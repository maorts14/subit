# Subtitle tests

Run this feature area:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\subtitles
```

- `test_cue_builder.py` checks readable cue grouping, line limits, warnings, overlap prevention, and SRT timestamps.
