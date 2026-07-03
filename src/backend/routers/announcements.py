"""Announcement endpoints for the High School Management System API"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from bson import ObjectId
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from ..database import announcements_collection, teachers_collection

router = APIRouter(
    prefix="/announcements",
    tags=["announcements"]
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    if value is None:
        return None

    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _to_iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _serialize_announcement(announcement: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(announcement["_id"]),
        "message": announcement["message"],
        "starts_at": _to_iso(announcement.get("starts_at")),
        "expires_at": _to_iso(announcement["expires_at"]),
        "created_by": announcement.get("created_by", "unknown"),
        "created_at": _to_iso(announcement.get("created_at")),
        "updated_at": _to_iso(announcement.get("updated_at"))
    }


def _validate_teacher_session(teacher_username: Optional[str]) -> Dict[str, Any]:
    if not teacher_username:
        raise HTTPException(status_code=401, detail="Authentication required for this action")

    teacher = teachers_collection.find_one({"_id": teacher_username})
    if not teacher:
        raise HTTPException(status_code=401, detail="Invalid teacher credentials")

    return teacher


class AnnouncementCreate(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    expires_at: str
    starts_at: Optional[str] = None

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        message = value.strip()
        if not message:
            raise ValueError("Message cannot be empty")
        return message


class AnnouncementUpdate(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    expires_at: str
    starts_at: Optional[str] = None

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        message = value.strip()
        if not message:
            raise ValueError("Message cannot be empty")
        return message


@router.get("", response_model=List[Dict[str, Any]])
@router.get("/", response_model=List[Dict[str, Any]])
def get_announcements(include_expired: bool = False) -> List[Dict[str, Any]]:
    """Get announcements. By default, only active announcements are returned."""
    now = _utc_now()

    query: Dict[str, Any] = {}
    if not include_expired:
        query = {
            "expires_at": {"$gte": now},
            "$or": [
                {"starts_at": None},
                {"starts_at": {"$lte": now}}
            ]
        }

    announcements = announcements_collection.find(query).sort("expires_at", 1)
    return [_serialize_announcement(item) for item in announcements]


@router.post("", response_model=Dict[str, Any])
def create_announcement(payload: AnnouncementCreate, teacher_username: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Create a new announcement. Requires teacher authentication."""
    teacher = _validate_teacher_session(teacher_username)

    try:
        starts_at = _parse_iso_datetime(payload.starts_at)
        expires_at = _parse_iso_datetime(payload.expires_at)
    except ValueError:
        raise HTTPException(status_code=400, detail="Dates must be valid ISO-8601 date/time values")

    if expires_at is None:
        raise HTTPException(status_code=400, detail="Expiration date is required")

    if starts_at and starts_at >= expires_at:
        raise HTTPException(status_code=400, detail="Start date must be before expiration date")

    now = _utc_now()
    announcement = {
        "message": payload.message,
        "starts_at": starts_at,
        "expires_at": expires_at,
        "created_by": teacher["username"],
        "created_at": now,
        "updated_at": now
    }

    result = announcements_collection.insert_one(announcement)
    created = announcements_collection.find_one({"_id": result.inserted_id})
    return _serialize_announcement(created)


@router.put("/{announcement_id}", response_model=Dict[str, Any])
def update_announcement(
    announcement_id: str,
    payload: AnnouncementUpdate,
    teacher_username: Optional[str] = Query(None)
) -> Dict[str, Any]:
    """Update an announcement. Requires teacher authentication."""
    _validate_teacher_session(teacher_username)

    try:
        object_id = ObjectId(announcement_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid announcement id")

    try:
        starts_at = _parse_iso_datetime(payload.starts_at)
        expires_at = _parse_iso_datetime(payload.expires_at)
    except ValueError:
        raise HTTPException(status_code=400, detail="Dates must be valid ISO-8601 date/time values")

    if expires_at is None:
        raise HTTPException(status_code=400, detail="Expiration date is required")

    if starts_at and starts_at >= expires_at:
        raise HTTPException(status_code=400, detail="Start date must be before expiration date")

    result = announcements_collection.update_one(
        {"_id": object_id},
        {
            "$set": {
                "message": payload.message,
                "starts_at": starts_at,
                "expires_at": expires_at,
                "updated_at": _utc_now()
            }
        }
    )

    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Announcement not found")

    updated = announcements_collection.find_one({"_id": object_id})
    return _serialize_announcement(updated)


@router.delete("/{announcement_id}")
def delete_announcement(announcement_id: str, teacher_username: Optional[str] = Query(None)) -> Dict[str, str]:
    """Delete an announcement. Requires teacher authentication."""
    _validate_teacher_session(teacher_username)

    try:
        object_id = ObjectId(announcement_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid announcement id")

    result = announcements_collection.delete_one({"_id": object_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Announcement not found")

    return {"message": "Announcement deleted"}
