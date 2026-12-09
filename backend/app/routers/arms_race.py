"""Arms race (co-evolution) endpoints: separate from the main three-step flow."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import ArmsRace, EvolutionRun
from ..services.arms_race import DEFAULT_BUDGET, DEFAULT_ROUNDS, race_to_dict, run_arms_race

router = APIRouter(prefix="/api/arms-race", tags=["arms-race"])


class ArmsRaceRequest(BaseModel):
    evolution_run_id: int
    rounds: int = Field(DEFAULT_ROUNDS, ge=1, le=8)
    budget: int = Field(DEFAULT_BUDGET, ge=5, le=200)
    seed: Optional[int] = None


@router.post("", status_code=status.HTTP_201_CREATED)
def start_arms_race(payload: ArmsRaceRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    run = db.query(EvolutionRun).filter(EvolutionRun.id == payload.evolution_run_id).first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evolution run not found")
    if run.verdict == "analyzed" or not run.final_candidate_experiment_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The fix has not been verified yet: finish step 2 before the arms race",
        )
    race = run_arms_race(db, run, rounds=payload.rounds, budget=payload.budget, seed=payload.seed)
    return race_to_dict(race)


@router.get("")
def list_arms_races(evolution_run_id: Optional[int] = None, db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    q = db.query(ArmsRace)
    if evolution_run_id is not None:
        q = q.filter(ArmsRace.evolution_run_id == evolution_run_id)
    return [race_to_dict(r, include_rounds=False) for r in q.order_by(ArmsRace.id.desc()).all()]


@router.get("/{race_id}")
def get_arms_race(race_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    race = db.query(ArmsRace).filter(ArmsRace.id == race_id).first()
    if not race:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arms race not found")
    return race_to_dict(race)
