import asyncio
import base64
import json
import os
import re
import traceback
import uuid

from datetime import datetime, time, timedelta
from typing import Optional
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import pytz
from fastapi import Depends
from fastapi.routing import  APIRouter
from starlette.websockets import WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from .chatbot_manager import ConnectionManager, CallManager,SupportChatManager
from .db_operation import ThreadModelUtility
from ..auth.token import decode_access_token
from ..config import settings
from ..constants import MAX_FILE_SIZE_SOCKET, ACTIVE_TASKS
from ..core.utils.base_utils import send_calling_notification, websocket_auth, admin_websocket_auth
from ..core.utils.datetime_utils import minutes_to_hhmm
from ..core.utils.streaming import send_updates
from ..database import get_db
from ..doctors.utils import construct_url
from ..models import Appointment, Thread, ThreadMessages, PatientProfile, DoctorProfile, CallLogs, User, \
    SupportChatRequest, DoctorReview
from ..services.notification_db import NotificationService

websocket_router = APIRouter()
UPLOAD_FOLDER = 'uploads/'

# Initialize websocket managers

call_manager = CallManager()
manager = ConnectionManager()
support_chat_manager = SupportChatManager()


@websocket_router.websocket("/chat-doctor/{appointment_id}")
async def chat_with_doctor(websocket: WebSocket, appointment_id: str, token:str, db: Session = Depends(get_db)
):

    media_base_url = settings.media_base_url
    scope = websocket.scope
    authorization = token
    if not appointment_id or not authorization:
        await websocket.close()
        return
    payload = decode_access_token(authorization)

    # Fetch the appointment
    appointment = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appointment:
        print("Could not find appointment with ID:", appointment_id)
        await websocket.close()
        return
    file_url = None
    room_name = appointment_id
    try:
        # Fetch or create chat history
        thread = db.query(Thread).filter(Thread.room_name == room_name).one_or_none()
        if not thread:
            thread = Thread(
                room_name=room_name,
                created_at=datetime.utcnow(),
            )

            db.add(thread)
            db.commit()
            db.refresh(thread)

    except Exception as e:
        print("Error while fetching or creating chat history:", str(e))
        await websocket.close()
        return

    # Register the WebSocket connection
    if str(appointment.patient.user_id) == payload.get('sub'):
        user_id = str(appointment.patient.user_id)
    else:
        user_id = str(appointment.doctor.user_id)
    await manager.connect(user_id, websocket)

    role = payload.get('role')

    try:
        while True:
            data = await websocket.receive_text()
            data = json.loads(data)
            file_data = data.get("file")
            timestamp_str = data.get("timestamp")
            file_name = None
            # Convert the timestamp into UTC
            if timestamp_str:
                timestamp = datetime.fromisoformat(timestamp_str)

                timestamp_utc = timestamp.astimezone(pytz.UTC)
            else:
                timestamp_utc = datetime.utcnow().replace(tzinfo=pytz.UTC)

            # Processing of file if uploaded
            if file_data:
                match = re.match(r"^data:(?P<type>.*?);base64,(?P<file_data>.*)$", file_data)
                if match:

                    mime_type = match.group("type")
                    extension = mime_type.split('/')[1]

                    file_name = f"thread_{thread.id}_{str(uuid.uuid4())}.{extension}"
                    file_content = base64.b64decode(match.group("file_data"))
                else:
                    file_name = f"thread_{thread.id}_{str(uuid.uuid4())}.bin"
                    file_content = base64.b64decode(file_data)

                if len(file_content) > MAX_FILE_SIZE_SOCKET:
                    raise ValueError("File size exceeds 1MB limit.")

                # Save the file
                file_path = os.path.join(UPLOAD_FOLDER, file_name)
                with open(file_path, "wb") as f:
                    f.write(file_content)

                file_url = urljoin(media_base_url, f"uploads/{file_name}")

            new_message = ThreadMessages(
                thread_id=thread.id,
                user_id=user_id,
                message=data.get("message"),
                created_at=timestamp_utc,
                file=file_name,
            )
            db.add(new_message)
            db.commit()
            db.refresh(new_message)

            message = {
                "role": role,
                "message": data.get("message"),
                "timestamp": timestamp_str,
                "message_id":str(new_message.id),
                "file": file_url if file_url else None
            }

            # Determine the recipient
            recipient_id = str(appointment.doctor.user_id) if role == "patient" else str(appointment.patient.user_id)

            # Send the message to the recipient
            message_sent = await manager.broadcast(json.dumps(message), recipient_id)
            new_message.message_sent=message_sent
            new_message.target_user_id = recipient_id
            db.commit()



    except WebSocketDisconnect:
        # Remove the user from connections
        manager.disconnect(user_id)


