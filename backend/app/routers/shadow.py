"""Shadow mode endpoints: separate from the main three steps and from the arms race."""

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import EvolutionRun, ShadowRun
from ..services.shadow_mode import run_shadow, shadow_to_dict
from ..services.shadow_report import build_shadow_html, build_shadow_report

router = APIRouter(prefix="/api/shadow", tags=["shadow"])


class ShadowRequest(BaseModel):
    evolution_run_id: int
    stream_seed: Optional[int] = None
    transaction_count: int = Field(1000, ge=100, le=5000)


@router.post("", status_code=status.HTTP_201_CREATED)
def start_shadow(payload: ShadowRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    run = db.query(EvolutionRun).filter(EvolutionRun.id == payload.evolution_run_id).first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evolution run not found")
    if run.verdict == "analyzed" or not run.candidate_config_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No verified new rules: finish step 2 before the shadow run",
        )
    shadow = run_shadow(db, run, stream_seed=payload.stream_seed, transaction_count=payload.transaction_count)
    return shadow_to_dict(shadow)


@router.get("")
def list_shadow(evolution_run_id: Optional[int] = None, db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    q = db.query(ShadowRun)
    if evolution_run_id is not None:
        q = q.filter(ShadowRun.evolution_run_id == evolution_run_id)
    return [shadow_to_dict(r, include_decisions=False) for r in q.order_by(ShadowRun.id.desc()).all()]


@router.get("/{shadow_id}")
def get_shadow(shadow_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    run = db.query(ShadowRun).filter(ShadowRun.id == shadow_id).first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shadow run not found")
    return shadow_to_dict(run)


@router.get("/{shadow_id}/export")
def export_shadow(
    shadow_id: int,
    format: str = Query(default="html", pattern="^(json|html)$"),
    lang: str = Query(default="ru", pattern="^(ru|kk|en)$"),
    db: Session = Depends(get_db),
):
    run = db.query(ShadowRun).filter(ShadowRun.id == shadow_id).first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shadow run not found")
    if format == "html":
        return Response(content=build_shadow_html(run, lang), media_type="text/html; charset=utf-8")
    return Response(
        content=json.dumps(build_shadow_report(run, lang), indent=2, ensure_ascii=False),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="vigilia_shadow_{shadow_id}.json"'},
    )
