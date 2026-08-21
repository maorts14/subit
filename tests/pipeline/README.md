# Pipeline tests

Run deterministic pipeline rules:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\pipeline -m "not model"
```

`test_model_smoke.py` is opt-in because it loads the multi-gigabyte model and exercises the local GPU. Enable it with `SUBIT_RUN_MODEL_TESTS=1` after setup.
