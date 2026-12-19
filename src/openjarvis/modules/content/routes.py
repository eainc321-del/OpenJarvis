"""HTTP routes for Content (under ``/v1/personal/content``), active workspace."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.modules.content.service import ContentService
from openjarvis.modules.content.youtube import YouTubeError
from openjarvis.modules.runtime import ModuleRuntime, get_manager

router = APIRouter(tags=["personal"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


def rt_dep(request: Request) -> ModuleRuntime:
    return get_manager(request.app).runtime()


def cs(rt: ModuleRuntime = Depends(rt_dep)) -> ContentService:
    if not rt.on("content"):
        raise HTTPException(409, "Switch the Content module on first (Modules).")
    return rt.content


def _call(fn):
    try:
        return fn()
    except YouTubeError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:  # the AI model failed
        raise HTTPException(502, str(exc)) from exc


@router.get("/content/status")
def status(rt: ModuleRuntime = Depends(rt_dep)) -> dict[str, Any]:
    return {**rt.content.status(), "enabled": rt.on("content")}


class KeyBody(_Body):
    key: str = Field(max_length=80)


@router.put("/content/youtube-key")
def youtube_key(body: KeyBody, c: ContentService = Depends(cs)) -> dict:
    return _call(lambda: c.set_youtube_key(body.key))


class RegionBody(_Body):
    region: str = Field(max_length=2)


@router.put("/content/region")
def region(body: RegionBody, c: ContentService = Depends(cs)) -> dict:
    return _call(lambda: c.set_region(body.region))


class BrandBody(_Body):
    division: Optional[str] = Field(default=None, max_length=20)
    name: Optional[str] = Field(default=None, max_length=80)
    audience: Optional[str] = Field(default=None, max_length=300)
    voice: Optional[str] = Field(default=None, max_length=300)
    avoid: Optional[str] = Field(default=None, max_length=400)
    topics: Optional[list[str]] = Field(default=None, max_length=12)
    platforms: Optional[list[str]] = Field(default=None, max_length=5)
    regulated: Optional[bool] = None


@router.get("/content/brands")
def brands(c: ContentService = Depends(cs)) -> dict:
    return {"brands": c.brands()}


@router.post("/content/brands")
def add_brand(body: BrandBody, c: ContentService = Depends(cs)) -> dict:
    f = body.model_dump(exclude_none=True)
    division = f.pop("division", "other")
    return _call(lambda: c.add_brand(division, **f))


@router.patch("/content/brands/{bid}")
def update_brand(bid: str, body: BrandBody, c: ContentService = Depends(cs)) -> dict:
    f = body.model_dump(exclude_none=True)
    f.pop("division", None)
    return _call(lambda: c.update_brand(bid, **f))


@router.delete("/content/brands/{bid}")
def delete_brand(bid: str, c: ContentService = Depends(cs)) -> dict:
    return {"deleted": _call(lambda: c.delete_brand(bid))}


class VideoBody(_Body):
    brand_id: Optional[str] = Field(default=None, max_length=20)
    platform: Optional[str] = Field(default=None, max_length=20)
    url: Optional[str] = Field(default=None, max_length=500)
    title: Optional[str] = Field(default=None, max_length=300)
    description: Optional[str] = Field(default=None, max_length=2000)
    creator: Optional[str] = Field(default=None, max_length=120)
    views: Optional[str] = Field(default=None, max_length=20)
    likes: Optional[str] = Field(default=None, max_length=20)
    comments: Optional[str] = Field(default=None, max_length=20)
    shares: Optional[str] = Field(default=None, max_length=20)
    followers: Optional[str] = Field(default=None, max_length=20)
    posted: Optional[str] = Field(default=None, max_length=10)
    length_s: Optional[str] = Field(default=None, max_length=8)
    read_at: Optional[str] = Field(default=None, max_length=10)
    notes: Optional[str] = Field(default=None, max_length=4000)


@router.get("/content/videos")
def videos(brand_id: str = "", c: ContentService = Depends(cs)) -> dict:
    return {"videos": c.videos(brand_id)}


@router.post("/content/videos")
def add_video(body: VideoBody, c: ContentService = Depends(cs)) -> dict:
    f = body.model_dump(exclude_none=True)
    bid = f.pop("brand_id", "")
    return _call(lambda: c.add_video(bid, **f))


@router.patch("/content/videos/{vid}")
def update_video(vid: str, body: VideoBody, c: ContentService = Depends(cs)) -> dict:
    return _call(lambda: c.update_video(vid, **body.model_dump(exclude_none=True)))


@router.delete("/content/videos/{vid}")
def delete_video(vid: str, c: ContentService = Depends(cs)) -> dict:
    if not c.delete_video(vid):
        raise HTTPException(404, "No such video.")
    return {"deleted": True}


@router.post("/content/videos/{vid}/analyse")
def analyse(vid: str, c: ContentService = Depends(cs)) -> dict:
    return _call(lambda: c.analyse(vid))


class TrendsBody(_Body):
    brand_id: str = Field(max_length=20)
    query: str = Field(default="", max_length=100)
    days: int = Field(default=30, ge=1, le=365)


@router.post("/content/trends")
def trends(body: TrendsBody, c: ContentService = Depends(cs)) -> dict:
    return _call(lambda: c.trends(body.brand_id, body.query, body.days))


class OwnBody(_Body):
    platform: str = Field(max_length=20)
    csv: str = Field(max_length=5_000_000)


@router.post("/content/own")
def import_own(body: OwnBody, c: ContentService = Depends(cs)) -> dict:
    return _call(lambda: c.import_own(body.csv, body.platform))


@router.get("/content/own")
def own(c: ContentService = Depends(cs)) -> dict:
    return {"platforms": c.own_summary()}


class IdeaBody(_Body):
    brand_id: str = Field(max_length=20)
    title: str = Field(max_length=120)
    notes: str = Field(default="", max_length=2000)
    platform: str = Field(default="", max_length=20)


@router.post("/content/ideas")
def add_idea(body: IdeaBody, c: ContentService = Depends(cs)) -> dict:
    return _call(
        lambda: c.add_idea(body.brand_id, body.title, body.notes, body.platform)
    )


class ScriptBody(_Body):
    brand_id: str = Field(max_length=20)
    idea: str = Field(default="", max_length=600)
    video_id: str = Field(default="", max_length=20)
    platform: str = Field(default="", max_length=20)
    item_id: str = Field(default="", max_length=20)


@router.post("/content/scripts")
def write_script(body: ScriptBody, c: ContentService = Depends(cs)) -> dict:
    return _call(
        lambda: c.write_script(
            body.brand_id, body.idea, body.video_id, body.platform, body.item_id
        )
    )


@router.get("/content/items")
def items(
    brand_id: str = "", status: str = "", c: ContentService = Depends(cs)
) -> dict:
    return {"items": c.items(brand_id, status)}


class ItemBody(_Body):
    title: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=2000)
    platform: Optional[str] = Field(default=None, max_length=20)
    script: Optional[dict[str, Any]] = None
    scheduled: Optional[str] = Field(default=None, max_length=10)
    clear_date: bool = False
    posted_url: Optional[str] = Field(default=None, max_length=500)
    status: Optional[str] = Field(default=None, max_length=20)


@router.patch("/content/items/{iid}")
def update_item(iid: str, body: ItemBody, c: ContentService = Depends(cs)) -> dict:
    f = body.model_dump(exclude_none=True)
    if f.pop("clear_date", False):
        f["scheduled"] = None
    return _call(lambda: c.update_item(iid, **f))


@router.post("/content/items/{iid}/submit")
def submit(iid: str, c: ContentService = Depends(cs)) -> dict:
    return _call(lambda: c.submit(iid))


@router.delete("/content/items/{iid}")
def delete_item(iid: str, c: ContentService = Depends(cs)) -> dict:
    if not c.delete_item(iid):
        raise HTTPException(404, "No such item.")
    return {"deleted": True}


class CheckBody(_Body):
    text: str = Field(max_length=6000)
    brand_id: str = Field(default="", max_length=20)
    ai: bool = False


@router.post("/content/check")
def check(body: CheckBody, c: ContentService = Depends(cs)) -> dict:
    return _call(lambda: c.check_text(body.text, body.brand_id, body.ai))


@router.get("/content/calendar")
def calendar(month: str, c: ContentService = Depends(cs)) -> dict:
    return _call(lambda: c.calendar(month))


class EraseBody(_Body):
    confirm: str = Field(max_length=10)


@router.post("/content/erase")
def erase(body: EraseBody, rt: ModuleRuntime = Depends(rt_dep)) -> dict:
    if body.confirm != "ERASE":
        raise HTTPException(422, "Type ERASE to confirm.")
    rt.content.erase()
    return status(rt)
