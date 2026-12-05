"""
Tracked Repositories API
=========================
Lets SREs point RootTrace at the Git repository behind each service.
Investigations for that service then read commits/diffs from it.
"""

import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.models import User
from app.security.dependencies import get_current_user, require_sre
from app.services import repositories as repos

router = APIRouter()


class RepositoryCreate(BaseModel):
    service: str
    url: Optional[str] = None
    local_path: Optional[str] = None


@router.get("")
async def list_repositories(current_user: User = Depends(get_current_user)):
    return await asyncio.to_thread(repos.list_repositories)


@router.post("", status_code=201)
async def add_repository(data: RepositoryCreate, current_user: User = Depends(require_sre)):
    try:
        # Cloning is blocking I/O — keep it off the event loop
        return await asyncio.to_thread(
            repos.register_repository, data.service, data.url, data.local_path
        )
    except repos.RepositoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{service}/sync")
async def sync_repository(service: str, current_user: User = Depends(require_sre)):
    try:
        return await asyncio.to_thread(repos.sync_repository, service)
    except repos.RepositoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/{service}", status_code=204)
async def delete_repository(service: str, current_user: User = Depends(require_sre)):
    try:
        removed = await asyncio.to_thread(repos.remove_repository, service)
    except repos.RepositoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not removed:
        raise HTTPException(status_code=404, detail="Repository not tracked")
