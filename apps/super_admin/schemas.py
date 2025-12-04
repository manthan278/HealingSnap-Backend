
import ast
import json
from pydantic import BaseModel, EmailStr, HttpUrl, constr, Field, field_validator, model_validator, ConfigDict
from uuid import UUID, uuid4
from datetime import datetime
from enum import Enum
from fastapi import UploadFile,File,Depends
from apps.database import get_db
from sqlalchemy.orm import Session
from typing import List, Optional

class BannerLocation(str, Enum):
    header = "header"
    footer = "footer"

class BannerBase(BaseModel):
    banner_id: UUID = uuid4()
    order: int
    location: BannerLocation
    display_screen: str | None = None
    is_active: bool = True
    external_link: str | None = None
    internal_link: str | None = None

    
    @model_validator(mode="before")
    def validate_links(cls, values):
        data = json.loads(values)

        return data


class BannerCreateBase(BaseModel):
    order: int
    location: BannerLocation
    display_screen: str | None = None
    is_active: bool = True
    external_link: str | None = None
    internal_link: str | None = None

    @model_validator(mode="before")
    def validate_links(cls, values):
        data = json.loads(values)

        return data


class BannerResponse(BannerBase):
    id: UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BannerListingResponse(BaseModel):
    id: UUID
    file: str = Field(..., description="File URL or path of the banner")
    order: int
    location: str  # e.g., "header" or "footer"
    is_active: bool
    external_link: Optional[str] = None
    internal_link: Optional[UUID] = None
    created_at: float = Field(..., description="Creation time as Unix timestamp")

    model_config = ConfigDict(from_attributes=True)

class BannerListResponse(BaseModel):
    total: int
    page: int
    per_page: int
    banners: List[BannerListingResponse]

class UserCreateUpdateSchema(BaseModel):
    full_name: str
    email: str
    mobile_number: str
    country_code: str
    password: str
    role: str
    is_active: str