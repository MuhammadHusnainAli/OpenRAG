"""Test questions of an agent and evaluations over them. For the agent's owner."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.agents import (
    EvalCaseOut,
    EvalCaseRequest,
    EvalRunDetailOut,
    EvalRunOut,
    StartEvalRequest,
)
from app.core.db import DB
from app.core.deps import current_user
from app.data.models import Agent, User
from app.services import agent_service, eval_service

router = APIRouter(prefix="/api/agents/{agent_id}/evals", tags=["evaluations"])


async def _own(agent_id: str, user: User = Depends(current_user), db: AsyncSession = DB) -> Agent:
    return await agent_service.get_owned_or_404(db, agent_id, user)


@router.get("/cases", response_model=list[EvalCaseOut])
async def list_cases(agent: Agent = Depends(_own), db: AsyncSession = DB):
    return await eval_service.list_cases(db, agent)


@router.post("/cases", response_model=EvalCaseOut, status_code=status.HTTP_201_CREATED)
async def add_case(body: EvalCaseRequest, agent: Agent = Depends(_own), db: AsyncSession = DB):
    return await eval_service.add_case(db, agent, body.question, body.expected)


@router.put("/cases/{case_id}", response_model=EvalCaseOut)
async def change_case(
    case_id: uuid.UUID, body: EvalCaseRequest, agent: Agent = Depends(_own), db: AsyncSession = DB
):
    return await eval_service.change_case(db, agent, case_id, body.question, body.expected)


@router.delete("/cases/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_case(case_id: uuid.UUID, agent: Agent = Depends(_own), db: AsyncSession = DB):
    await eval_service.delete_case(db, agent, case_id)


@router.get("/runs", response_model=list[EvalRunOut])
async def list_runs(agent: Agent = Depends(_own), db: AsyncSession = DB):
    return await eval_service.list_runs(db, agent)


@router.post("/runs", response_model=EvalRunDetailOut, status_code=status.HTTP_202_ACCEPTED)
async def start_run(
    body: StartEvalRequest,
    agent: Agent = Depends(_own),
    user: User = Depends(current_user),
    db: AsyncSession = DB,
):
    """Asks every question in the background. The answers count towards your usage."""
    version = await agent_service.get_version_or_404(db, agent, str(body.version_id))
    run = await eval_service.start(db, agent, version, user, safety=body.safety)
    return await eval_service.get_run(db, agent, run.id)


@router.get("/runs/{run_id}", response_model=EvalRunDetailOut)
async def get_run(run_id: uuid.UUID, agent: Agent = Depends(_own), db: AsyncSession = DB):
    return await eval_service.get_run(db, agent, run_id)
