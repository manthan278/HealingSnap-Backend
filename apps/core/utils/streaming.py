import asyncio
import json

from sqlalchemy.orm import Session
from starlette.websockets import WebSocket, WebSocketDisconnect


from apps.appointment.schemas import AppointmentStatus
from apps.constants import STREAMING_API_TIME_LIMIT
from apps.models import Notification, ThreadMessages, Appointment, DoctorProfile, PatientProfile, Thread


async def send_updates(websocket: WebSocket, user_id: str, role: str, db: Session):
    """Send real-time updates via WebSocket."""
    while True:
        try:
            unread_notifications_count = db.query(Notification).filter(
                Notification.target_id == user_id, Notification.status == 'sent'
            ).count()
            if role == 'doctor':
                profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == user_id).first()
                ongoing_appointments = db.query(Appointment).filter(
                    Appointment.doctor_id == profile.id,
                    Appointment.status == AppointmentStatus.ongoing.value
                ).all()
            else:
                profile = db.query(PatientProfile).filter(PatientProfile.user_id == user_id).first()
                ongoing_appointments = db.query(Appointment).filter(
                    Appointment.patient_id == profile.id,
                    Appointment.status == AppointmentStatus.ongoing.value
                ).all()
            appointments_chat_count = []
            for appointment in ongoing_appointments:
                thread = db.query(Thread).filter(Thread.room_name == str(appointment.id)).first()
                if thread:
                    unread_messages_count = db.query(ThreadMessages).filter(
                        ThreadMessages.thread_id == thread.id,
                        ThreadMessages.message_sent == False,
                        ThreadMessages.target_user_id == user_id
                    ).count()
                    if unread_messages_count:
                        appointments_chat_count.append({'appointmentId': str(appointment.id), 'count': unread_messages_count})
            data = {
                'notifications_count': unread_notifications_count,
                'messages_count': appointments_chat_count
            }
            await websocket.send_text(json.dumps(data))

            await asyncio.sleep(STREAMING_API_TIME_LIMIT)

        except WebSocketDisconnect:
            print(f"User {user_id} disconnected")
            break

        except Exception as e:
            print(f"Error: {e}")
            break