@websocket_router.websocket("/voice-video-socket")
async def call_doctor(websocket: WebSocket,token: str, device_id: str, timezone: str, db: Session = Depends(get_db)):
    print(call_manager.active_users)
    thread_util = ThreadModelUtility()
    user_id = None
    is_video = None
    duration = 0
    try:
        payload = decode_access_token(token)
        user_id = payload.get('sub')
        role = payload.get('role')

        if not user_id:
            await websocket.close()
            return
        user_timezone = ZoneInfo(timezone)
        await call_manager.connect(user_id, websocket)
        if role == "patient":
            user_profile = db.query(PatientProfile).filter(PatientProfile.user_id == uuid.UUID(user_id)).one_or_none()
        else:
            user_profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == uuid.UUID(user_id)).one_or_none()
        if user_profile:
            user_data = {"full_name": user_profile.user.full_name, "profile_picture": construct_url(user_profile.profile_picture)}
        else:
            user_data = {}
        if user_id in call_manager.pending_ice_candidates and user_id in call_manager.pending_offers:
            ice_candidates = call_manager.pending_ice_candidates.get(user_id)
            print(ice_candidates, "=====")
            offer = call_manager.pending_offers.get(user_id)
            for ice_candidate in ice_candidates:
                await call_manager.send(user_id, json.dumps(ice_candidate))
                await asyncio.sleep(0)
            await call_manager.send(user_id, json.dumps(offer))
            await asyncio.sleep(0)

            if user_id in call_manager.pending_ice_candidates:
                del call_manager.pending_ice_candidates[user_id]
            if user_id in call_manager.pending_offers:
                del call_manager.pending_offers[user_id]

        recipient_id = None
        while True:
            try:
                data = await websocket.receive_text()
                data = json.loads(data)
                authentication = websocket_auth(user_id, role, device_id, db)
                if not authentication:
                    continue
                webRtc_data = data.get('webRtcData')
                message_type = data.get("type")
                is_video = data.get('isVideo')
                appointment_id = data.get("appointmentId")
                call_time = data.get("duration")

                if appointment_id:
                    call_manager.user_appointments[user_id] = appointment_id
                    appointment = db.query(Appointment).get(uuid.UUID(appointment_id))
                    if not appointment:
                        await websocket.close()
                        return
                    from_time_hhmm = minutes_to_hhmm(appointment.from_time)
                    to_time_hhmm = minutes_to_hhmm(appointment.to_time)

                    if to_time_hhmm == "00:00":
                        to_time_hhmm = "23:59"

                    # Combine appointment date and times for comparison
                    appointment_start_time = datetime.combine(appointment.appointment_date,
                                                              time(*map(int, from_time_hhmm.split(":"))))
                    appointment_end_time = datetime.combine(appointment.appointment_date,
                                                            time(*map(int, to_time_hhmm.split(":"))))

                    appointment_start_time = appointment_start_time.astimezone(user_timezone)
                    appointment_end_time = appointment_end_time.astimezone(user_timezone)
                    thread = db.query(Thread).filter(Thread.room_name == appointment_id).one_or_none()
                    if not thread:
                        thread = thread_util.create_thread(db, room_name=appointment_id)


                if message_type == "offer":
                    if appointment:
                        recipient_id = str(appointment.doctor.user_id) if role == "patient" else str(appointment.patient.user_id)
                    else:
                        recipient_id = None

                    if recipient_id:
                        call_manager.user_appointments[recipient_id] = appointment_id
                        if call_manager.is_user_busy(recipient_id):
                            await call_manager.send(user_id, json.dumps({
                                "type": "busy",
                                "message": "User is already on a call or in negotiation",
                                "isVideo": is_video
                            }))
                            await asyncio.sleep(0)
                            continue

                        call_manager.pending_calls[user_id] = recipient_id
                        call_manager.lock_users_for_negotiation(user_id, recipient_id)

                        offer_message = {
                            "type": "offer",
                            "caller_id": user_id,
                            "webRtcData": webRtc_data,
                            "user_data": user_data,
                            "isVideo": is_video,
                            "appointment_data": {'appointment_start_time': appointment_start_time.timestamp(),
                                            'appointment_end_time': appointment_end_time.timestamp(),
                                            'appointmentId': appointment_id}
                        }
                        offer_sent = await call_manager.send(recipient_id, json.dumps(offer_message))
                        await asyncio.sleep(0)
                        # sent notification to other user that he is calling you
                        send_calling_notification(user_id, recipient_id, db)
                        if not offer_sent:
                            call_manager.pending_offers[recipient_id] = offer_message

                elif  message_type== "answer":
                    caller_id = next((k for k, v in call_manager.pending_calls.items() if v == user_id), None)
                    if caller_id:
                        recipient_id = call_manager.pending_calls.pop(caller_id, None)
                        if recipient_id:
                            call_manager.ongoing_calls[caller_id] = recipient_id
                            call_manager.ongoing_calls[recipient_id] = caller_id



                        answer_message = {
                            "type": "answer",
                            "webRtcData": webRtc_data if webRtc_data else {},
                            "user_data": user_data,
                            "isVideo": is_video,
                            "appointment_data": {'appointment_start_time': appointment_start_time.timestamp(),
                                            'appointment_end_time': appointment_end_time.timestamp(),
                                            'appointmentId': appointment_id}

                        }

                        await call_manager.send(caller_id, json.dumps(answer_message))
                        await asyncio.sleep(0)

                        thread_message = thread_util.create_thread_message(db, thread.id, caller_id, message=None)
                        call_status = "call-started-video" if is_video else "call-started-voice"
                        thread_util.create_call_logs(db, thread_message, call_status, caller_id, recipient_id)


                elif message_type == "reject":
                    caller_id = next((k for k, v in call_manager.pending_calls.items() if v == user_id), None)
                    if caller_id:
                        recipient_id = call_manager.pending_calls.get(caller_id)
                        call_manager.pending_calls.pop(caller_id, None)
                        await call_manager.send(
                            caller_id,
                            json.dumps({"type": "reject", "message": "Call rejected by recipient", "isVideo": is_video})
                        )
                        await asyncio.sleep(0)
                        thread_message = thread_util.create_thread_message(db, thread.id, user_id, message=None)
                        call_status = "call-rejected-video" if is_video else "call-rejected-voice"

                        thread_util.create_call_logs(db, thread_message, call_status, caller_id, recipient_id)
                        call_manager.unlock_users_from_negotiation(caller_id, recipient_id)


                elif message_type == "ice-candidate":
                    recipient_id = call_manager.pending_calls.get(user_id) or recipient_id
                    if recipient_id:
                        ice_message = {
                            "type": "ice-candidate",
                            "candidate": data.get('candidate'),
                            "webRtcData": webRtc_data,
                            "user_data": user_data,
                            "isVideo": is_video

                        }
                        ice_candidates_sent = await call_manager.send(recipient_id, json.dumps(ice_message))
                        await asyncio.sleep(0)

                        if recipient_id not in call_manager.pending_ice_candidates:
                            call_manager.pending_ice_candidates[recipient_id] = []

                        if not ice_candidates_sent:
                            call_manager.pending_ice_candidates[recipient_id].append(ice_message)

                elif message_type == "duration":
                    duration += call_time


                elif message_type == "missed-call":
                    caller_id = next((v for k, v in call_manager.pending_calls.items() if k == user_id), None)
                    thread_message = thread_util.create_thread_message(db, thread.id, user_id, message=None)
                    call_status = "missed-video-call" if is_video else "missed-audio-call"
                    thread_util.create_call_logs(db, thread_message, call_status=call_status, user_id=user_id, recipient_id=caller_id)

                    if user_id:
                        await call_manager.send(user_id, json.dumps({
                            "type": "no-answer"
                        }))
                        await asyncio.sleep(0)
                        await call_manager.send(caller_id, json.dumps({
                            "type": "end-call"
                        }))
                        await asyncio.sleep(0)
                        call_manager.pending_offers.pop(caller_id, None)
                        call_manager.pending_offers.pop(user_id, None)
                        call_manager.pending_calls.pop(caller_id, None)
                        call_manager.pending_calls.pop(user_id, None)

                        call_manager.unlock_users_from_negotiation(user_id, caller_id)


                elif message_type == "end-call":
                    if user_id in call_manager.ongoing_calls or user_id in call_manager.pending_calls:
                        partner_id = call_manager.ongoing_calls.pop(user_id, None)
                        call_started = True
                        if not partner_id:
                            partner_id = call_manager.pending_calls.pop(user_id, None)
                            call_started = False

                        if partner_id:
                            call_manager.ongoing_calls.pop(partner_id, None)
                            call_manager.pending_calls.pop(partner_id, None)
                            call_manager.pending_offers.pop(partner_id, None)
                            call_manager.pending_offers.pop(user_id, None)


                            # send end call to both users
                            check_if_review_exists = db.query(DoctorReview).filter(
                                DoctorReview.appointment_id == appointment_id).first()
                            if check_if_review_exists:
                                review_added = True
                            else:
                                review_added = False

                            # only send this to patient for feedback
                            await call_manager.send(user_id if role == 'patient' else partner_id,
                                                    json.dumps({"type": "feedback", "review_added": review_added if call_started else None}))
                            await asyncio.sleep(0)


                            await call_manager.send(partner_id,
                                                    json.dumps({"type": "end-call", "message": f"Call ended by {role}",
                                                                "webRtcData": webRtc_data, "isVideo": is_video}))
                            await asyncio.sleep(0)


                            thread_message = thread_util.create_thread_message(db, thread.id, user_id, message=None)
                            call_status = "video-call-ended" if is_video else "voice-call-ended"

                            thread_util.create_call_logs(db, thread_message, call_status, partner_id, user_id, duration if duration else 0)
                            call_manager.unlock_users_from_negotiation(user_id, partner_id)

                    call_manager.pending_calls.pop(user_id, None)

            except json.JSONDecodeError as e:
                print(e.args, "Voice-Video")
                break
            except Exception as e:
                print(e.args, "Voice-Video")
                break

    except WebSocketDisconnect as e:

        print("Websocket Disconneted Voice-Video", str(e.args))
        traceback.print_exc()

    except Exception as e:
        print("Websocket Exception Voice-Video", str(e.args))
        traceback.print_exc()

    finally:
        if user_id:
            print(call_manager.active_users, "disconnect===================================================", role)
            user_websocket = call_manager.active_users.get(user_id)
            print("-------------------Websockets=========")
            print(user_websocket, websocket)
            if user_websocket == websocket:
                partner_id = call_manager.ongoing_calls.pop(user_id, None)
                if partner_id:
                    call_manager.ongoing_calls.pop(partner_id, None)
                    call_manager.pending_calls.pop(partner_id, None)
                    call_manager.pending_offers.pop(partner_id, None)
                    call_manager.pending_offers.pop(user_id, None)
                    partner_socket = call_manager.active_users.get(partner_id)
                    if partner_socket:
                        try:
                            await partner_socket.send_text(json.dumps({
                                "type": "end-call", "message": f"Call ended",
                                "webRtcData": None, "isVideo": is_video
                            }))
                            # create log of end call if websocket is closed due to network loss or some other exception
                            thread_message = thread_util.create_thread_message(db, thread.id, user_id, message=None)
                            call_status = "video-call-ended" if is_video else "voice-call-ended"
                            thread_util.create_call_logs(db, thread_message, call_status, user_id, partner_id,
                                                         duration if duration else 0)
                            call_manager.unlock_users_from_negotiation(partner_id, user_id)
                        except Exception as e:
                            print(f"Failed to notify {partner_id} about {user_id}'s disconnect: {e}")


                await call_manager.disconnect(user_id)
                if user_id and recipient_id:
                    call_manager.unlock_users_from_negotiation(user_id, recipient_id)
                print(f"User {user_id} disconnected from WebSocket Voice-Video.")
                print(call_manager.active_users, "after disconnect===================================================")


