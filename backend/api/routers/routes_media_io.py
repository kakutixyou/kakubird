from __future__ import annotations

from fastapi import APIRouter

from .media_io.poster import router as poster_router
from .media_io.project_download import router as project_download_router
from .media_io.share import router as share_router

router = APIRouter(tags=["Media IO Hub"])
router.include_router(poster_router)
router.include_router(project_download_router)
router.include_router(share_router)