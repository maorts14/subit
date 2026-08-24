# Translation tests

Run the deterministic translation suite without downloading a model:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\translation
```

The suite covers cue-boundary parsing, individual-cue recovery, OOM batch reduction,
source-revision snapshots, checkpoint construction, and manual warning repair. The opt-in
real-model evaluation is documented in the evaluation suite because it downloads and runs
TranslateGemma on the local GPU.

After Hugging Face authentication and Gemma license acceptance, run the small real-model
smoke test with:

```powershell
$env:SUBIT_RUN_TRANSLATION_MODEL_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest tests\translation\test_translation_model_smoke.py
```
