from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import cast

from dotenv import load_dotenv
from fastapi import Body, FastAPI, File, Form, UploadFile
from local_cache import init_cache
from pydantic import BaseModel, ConfigDict
from runtime import dependency_report
from scan_core import ScanOptions, scan_image_bytes, scan_image_path

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


class ScanHandoffRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    schema_version: str = "scanner-handoff-v1"
    image_path: str
    filename: str | None = None
    source_host: str | None = None
    source_base_url: str | None = None
    media_config_url: str | None = None
    media_file_url: str | None = None
    selection_reason: str | None = None
    media_entry_fields: list[str] | None = None
    candidate_timestamp: str | None = None
    candidate_sequence: int | None = None
    downloaded_at: str | None = None
    day: str = "default"


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_cache()
    yield


app = FastAPI(title="GlassesAI Scanner API", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok",
        "service": "scanner-api",
        "dependencies": dependency_report(),
    }


@app.post("/scan")
async def scan(
    file: UploadFile = File(...),
    day: str = Form(default="default"),
) -> dict[str, object]:
    raw = await file.read()
    return await scan_image_bytes(raw, ScanOptions(day=day, source_name=file.filename))


@app.post("/scan-burst")
async def scan_burst(
    files: list[UploadFile] = File(...),
    day: str = Form(default="default"),
) -> dict[str, object]:
    burst_results = []
    for upload in files:
        raw = await upload.read()
        result = await scan_image_bytes(raw, ScanOptions(day=day, source_name=upload.filename))
        meta = cast(dict[str, object], result["meta"])
        burst_results.append(
            {
                "filename": upload.filename,
                "status": "ok" if meta["error"] is None else meta["error"],
                "width": meta.get("width"),
                "height": meta.get("height"),
                "crop_count": meta.get("crop_count", 0),
                "summary_speech": result.get("summary_speech"),
            }
        )
    return {"frames": burst_results, "day": day}


@app.post("/scan-handoff")
async def scan_handoff(payload: ScanHandoffRequest = Body(...)) -> dict[str, object]:
    image_path = Path(payload.image_path).expanduser()
    if not image_path.is_file():
        return {
            "decisions": [{"action": "skip", "speech": "Missing handoff image."}],
            "summary_speech": "Missing handoff image.",
            "meta": {
                "error": "missing_handoff_image",
                "source_name": payload.filename or image_path.name,
                "dependencies": dependency_report(),
            },
            "crops": [],
            "handoff": payload.model_dump(),
        }

    result = await scan_image_path(
        image_path,
        ScanOptions(day=payload.day, source_name=payload.filename or image_path.name),
    )
    result["handoff"] = payload.model_dump()
    return result
