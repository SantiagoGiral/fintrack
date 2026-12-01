"""Endpoints del Asistente Financiero Inteligente conectado a datos reales del usuario."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from fintrack.ai_assistant.assistant import SUGGESTED_QUESTIONS, FinancialAssistantService
from fintrack.api.dependencies import require_permission
from fintrack.api.schemas import AssistantAskRequest
from fintrack.database import get_db
from fintrack.models import User

router = APIRouter(prefix="/assistant", tags=["Asistente Financiero IA"])


@router.get("/suggestions")
def get_suggestions(_: User = Depends(require_permission("assistant:ask"))) -> dict:
    return {"suggestions": SUGGESTED_QUESTIONS}


@router.post("/ask")
def ask_assistant(
    payload: AssistantAskRequest,
    user: User = Depends(require_permission("assistant:ask")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return FinancialAssistantService(db).answer_question(user, payload.question)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
