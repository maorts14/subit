# Tests

Run the deterministic suite from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest
```
Feature areas:

- `subtitles/` — cue construction and SRT formatting
- `persistence/` — cue revisions, split/merge, undo, and redo
- `pipeline/` — processing-state rules and the opt-in real model smoke test
- `evaluation/` — open-movie clips, reference subtitles, and accuracy metrics
- `translation/` — batching, boundary recovery, snapshots, retries, and warning repair

Run the large local model smoke test after `setup.ps1`:

```powershell
$env:SUBIT_RUN_MODEL_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest -m model tests\pipeline\test_model_smoke.py
```
