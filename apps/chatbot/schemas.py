import uuid

from pydantic import BaseModel, ConfigDict, field_serializer
from typing import Optional, List, Dict, Any
from uuid import UUID
from datetime import datetime

class AIChat(BaseModel):
    user_message: str

class CallLogsResponse(BaseModel):
    id: uuid.UUID
    thread_message_id: uuid.UUID
    call_status: str
    call_start_time: float
    call_end_time: Optional[float] = None
    call_duration: Optional[int] = None

    @classmethod
    def from_orm(cls, obj):
        return cls(
            id=obj.id,
            thread_message_id=obj.message_id,
            call_status=obj.call_status,
            call_start_time=obj.call_start_time.timestamp(),
            call_end_time=obj.call_end_time.timestamp() if obj.call_end_time else None,
            call_duration=obj.call_duration
        )
        
class MediaRequest(BaseModel):
    file_path: str
    chat_id: UUID  
    uploaded_by: UUID
    uploaded_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class AppointmentRequest(BaseModel):
    appointment_id: UUID


class ThreadMessagesResponse(BaseModel):
    user_id: Optional[UUID] = None
    message: str
    created_at: datetime

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime, _info):
        return value.timestamp()

    model_config = ConfigDict(from_attributes=True)

class AIChatHistoryResponse(BaseModel):
    history: List[ThreadMessagesResponse]
    is_limit_reached: bool
    total_count: int


class ChatHistoryResponse(BaseModel):
    id: uuid.UUID
    thread_id: uuid.UUID
    user_id: uuid.UUID
    doctor_id: uuid.UUID
    user_role: str
    message: Optional[str] = None
    file: Optional[str] = None
    created_at: float
    call_logs: Optional[Dict[str, Any]] = None


    class Config:
        from_attributes = True