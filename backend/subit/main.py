import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from subit.api import router
from subit.config import get_settings
from subit.runner import PipelineRunner
from subit.translation_runner import TranslationRunner

settings = get_settings()
gpu_lock = threading.Lock()
runner = PipelineRunner(settings, gpu_lock)
translation_runner = TranslationRunner(settings, gpu_lock)


@asynccontextmanager
async def lifespan(_: FastAPI):
    runner.start()
    translation_runner.start()
    try:
        yield
    finally:
        translation_runner.stop()
        runner.stop()


app = FastAPI(title="Subit", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)

frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
