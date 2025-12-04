from datetime import datetime
from typing import Optional, List, Dict
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_serializer


class ProfileSchema(BaseModel):
    wallet_balance: float
    subscription: Optional[dict]
    cancelled_appointments: Optional[list]
    is_login: Optional[bool]
    hit_logout: Optional[bool]

    model_config = ConfigDict(from_attributes=True)


class NotificationSchema(BaseModel):
    id: int
    from_user_id: UUID
    target_id: Optional[UUID]
    target_type: Optional[str]
    title: str
    message: str
    status: Optional[str]
    created_at: datetime
    appointment_details: Optional[Dict] = None

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime) -> float:
        return value.timestamp()

    class Config:
        from_attributes = True


class NotificationResponseSchema(BaseModel):
    results: List[NotificationSchema]
    total: int
    limit: int
    offset: int

    model_config = ConfigDict(from_attributes=True)
