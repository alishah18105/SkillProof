from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class StudentCVMetadata(BaseModel):
    """Persisted CV metadata + optional short-lived signed URL."""

    storage_path: str
    filename: str
    uploaded_at: Optional[datetime] = None
    signed_url: Optional[str] = None
    signed_url_expires_in: Optional[int] = None


class StudentCVResponse(BaseModel):
    cv: Optional[StudentCVMetadata] = None


class StudentCVUploadResponse(BaseModel):
    cv: StudentCVMetadata
    message: str


class SignedUrlResponse(BaseModel):
    signed_url: str
    expires_in: int
