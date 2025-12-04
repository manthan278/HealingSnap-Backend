import uuid
from datetime import datetime, timezone

import pytz
from marshmallow.utils import timestamp
from sqlalchemy.orm import Session

from apps.doctors.constants import AI_CHATBOT_MESSAGE_LIMIT
from apps.models import Thread, ThreadMessages, CallLogs
from fastapi import HTTPException, status
from typing import List, Optional

# This file contains the utility functions for the database operations corresponding to the Thread and ThreadMessage models.
class ThreadModelUtility:

    def get_thread_messages_by_room(self, db: Session, room_name:str, pagination_params) -> List[ThreadMessages]:
        """
        Fetches the messages of a thread.
        """
        thread_obj = self.get_thread_by_room_name(db, room_name)
        if not thread_obj:
            return [], 0
        thread_messages = db.query(ThreadMessages).filter(ThreadMessages.thread_id == thread_obj.id).order_by(
            ThreadMessages.created_at.desc()
        ).offset((pagination_params.page - 1) * pagination_params.size).limit(pagination_params.size).all()
        total_thread_messages_count = db.query(ThreadMessages).filter(ThreadMessages.thread_id == thread_obj.id).count()
        return thread_messages, total_thread_messages_count

    def check_thread_message_limit(self, db: Session, room_name: uuid.UUID) -> bool:
        """
        Checks if the thread has reached the message limit.
        """
        thread_obj = self.get_thread_by_room_name(db, room_name)
        if thread_obj:
            count = db.query(ThreadMessages).filter(ThreadMessages.thread_id == thread_obj.id, ThreadMessages.user_id==None).count() >= AI_CHATBOT_MESSAGE_LIMIT
        else:
            count = 0
        return count

    @staticmethod
    def check_if_thread_exists(db: Session, thread_id: uuid.UUID) -> bool:
        """
        Checks if a thread exists.
        """
        return db.query(Thread).filter(Thread.id == thread_id).count() > 0

    @staticmethod
    def create_thread(db: Session, room_name: str) -> Thread:
        """
        Creates a new thread.
        """
        new_thread = Thread(
            room_name=room_name
        )
        db.add(new_thread)
        db.commit()
        db.refresh(new_thread)
        return new_thread

    @staticmethod
    def create_thread_message(db: Session, thread_id: uuid.UUID, user_id: uuid.UUID,
                              message: Optional[str] = None, file: Optional[str] = None) -> ThreadMessages:
        """
        Creates a new message in a thread.
        """
        timestamp_utc = datetime.utcnow().replace(tzinfo=pytz.UTC)

        new_thread_message = ThreadMessages(
            thread_id=thread_id,
            user_id=user_id,
            message=message,
            file=file,
            created_at=timestamp_utc
        )
        db.add(new_thread_message)
        db.commit()
        db.refresh(new_thread_message)
        return new_thread_message

    @staticmethod
    def create_call_logs(db: Session, thread_message: ThreadMessages, call_status: Optional[str] = None, user_id: Optional[uuid.UUID] = None, recipient_id: Optional[uuid.UUID] = None, duration: Optional[int] = 0) -> ThreadMessages:
        """
        Creates a new message in a thread.
        """
        new_call_log = CallLogs(
            message_id=thread_message.id,
            call_status=call_status,
            from_user_id=user_id,
            to_user_id=recipient_id,
            call_duration=duration
        )
        db.add(new_call_log)
        db.commit()
        db.refresh(new_call_log)
        return new_call_log

    @staticmethod
    def get_thread_by_id(db: Session, thread_id: uuid.UUID) -> Thread:
        """
        Fetches a thread by its ID.
        """
        thread = db.query(Thread).filter(Thread.id == thread_id).first()
        if not thread:
            return None
        return thread

    @staticmethod
    def get_thread_by_room_name(db: Session, room_name: str) -> Thread:
        """
        Fetches a thread by its ID.
        """
        thread = db.query(Thread).filter(Thread.room_name == room_name).first()
        if not thread:
            return None
        return thread

    @staticmethod
    def get_thread_by_user_id(db: Session, user_id: uuid.UUID) -> Thread:
        """
        Fetches a thread by user ID.
        """
        thread = db.query(Thread).filter(Thread.user_id == user_id).first()
        if not thread:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Thread not found."
            )
        return thread

