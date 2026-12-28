"""Administration of one's own company, plus counts per company for the operator."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.library import (
    AgentQualityOut,
    CompanyLimitsRequest,
    CompanyOut,
    CorrectionRequest,
    FeedbackItemOut,
    FilterQuery,
    GuardrailEventOut,
    InviteCreatedOut,
    InviteOut,
    InviteRequest,
    LibraryDocumentOut,
    MemberOut,
    OverviewOut,
    PortalOut,
    SettingsOut,
    TotalsOut,
    UpdateMemberRequest,
    UpdateSettingsRequest,
    UsageReportOut,
)
from app.config import get_settings
from app.core.db import DB
from app.core.deps import (
    company_admin,
    current_user,
    interactive_admin,
    interactive_operator,
    server_operator,
)
from app.data.catalog import GroupBy
from app.data.repositories import feedback as feedback_repo
from app.data.repositories import tenants as tenant_repo
from app.services import admin_service, budget, eval_service, feedback_service, tenant_service

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/portal", response_model=PortalOut)
async def portal(_user=Depends(current_user)):
    return PortalOut(
        app_url=get_settings().cors_origins[0], default_limits=budget.default_limits()
    )


@router.get("/overview", response_model=OverviewOut)
async def overview(admin=Depends(company_admin), db: AsyncSession = DB):
    return await admin_service.overview(db, admin)


@router.get("/documents/stats", response_model=list[TotalsOut])
async def document_stats(
    flt: FilterQuery,
    group_by: GroupBy | None = None,
    admin=Depends(company_admin),
    db: AsyncSession = DB,
):
    """Exact totals for any filter, e.g. PDFs uploaded in December, per person."""
    return await admin_service.document_stats(db, admin, flt, group_by)


#  people
@router.get("/members", response_model=list[MemberOut])
async def members(_admin=Depends(company_admin), db: AsyncSession = DB):
    return await tenant_repo.list_members(db)


@router.patch("/members/{user_id}", response_model=MemberOut)
async def update_member(
    user_id: uuid.UUID,
    body: UpdateMemberRequest,
    _admin=Depends(interactive_admin),
    db: AsyncSession = DB,
):
    return await tenant_service.update_member(
        db, user_id, role=body.role, is_active=body.is_active
    )


@router.get("/usage", response_model=UsageReportOut)
async def usage(admin=Depends(company_admin), db: AsyncSession = DB):
    """Tokens per person in the last 5 hours, 24 hours and 7 days."""
    return {
        "limits": await budget.company_limits(db, admin.tenant_id),
        "members": await budget.usage_by_member(db),
    }


@router.get("/invites", response_model=list[InviteOut])
async def invites(_admin=Depends(company_admin), db: AsyncSession = DB):
    return await tenant_repo.list_invites(db)


@router.post("/invites", response_model=InviteCreatedOut, status_code=status.HTTP_201_CREATED)
async def invite(body: InviteRequest, admin=Depends(interactive_admin), db: AsyncSession = DB):
    row, link = await tenant_service.invite(db, admin, email=body.email.lower(), role=body.role)
    return InviteCreatedOut(**InviteOut.model_validate(row).model_dump(), link=link)


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invite(
    invite_id: uuid.UUID, _admin=Depends(interactive_admin), db: AsyncSession = DB
):
    await tenant_service.revoke_invite(db, invite_id)


#  settings
@router.get("/settings", response_model=SettingsOut)
async def settings(admin=Depends(company_admin), db: AsyncSession = DB):
    return await tenant_repo.get(db, admin.tenant_id)


@router.patch("/settings", response_model=SettingsOut)
async def update_settings(
    body: UpdateSettingsRequest, admin=Depends(interactive_admin), db: AsyncSession = DB
):
    return await tenant_service.update_settings(
        db, admin.tenant_id, body.model_dump(exclude_none=True)
    )


#  quality
@router.get("/feedback", response_model=list[FeedbackItemOut])
async def feedback(
    rating: Literal["1", "-1"] | None = None,
    open_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin=Depends(company_admin),
    db: AsyncSession = DB,
):
    rows = await feedback_repo.list_recent(
        db, rating=int(rating) if rating else None, open_only=open_only, limit=limit, offset=offset
    )
    return [
        FeedbackItemOut(
            id=row.MessageFeedback.id,
            rating=row.MessageFeedback.rating,
            comment=row.MessageFeedback.comment,
            user=row.email,
            question=row.question,
            answer=row.Message.content,
            from_agent=row.agent_id is not None,
            correction_id=row.MessageFeedback.correction_id,
            created_at=row.MessageFeedback.created_at,
        )
        for row in rows
    ]


@router.put("/feedback/{feedback_id}/correction", response_model=LibraryDocumentOut)
async def correct(
    feedback_id: uuid.UUID,
    body: CorrectionRequest,
    admin=Depends(company_admin),
    db: AsyncSession = DB,
):
    """Store the right answer in the library. Correcting again replaces it."""
    return await feedback_service.correct(db, admin, feedback_id, body.answer)


@router.get("/guardrails", response_model=list[GuardrailEventOut])
async def guardrails(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin=Depends(company_admin),
    db: AsyncSession = DB,
):
    return await admin_service.guardrail_events(db, limit, offset)


@router.get("/agents", response_model=list[AgentQualityOut])
async def agents(_admin=Depends(company_admin), db: AsyncSession = DB):
    """Every agent in the company and how its latest evaluation went."""
    return await eval_service.agents_overview(db)


#  the server
@router.get("/companies", response_model=list[CompanyOut])
async def companies(_operator=Depends(server_operator), db: AsyncSession = DB):
    return await admin_service.companies(db)


@router.patch("/companies/{company_id}/limits", status_code=status.HTTP_204_NO_CONTENT)
async def set_limits(
    company_id: uuid.UUID, body: CompanyLimitsRequest, _operator=Depends(interactive_operator)
):
    await admin_service.set_company_limits(company_id, body.model_dump(exclude_unset=True))
