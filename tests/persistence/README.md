# Persistence tests

Run this feature area:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\persistence
```

- `test_cue_revisions.py` uses an isolated in-memory database to verify reversible cue edits without touching local Postgres data.
