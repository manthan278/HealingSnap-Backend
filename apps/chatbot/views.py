import logging
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytz

from pydantic import BaseModel
from urllib.parse import urljoin
from typing import Optional, List
from fastapi import APIRouter, HTTPException, status, Depends, Request, Response
from sqlalchemy.orm import Session

from .chatbot_ai.chatbot_v2 import Chatbot
from ..auth.dependencies import role_required, get_current_user
from ..config import settings
from ..database import get_db
from ..doctors.constants import AI_CHATBOT_ROOM_NAME
from ..doctors.utils import construct_url
from ..models import CallLogs, ThreadMessages, Thread, User, Appointment, DoctorReview
from .schemas import AIChat, AIChatHistoryResponse, ChatHistoryResponse, CallLogsResponse
from .db_operation import ThreadModelUtility
from apps.core.utils.base_utils import get_active_subscription_info, get_doctor_full_name

chatbot_router = APIRouter()
chatbot = Chatbot()

class PaginationParams(BaseModel):
    page: int = 1
    size: int = 10


@chatbot_router.get("/ai-chat/history", response_model=AIChatHistoryResponse)
async def ai_chat_history(
    pagination_params: PaginationParams=Depends(),current_user: User = Depends(role_required("patient")),db: Session = Depends(get_db)
):
    thread_utility = ThreadModelUtility()
    room_name = AI_CHATBOT_ROOM_NAME.format(patient_id=current_user.id)
    thread_messages, total_thread_messages_count = thread_utility.get_thread_messages_by_room(db, room_name, pagination_params)
    subscription_object = get_active_subscription_info(db, current_user=current_user.id)
    if subscription_object.get("is_active") and subscription_object.get("features"):
        if "ai_chat" in subscription_object.get("features"):
            message_limit = False
        else:
            message_limit = thread_utility.check_thread_message_limit(db, room_name)


    else:
        message_limit = thread_utility.check_thread_message_limit(db, room_name)
    response = AIChatHistoryResponse(history=thread_messages, is_limit_reached=message_limit, total_count=total_thread_messages_count)
    return response

@chatbot_router.post("/ask_query")
async def ask_query(chat_body: AIChat,current_user: User = Depends(role_required("patient")),db: Session = Depends(get_db)):
    message = chat_body.user_message
    if message is None:
        raise HTTPException(status_code=400, detail="Query field is required")
    try:
        room_name = AI_CHATBOT_ROOM_NAME.format(patient_id=current_user.id)
        response,_, is_limit_reached = chatbot.ask_query(message, room_name,current_user, db)
        return {"response":response, "is_limit_reached":is_limit_reached}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@chatbot_router.get("/chat-history", status_code=200)
async def get_appointment_history(
        request: Request,
        appointment_id: str,
        tz: str,
        response: Response,
        pagination_params: PaginationParams = Depends(),
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user)

):
    message_data = list()
    offset = (pagination_params.page - 1) * pagination_params.size
    limit = pagination_params.size
    doctor_id = None
    thread = db.query(Thread).filter(Thread.room_name == appointment_id).first()
    appointment = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    try:
        user_timezone = pytz.timezone(tz)
    except Exception:
        user_timezone = pytz.timezone("UTC")

    if appointment:
        local_endDateTime = appointment.appointment_end_date.astimezone(pytz.UTC)
        if local_endDateTime.date() > datetime.now(user_timezone).date():
            chat_days = (local_endDateTime.date() - datetime.now(user_timezone).date()).days
        else:
            chat_days = 0
        if current_user.role == 'doctor':
            user = db.query(User).filter(User.id == appointment.patient.user_id).first()
        else:
            user = db.query(User).filter(User.id == appointment.doctor.user_id).first()
        id = user.doctor_profile.id if user.role == 'doctor' else user.patient_profile.id
        if user.role == 'doctor':
            profile_url = construct_url(
                user.doctor_profile.profile_picture) if user.doctor_profile.profile_picture else ""
            full_name = get_doctor_full_name(user)
        else:
            profile_url = construct_url(
                user.patient_profile.profile_picture) if user.patient_profile.profile_picture else ""
            full_name = user.full_name

        user_obj = {'id': id, 'full_name': full_name, 'profile_picture': profile_url}
    else:
        chat_days = None
        user_obj = {}
    if thread:
        thread_messages_query = db.query(ThreadMessages).filter(ThreadMessages.thread_id == thread.id).order_by(ThreadMessages.created_at.desc())
    else:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return {"error": "No active threads for this appointment", "chat_days": chat_days, "user_obj": user_obj, "appointment_id": appointment_id}
    # Apply pagination
    if thread_messages_query:
        all_messages = thread_messages_query.all()
        unseen_messages = [chat_obj for chat_obj in all_messages if chat_obj.message_sent != True]

        if unseen_messages:
            for message in unseen_messages:
                message.message_sent = True
            db.commit()

        total_count = thread_messages_query.count()
        chat_history = thread_messages_query.offset(offset).limit(limit).all()
        media_base_url = settings.media_base_url

        unseen_messages = [chat_obj for chat_obj in chat_history if chat_obj.message_sent != False]
        if unseen_messages:
            for message in unseen_messages:
                message.message_sent = True
            db.commit()
            for message in unseen_messages:
                db.refresh(message)
        doctor = None
        base_url = f"{media_base_url}uploads/"

        for item in chat_history:
            user = db.query(User).filter(User.id==item.user_id).first()
            if not user:
                continue
            role = "doctor" if user.role == "doctor" else "patient"


            file_url = urljoin(base_url, item.file) if item.file else None
            if item.created_at.tzinfo is None:
                dt = user_timezone.localize(item.created_at)
                local_dateTime = dt.astimezone(user_timezone)
            else:
                local_dateTime = item.created_at.astimezone(user_timezone)

            local_timestamp = local_dateTime.timestamp()

            call_log = db.query(CallLogs).filter(CallLogs.message_id == item.id).first()

            if call_log:
                call_log_data = CallLogsResponse.from_orm(call_log)
                call_logs = call_log_data.model_dump()
            else:
                call_logs = None
            message_data.append({"id":item.id,
                                     "thread_id":item.thread_id,
                                     "user_id":item.user_id,
                                     "doctor_id": appointment.doctor.user_id,
                                     "user_role":role,
                                     "message":item.message,
                                     "file": file_url,
                                     "created_at":local_timestamp, "call_logs": call_logs})

        check_if_review_exists = db.query(DoctorReview).filter(DoctorReview.appointment_id == appointment_id).first()
        return {
            "data": [ChatHistoryResponse(**item).model_dump() for item in message_data],
            "check_if_review_exists": True if check_if_review_exists else False,
            "appointment_id": appointment_id,
            "chat_days": chat_days,
            "user": user_obj,
            "page": pagination_params.page,
            "size": pagination_params.size,
            "total": total_count,
            "total_pages": (total_count + pagination_params.size - 1) // pagination_params.size
        }

    response.status_code = status.HTTP_400_BAD_REQUEST
    return {"error": "No message found for this thread."}

