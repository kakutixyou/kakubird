# api/routes/to_ratings.py  (FastAPI想定。Flask等なら読み替えてください)
from typing import Literal, Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from to_model.memory.rating_store import RatingStore

router = APIRouter(prefix="/api/to")
store = RatingStore()


@router.get("/high-rated")
def high_rated(
    kind: Optional[Literal["pun", "pattern"]] = None,
    source: Literal["auto", "user_like"] = "auto",
    limit: int = Query(20, ge=1, le=100),
):
    return {"items": store.list_high(kind=kind, source=source, limit=limit)}


class LikeBody(BaseModel):
    kind: Literal["pun", "pattern"]
    text: str = Field(min_length=1, max_length=2000)
    pattern_key: Optional[str] = None


@router.post("/ratings/like")
def like(body: LikeBody):
    return store.add(body.kind, body.text, score=1,
                     pattern_key=body.pattern_key, source="user_like")