@websocket_router.websocket("/support-chat")
async def chat_with_support(websocket: WebSocket, token: str, db: Session = Depends(get_db)):
    """Handles WebSocket connections for support chat."""
    login_user_id = None
    if not token:
        await websocket.close()
        return
    try:
        # Decode the token to extract user details
        chat_request = None
        payload = decode_access_token(token)
        if not payload:
            await websocket.close()
            return
        login_user_id = payload.get("sub")
        role = payload.get("role")
        if role != 'patient':
            user = db.query(User).filter(User.id == login_user_id, User.role == role,
            User.active_token == token).first()

        else:
            user = db.query(User).filter(User.id == login_user_id, User.role == role,
                                         ).first()
        if not user:
            await websocket.close()
            return
        new_request = False
        timeout_seconds = 600

        if role == "patient":
            ongoing_chat = db.query(SupportChatRequest).filter(
                SupportChatRequest.patient_id == login_user_id,
                SupportChatRequest.accepted == True,
                SupportChatRequest.chat_completed == False
            ).first()


            if not ongoing_chat:
                chat_request = db.query(SupportChatRequest).filter(
                    SupportChatRequest.patient_id == login_user_id,
                    SupportChatRequest.accepted == False,
                    SupportChatRequest.chat_completed == False
                                ).first()

                if not chat_request or chat_request.created_at <= datetime.utcnow() - timedelta(minutes=10):
                    new_request = True
                    chat_members = db.query(User).filter(User.role.in_(["support_admin", "super_admin"])).all()
                    for member in chat_members:
                        NotificationService.create_notification(
                            db, from_user_id=login_user_id, target_id=member.id, target_type="support-chat", title="New Chat Request", message=f"{role.capitalize()} {user.full_name} is requesting to chat"
                        )
                if chat_request:
                    # Calculate remaining time dynamically
                    elapsed_time = (datetime.utcnow() - chat_request.created_at).total_seconds()
                    remaining_time = max(0, timeout_seconds - elapsed_time)
                    timeout_seconds = remaining_time

                    task = asyncio.create_task(timeout_checker(login_user_id, websocket, remaining_time, db))
                    support_chat_manager.active_timers[login_user_id] = task

        # Register the WebSocket connection
        await support_chat_manager.connect(login_user_id, websocket, role, user.full_name, new_request, timeout_seconds, db)

        thread_util = ThreadModelUtility()
        media_base_url = settings.media_base_url
        thread_sent = False
        thread = None
        while True:
            try:
                file_url = None
                file_name = None
                data = await websocket.receive_text()
                data = json.loads(data)
                if role != 'patient':
                    authentication = admin_websocket_auth(login_user_id, role, token, db)
                    if not authentication:
                        continue
                patient_id = login_user_id if role == "patient" else data.get("receiver_id")
                support_id = data.get("receiver_id") if role == "patient" else login_user_id

                if patient_id and support_id:
                    room_name = f"{patient_id}-{support_id}"
                    thread = db.query(Thread).filter(Thread.room_name == room_name, Thread.support_chat_completed == False).first()

                    if not thread:
                        thread = Thread(
                            room_name=room_name,
                            created_at=datetime.utcnow(),
                            support_chat=True,
                            support_chat_completed=False
                        )
                        db.add(thread)
                        db.commit()
                        db.refresh(thread)

                    if not thread_sent:
                        await support_chat_manager.handle_chat(patient_id, support_id, {'thread_id': str(thread.id), "patient_id": str(patient_id)}, file_url, role, 'set_thread')
                        thread_sent = True
                if data.get('file'):
                    file_data = data.get("file")
                    filename = data.get("fileName")
                    match = re.match(r"^data:(?P<type>.*?);base64,(?P<file_data>.*)$", file_data)
                    if match:

                        mime_type = match.group("type")
                        extension = mime_type.split('/')[1]

                        file_name = f"thread_{thread.id}_{str(uuid.uuid4())}.{extension}" if not filename else filename
                        file_content = base64.b64decode(match.group("file_data"))
                    else:
                        file_name = f"thread_{thread.id}_{str(uuid.uuid4())}.bin" if not filename else filename
                        file_content = base64.b64decode(file_data)

                    if len(file_content) > MAX_FILE_SIZE_SOCKET:
                        raise ValueError("File size exceeds 1MB limit.")

                    # Save the file
                    file_path = os.path.join(UPLOAD_FOLDER, file_name)
                    with open(file_path, "wb") as f:
                        f.write(file_content)

                    file_url = urljoin(media_base_url, f"uploads/{file_name}")

                if data.get("type") == "new_patient" and role == "patient":
                    await support_chat_manager.notify_support_members(login_user_id, role, user.full_name)
                elif data.get("type") == "accept_request":
                    patient_id = data.get("patient_id")

                    chat = db.query(SupportChatRequest).filter(SupportChatRequest.patient_id == patient_id, SupportChatRequest.accepted == False,
                                    SupportChatRequest.chat_completed == False, SupportChatRequest.support_id == login_user_id).first()

                    if chat:
                        chat.accepted = True
                        db.commit()

                        if patient_id in support_chat_manager.active_timers:
                            support_chat_manager.active_timers.get(patient_id).cancel()

                            support_chat_manager.active_timers.pop(patient_id, None)

                        patient = db.query(User).filter(User.id == chat.patient_id).first()
                        thread = db.query(Thread).filter(Thread.room_name == f"{patient_id}-{login_user_id}",
                                                         Thread.support_chat_completed == False).first()
                        if thread:
                            thread_id = str(thread.id)
                        else:
                            thread_id = None
                        await websocket.send_text(json.dumps({"type": "room_created", "patient_id": patient_id, "thread_id": thread_id, "user": {"full_name": patient.full_name,
                                    "profile_url": construct_url(patient.patient_profile.profile_picture)}}))

                        await asyncio.sleep(0)
                        await cancel_pending_patientRequests(patient_id, chat, support_chat_manager, websocket, db)
                        await asyncio.sleep(0)
                        await support_chat_manager.handle_chat(login_user_id, patient_id, f"{user.full_name if user.full_name else 'Support'} has joined the chat.", file_url, role, "chat-started")
                        await asyncio.sleep(0)

                elif data.get("type") == "reject_request":
                    patient_id = data.get("patient_id")
                    chat = db.query(SupportChatRequest).filter(SupportChatRequest.patient_id == patient_id,
                                                               SupportChatRequest.accepted == False,
                                                               SupportChatRequest.chat_completed == False).first()
                    if chat:
                        chat.chat_completed = True
                        chat.support_id = login_user_id
                        db.commit()

                    pending_requests = db.query(SupportChatRequest).filter(
                        SupportChatRequest.patient_id == patient_id,
                        SupportChatRequest.accepted == False,
                        SupportChatRequest.chat_completed == False
                    ).all()

                    if not pending_requests:
                        await support_chat_manager.notify_patient_no_support(patient_id)
                elif data.get("type") == "message":
                    try:
                        new_message = thread_util.create_thread_message(db, thread.id, login_user_id, message=data.get("message"), file=file_name)
                        db.add(new_message)
                        db.commit()
                        db.refresh(new_message)
                        receiver_id = data.get("receiver_id")
                        message = data.get("message", '')
                        message_sent = await support_chat_manager.handle_chat(login_user_id, receiver_id, message, file_url, role)
                        new_message.message_sent = message_sent
                        new_message.target_user_id = uuid.UUID(receiver_id)
                        db.commit()
                    except Exception as e:
                        print(e.args)
                elif data.get("type") == "chat-end":
                    if role == 'patient':
                        e_patient_id = None
                    else:
                        e_patient_id = data.get("receiver_id")


                    if patient_id:
                        chat = db.query(SupportChatRequest).filter(SupportChatRequest.patient_id == patient_id, SupportChatRequest.accepted == True,
                                        SupportChatRequest.chat_completed == False).first()
                    else:
                        chat = db.query(SupportChatRequest).filter(SupportChatRequest.support_id == support_id,
                                                                   SupportChatRequest.accepted == True,
                                                                   SupportChatRequest.chat_completed == False).first()
                    if chat:
                        chat.chat_completed = True
                    if thread:
                        thread.support_chat_completed = True
                    else:
                        # cancel all requests as user is rejecting the chat
                        await cancel_all_patientRequests(login_user_id, db)

                    db.commit()
                    if e_patient_id:

                        await support_chat_manager.handle_chat(login_user_id, patient_id, f"{user.full_name.capitalize() if user.full_name else 'Support'} has left the chat.", file_url, role, "chat-end")
                    else:
                        await support_chat_manager.handle_chat(login_user_id, support_id, f"{user.full_name.capitalize() if user.full_name else 'Patient'} has left the chat.", file_url, role, "chat-end")

            except json.JSONDecodeError as e:
                print(e.args)
                break
            except Exception as e:
                print(e.args)
                break

    except WebSocketDisconnect as e:
        print("Websocket Disconneted", str(e.args))
    except Exception as e:
        print("Websocket Exception", str(e.args))
    finally:
        support_chat_manager.disconnect(login_user_id)

