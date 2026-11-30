"""FastAPI application for BinSight — Waste Sorting, Contamination Triage & Municipal Analytics."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.analytics import ledger
from app.classifier import infer_item_from_image_upload, list_presets, triage_item
from app.models import (
    AnalyticsSummary,
    CustomRulebookInput,
    MunicipalityRulebook,
    PresetItem,
    TriageRequest,
    TriageResult,
)
from app.municipalities import build_custom_rulebook, list_municipalities, resolve_municipality

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
MEDIA_DIR = BASE_DIR / "docs" / "images"

app = FastAPI(
    title="BinSight API",
    description="AI Waste Sorting, Contamination Triage & Municipal Diversion Analytics",
    version=__version__,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "binsight",
        "version": __version__,
        "municipalities_loaded": len(list_municipalities()),
        "presets_loaded": len(list_presets()),
    }


@app.get("/api/municipalities", response_model=list[MunicipalityRulebook])
def get_municipalities() -> list[MunicipalityRulebook]:
    return list_municipalities()


@app.post("/api/custom-rulebook", response_model=MunicipalityRulebook)
def preview_custom_rulebook(payload: CustomRulebookInput) -> MunicipalityRulebook:
    return build_custom_rulebook(payload)


@app.get("/api/presets", response_model=list[PresetItem])
def get_presets() -> list[PresetItem]:
    return list_presets()


@app.post("/api/triage", response_model=TriageResult)
def post_triage(payload: TriageRequest) -> TriageResult:
    try:
        result = triage_item(payload, engine_mode="hybrid_rules_v1")
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if payload.record_to_ledger:
        ledger.record(result)
    return result


@app.post("/api/triage/image", response_model=TriageResult)
async def post_triage_image(
    file: UploadFile = File(...),
    municipality_id: str = Form("seattle"),
    hint_text: Optional[str] = Form(None),
    condition: Optional[str] = Form(None),
    custom_rulebook_json: Optional[str] = Form(None),
    record_to_ledger: bool = Form(True),
) -> TriageResult:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Image exceeds 10 MB limit.")

    custom_rb: Optional[CustomRulebookInput] = None
    if custom_rulebook_json:
        try:
            custom_rb = CustomRulebookInput.model_validate(json.loads(custom_rulebook_json))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid custom_rulebook_json: {exc}") from exc

    inferred_text, signals = infer_item_from_image_upload(
        filename=file.filename or "upload.jpg",
        content_bytes=content,
        hint_text=hint_text,
    )

    try:
        result = triage_item(
            TriageRequest(
                municipality_id=municipality_id,
                item_text=inferred_text,
                condition=condition,
                custom_rulebook=custom_rb,
                record_to_ledger=record_to_ledger,
            ),
            engine_mode="visual_metadata_hybrid_v1",
            extra_signals=signals,
        )
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if record_to_ledger:
        ledger.record(result)
    return result


@app.get("/api/analytics", response_model=AnalyticsSummary)
def get_analytics(
    municipality_id: str = Query("all", description="Municipality ID or 'all'"),
) -> AnalyticsSummary:
    return ledger.summarize(municipality_id)


@app.get("/api/analytics/export.csv")
def export_analytics_csv(
    municipality_id: str = Query("all", description="Municipality ID or 'all'"),
) -> PlainTextResponse:
    csv_body = ledger.export_csv(municipality_id)
    filename = f"binsight-audit-{municipality_id or 'all'}.csv"
    return PlainTextResponse(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/analytics/export.json")
def export_analytics_json(
    municipality_id: str = Query("all", description="Municipality ID or 'all'"),
) -> JSONResponse:
    payload = ledger.export_json_payload(municipality_id)
    filename = f"binsight-audit-{municipality_id or 'all'}.json"
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/municipalities/{municipality_id}", response_model=MunicipalityRulebook)
def get_municipality_detail(municipality_id: str) -> MunicipalityRulebook:
    try:
        return resolve_municipality(municipality_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# Mount static directories explicitly before SPA fallback
if MEDIA_DIR.exists():
    app.mount("/media", StaticFiles(directory=str(MEDIA_DIR)), name="media")

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend bundle not found.")
    return FileResponse(str(index_path))
