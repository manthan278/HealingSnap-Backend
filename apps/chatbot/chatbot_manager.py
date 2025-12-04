import asyncio
import json
import time
from datetime import datetime, timedelta
from typing import Dict, Optional
from fastapi.websockets import WebSocket
from sqlalchemy.orm import Session

from apps.models import SupportChatRequest, PatientProfile, User, Thread
from ..core.utils.datetime_utils import convert_to_indian_timezone

from ..doctors.utils import construct_url


class ConnectionManager:
    def __init__(self):
        self.active_connections = {}
    async def connect(self, user_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[user_id] = websocket  # Add a unique WebSocket connection per user

    def disconnect(self, user_id: str):
        self.active_connections.pop(user_id, None)

    async def broadcast(self, message: str, recipient_id: str):
        if recipient_id in self.active_connections:
            try:
                await self.active_connections[recipient_id].send_text(message)
                return True
            except Exception as e:
                print(f"Error sending message to {recipient_id}: {e}")
                return False
        else:
            print(f"Recipient {recipient_id} is not connected")
            return False


class CallManager:
    def __init__(self):
        self.active_users = {}

        self.pending_calls = {}
        self.ongoing_calls = {}
        self.user_appointments = {}

        # pending offers and pending ice candidates
        self.pending_ice_candidates = {}
        self.pending_offers = {}

        self.call_negotiation_locks = set()

    def is_user_busy(self, user_id: str):
        return (
                user_id in self.call_negotiation_locks or
                user_id in self.pending_calls or
                user_id in self.ongoing_calls
        )

    def lock_users_for_negotiation(self, caller_id: str, callee_id: str):
        self.call_negotiation_locks.add(caller_id)
        self.call_negotiation_locks.add(callee_id)

    def unlock_users_from_negotiation(self, caller_id: str, callee_id: str):
        self.call_negotiation_locks.discard(caller_id)
        self.call_negotiation_locks.discard(callee_id)

    async def connect(self, user_id: str, websocket: WebSocket):
        print(self.active_users, "============Establishing-connection===============")
        if user_id in self.active_users:
            self.active_users.pop(user_id, None)
            time.sleep(0.5)
        await websocket.accept()
        self.active_users[user_id] = websocket

    async def disconnect(self, user_id: str):
        self.active_users.pop(user_id, None)
        self.pending_calls.pop(user_id, None)
        self.user_appointments.pop(user_id, None)
        if user_id in self.ongoing_calls:
            partner_id = self.ongoing_calls.pop(user_id, None)
            if partner_id in self.ongoing_calls:
                self.ongoing_calls.pop(partner_id, None)
                self.user_appointments.pop(partner_id, None)
        print(self.ongoing_calls, "after disconnect", self.pending_calls)
    async def send(self, recipient_id: str, message: str):
        """ Sends a message to a connected recipient """
        if recipient_id in self.active_users:
            try:
                await self.active_users[recipient_id].send_text(message)
                return True
            except Exception as e:
                print(f"Error sending message to {recipient_id}: {e}")
                return False
        else:
            print(f"Recipient {recipient_id} is not connected")
            return False


class SupportChatManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.support_members: Dict[str, WebSocket] = {}
        self.pending_requests: Dict[str, asyncio.Task] = {}
        self.active_timers: Dict[str, asyncio.Task] = {}
        self.db = None


    async def connect(self, user_id: str, websocket: WebSocket, role: str, full_name: str, new_request: Optional[bool], timeout: Optional[int], db: Session):
        if not self.db:
            self.db = db
        await websocket.accept()
        self.active_connections[user_id] = websocket
        pending_chats = db.query(SupportChatRequest).filter(
            SupportChatRequest.support_id == user_id,
            SupportChatRequest.accepted == True,
            SupportChatRequest.chat_completed == False
        ).all()
        for chat in pending_chats:
            patient = self.db.query(User).filter(User.id == chat.patient_id).first()

            support = self.db.query(User).filter(User.id == chat.support_id).first()
            thread = db.query(Thread).filter(Thread.room_name == f"{chat.patient_id}-{chat.support_id}",
                                             Thread.support_chat_completed == False).first()
            if thread:
                thread_id = str(thread.id)
            else:
                thread_id = None
            await websocket.send_text(json.dumps({"type": "room_created", "patient_id": str(chat.patient_id),"thread_id": thread_id, "user": {"full_name": patient.full_name,
                                    "profile_url": construct_url(patient.patient_profile.profile_picture), "member": support.full_name.capitalize(),
                                                                                                                       "thread_date_time": convert_to_indian_timezone(datetime.utcnow())}}))
            await asyncio.sleep(0)
            await self.handle_chat(str(support.id), str(chat.patient_id),
                                                   f"{support.full_name if support.full_name else 'Support'} has joined the chat.", None, role, "chat-started")
            await asyncio.sleep(0)

        if not role == "patient":
            self.support_members[user_id] = websocket
            await self.check_pending_requests(websocket, role, full_name, timeout, user_id)

        else:
            if new_request:
                await self.notify_support_members(user_id, role, full_name, timeout, db)

    def disconnect(self, user_id: str):
        self.active_connections.pop(user_id, None)
        self.support_members.pop(user_id, None)

    async def notify_support_members(self, patient_id: str, role: str, full_name: str, timeout: Optional[int], db):
        for user_id, support_websocket in self.support_members.items():
            # check if user is already on a chat, then continue the loop
            ongoing_chat = await self.ongoing_support_chat(user_id)
            if ongoing_chat:
                continue
            chat_request = SupportChatRequest(patient_id=patient_id, support_id=user_id)
            db.add(chat_request)
            db.commit()
            patient = self.db.query(User).filter(User.id == patient_id).first()
            notification = {
                "type": "new_patient",
                "patient_id": patient_id,
                "message": f"{role.capitalize()} {full_name} is requesting to chat",
                "user": {"full_name": patient.full_name,
                                    "profile_url": construct_url(patient.patient_profile.profile_picture)},
                "remaining_time": timeout

            }
            await support_websocket.send_text(json.dumps(notification))

    async def check_pending_requests(self, websocket: WebSocket, role: str, full_name: str, timeout: Optional[int], user_id):
        # check if the current user is on any ongoing chat then do not send him any requests
        ongoing_chat = await self.ongoing_support_chat(user_id)
        if ongoing_chat:
            return
        pending_requests = self.db.query(SupportChatRequest).filter(
            SupportChatRequest.accepted == False,
            SupportChatRequest.chat_completed == False,
            SupportChatRequest.created_at >= datetime.utcnow() - timedelta(minutes=10),
            SupportChatRequest.support_id == user_id
        ).all()
        for request in pending_requests:
            patient = self.db.query(User).filter(User.id == request.patient_id).first()
            notification = {
                "type": "new_patient",
                "patient_id": str(request.patient_id),
                "message": f"{patient.role.capitalize()} {patient.full_name.capitalize()} is requesting to chat",
                "user": {"full_name": patient.full_name, "profile_url": construct_url(patient.patient_profile.profile_picture)},
                "remaining_time": timeout
            }
            await websocket.send_text(json.dumps(notification))


    async def ongoing_support_chat(self, user_id):
        ongoing_chat =  self.db.query(SupportChatRequest).filter(SupportChatRequest.accepted == True,
                                                                 SupportChatRequest.chat_completed == False,
                                                                 SupportChatRequest.support_id == user_id).first()

        if ongoing_chat:
            return ongoing_chat
        return None

    async def notify_patient_no_support(self, patient_id: str):
        patient_websocket = self.active_connections.get(patient_id)
        if patient_websocket:
            await patient_websocket.send_text(json.dumps({
                "type": "no_support_available",
                "message": "Currently, no agents are available for chat. Please try again later."
            }))

    async def handle_chat(self, sender_id: int, receiver_id: int, message: Optional[str], file_name: Optional[str], role: Optional[str], type="message"):
        if receiver_id in self.active_connections:
            await self.active_connections[receiver_id].send_text(json.dumps({
                "role": role,
                "type": type,
                "sender_id": sender_id,
                "message": message,
                "file": file_name,
                "timestamp": datetime.utcnow().timestamp()
            }))
            return True
        return False