@websocket_router.websocket("/count")
async def websocket_notifications(websocket: WebSocket, token: str, timezone: Optional[str] = None, db: Session = Depends(get_db)):
    """WebSocket endpoint for real-time notifications."""
    payload = decode_access_token(token)
    user_id = payload.get('sub')
    role = payload.get('role')
    await websocket.accept()
    ACTIVE_TASKS[user_id] = websocket

    try:
        await send_updates(websocket, user_id, role, db)
    finally:
        ACTIVE_TASKS.pop(user_id, None)


async def timeout_checker(patient_id, websocket, remaining_time, db):
    """Timer function to check if request times out."""
    await asyncio.sleep(remaining_time)

    chat_request = db.query(SupportChatRequest).filter(
        SupportChatRequest.patient_id == patient_id,
        SupportChatRequest.accepted == False,
        SupportChatRequest.chat_completed == False
    ).first()

    if chat_request:
        # Send a message to patient that no agent is available
        await support_chat_manager.notify_patient_no_support(patient_id)

        db.delete(chat_request)
        db.commit()


async def cancel_pending_patientRequests(patient_id, accepted_chat, support_chat_manager, websocket, db):
    pending_requests = db.query(SupportChatRequest).filter(
        SupportChatRequest.patient_id == patient_id,
        SupportChatRequest.accepted == False,
        SupportChatRequest.chat_completed == False,
        SupportChatRequest.support_id != accepted_chat.support_id
    ).all()
    for request in pending_requests:
        db.delete(request)
        for user_id, support_websocket in support_chat_manager.support_members.items():
            if str(user_id) == str(accepted_chat.support_id):
                continue
            patient = db.query(User).filter(User.id == patient_id).first()
            member = db.query(User).filter(User.id == accepted_chat.support_id).first()
            # if user is on ongong chat then do not send notifications to him
            ongoing_chat = db.query(SupportChatRequest).filter(
                SupportChatRequest.accepted == True,
                SupportChatRequest.chat_completed == False,
                SupportChatRequest.support_id == user_id
            ).first()
            if not ongoing_chat:
                await support_chat_manager.handle_chat(patient_id, user_id, {"message":f"Chat request for {patient.full_name.capitalize()} has been accepted by {member.full_name.capitalize()}", "patient_id": patient_id}, None, None, "chat_request_cancelled")
                await asyncio.sleep(0)

    db.commit()


async def cancel_all_patientRequests(patient_id, db):
    pending_requests = db.query(SupportChatRequest).filter(
        SupportChatRequest.patient_id == patient_id,
        SupportChatRequest.accepted == False,
        SupportChatRequest.chat_completed == False,
    ).all()
    for request in pending_requests:
        db.delete(request)
        for user_id, support_websocket in support_chat_manager.support_members.items():

            await support_chat_manager.handle_chat(patient_id, user_id, {"patient_id": patient_id}, None, None, "chat_request_cancelled")
            await asyncio.sleep(0)

    db.commit()