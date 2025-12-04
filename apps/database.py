from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv
import os

from apps.core.utils.base_utils import get_doctor_full_name, get_appointment_details
from apps.models import Appointment, CallLogs, User, ThreadMessages, Payment
from apps.services import notification_service, notification_messages
from apps.services.notification_db import NotificationService

# Load environment variables
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL environment variable is not set.")

# Create database engine
engine = create_engine(DATABASE_URL, pool_size=50, max_overflow=50, pool_timeout=30)

# Session maker
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Dependency to get DB session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def send_appointment_notification(mapper, connection, target):
    db = SessionLocal()
    print(f"Sending appointment notification: {target.status}")
    try:
        if target.status == "pending":
            device_token = notification_service.get_device_token(target.doctor.user_id, db)
            if device_token:
                title = notification_messages.NEW_APPOINTMENT_CREATED.get("title")
                message = notification_messages.NEW_APPOINTMENT_CREATED.get("message")
                formatted_message = message.format(patient_name=target.patient.user.full_name)
                notification_service.send_push_notification(device_token, formatted_message, title, {'type':'appointment', 'filter': target.status})

                NotificationService.create_notification(
                    db, from_user_id=target.patient.user_id, target_id=target.doctor.user_id,
                    target_type="appointment-pending", title=title, message=formatted_message, appointment_id=target.id
                )
        elif target.status == "confirmed":
            device_token = notification_service.get_device_token(target.patient.user_id, db)
            if device_token:
                title = notification_messages.APPOINTMENT_CONFIRMED.get("title")
                message = notification_messages.APPOINTMENT_CONFIRMED.get("message")
                formatted_message = message.format(doctor_name=target.doctor.user.full_name)
                notification_service.send_push_notification(device_token, formatted_message, title, {'type':'appointment', 'filter': target.status})
                NotificationService.create_notification(
                    db, from_user_id=target.doctor.user_id, target_id=target.patient.user_id,
                    target_type="appointment-confirmed", title=title, message=formatted_message, appointment_id=target.id
                )
        elif target.status == "refunded":
            print(target.refund_completed)
            if target.cancelled_by == target.patient.user_id and not target.cancel_by_doctor:
                device_token = notification_service.get_device_token(target.doctor.user_id, db)
                title = notification_messages.APPOINTMENT_CANCELLED.get("title")
                message = notification_messages.APPOINTMENT_CANCELLED.get("message").format(full_name=target.patient.user.full_name)
                if device_token:
                    notification_service.send_push_notification(device_token, message, title, {'type':'appointment', 'filter': target.status})

                NotificationService.create_notification(
                    db, from_user_id=target.patient.user_id, target_id=target.doctor.user_id,
                    target_type="appointment-refunded", title=title, message=message, appointment_id=target.id
                )
            elif target.cancelled_by == target.doctor.user_id and not target.cancel_by_doctor:
                doctor_name = target.doctor.user.full_name
                device_token = notification_service.get_device_token(target.patient.user_id, db)
                title = notification_messages.APPOINTMENT_REJECTED.get("title")
                message = notification_messages.APPOINTMENT_REJECTED.get("message").format(title=target.doctor.doctor_title if target.doctor.doctor_title else 'Dr', doctor_name=doctor_name.upper())
                if device_token:
                    notification_service.send_push_notification(device_token, message, title, {'type':'appointment', 'filter': target.status})

                NotificationService.create_notification(
                    db, from_user_id=target.doctor.user_id, target_id=target.patient.user_id,
                    target_type="appointment-refunded", title=title, message=message, appointment_id=target.id
                )
            elif not target.refund_completed:
                device_token = notification_service.get_device_token(target.patient.user_id, db)
                title = notification_messages.APPOINTMENT_REFUNDED.get("title")
                message = notification_messages.APPOINTMENT_REFUNDED.get("message")
                if device_token:
                    notification_service.send_push_notification(device_token, message, title,
                                                                {'type': 'appointment', 'filter': target.status})

                NotificationService.create_notification(
                    db, from_user_id=target.cancelled_by, target_id=target.patient.user_id,
                    target_type="appointment-refunded", title=title, message=message, appointment_id=target.id
                )

            # if device_token:
            #     notification_service.send_push_notification(device_token, message, title)
        elif target.status == "completed":
            patient_device_token = notification_service.get_device_token(target.patient.user_id, db)
            doctor_device_token = notification_service.get_device_token(target.doctor.user_id, db)

            title = notification_messages.APPOINTMENT_COMPLETED.get("title")
            message = notification_messages.APPOINTMENT_COMPLETED.get("message")
            if patient_device_token:
                notification_service.send_push_notification(patient_device_token, message, title, {'type':'appointment', 'filter': target.status})
            if doctor_device_token:
                notification_service.send_push_notification(doctor_device_token, message, title, {'type':'appointment', 'filter': target.status})
            NotificationService.create_notification(
                db, from_user_id=target.doctor.user_id, target_id=target.patient.user_id,
                target_type="appointment-completed", title=title, message=message, appointment_id=target.id
            )
    except Exception as e:
        db.rollback()
        print(f"Error in send_appointment_notification: {e}")
    finally:
        db.close()
def send_call_notification(mapper, connection, target):
    db = SessionLocal()
    try:
        if target.call_status == "missed-video-call":
            user = db.query(User).filter(User.id == target.to_user_id).first()
            from_user = db.query(User).filter(User.id == target.from_user_id).first()
            thread_message = db.query(ThreadMessages).filter(ThreadMessages.id == target.message_id).first()
            appointment = db.query(Appointment).filter(Appointment.id == thread_message.thread.room_name).first()

            device_token = notification_service.get_device_token(user.id, db)
            title = notification_messages.MISSED_VIDEO_CALL.get("title")
            full_name = f"{from_user.doctor_profile.doctor_title} {from_user.full_name.upper()}" if user.role == 'patient' else from_user.full_name
            details = get_appointment_details(appointment)
            details['type'] = 'chat'
            formatted_message = notification_messages.MISSED_VIDEO_CALL.get("message").format(user_type="Patient" if user.role == 'doctor' else 'Doctor', full_name=full_name)
            notification_service.send_push_notification(device_token, formatted_message, title, details)

            NotificationService.create_notification(
                db, from_user_id=from_user.id, target_id=user.id,
                target_type=target.call_status, title=title, message=formatted_message, appointment_id=appointment.id
            )
        elif target.call_status == "missed-audio-call":
            user = db.query(User).filter(User.id == target.to_user_id).first()
            from_user = db.query(User).filter(User.id == target.from_user_id).first()
            thread_message = db.query(ThreadMessages).filter(ThreadMessages.id == target.message_id).first()
            appointment = db.query(Appointment).filter(Appointment.id == thread_message.thread.room_name).first()

            device_token = notification_service.get_device_token(user.id, db)
            title = notification_messages.MISSED_VOICE_CALL.get("title")
            full_name = from_user.full_name if user.role == 'doctor' else f"{from_user.doctor_profile.doctor_title} {from_user.full_name.upper()}"
            formatted_message = notification_messages.MISSED_VOICE_CALL.get("message").format(user_type="Patient" if user.role == 'doctor' else 'Doctor',full_name=full_name)
            details = get_appointment_details(appointment)
            details['type'] = 'chat'
            notification_service.send_push_notification(device_token, formatted_message, title, details)


            NotificationService.create_notification(
                db, from_user_id=from_user.id, target_id=user.id,
                target_type=target.call_status, title=title, message=formatted_message, appointment_id=appointment.id
            )
    except Exception as e:
        db.rollback()
        print(f"Error in send_call_notification: {e}")
    finally:
        db.close()

def send_chat_notification(mapper, connection, target):
    db = SessionLocal()
    try:
        if not target.message_sent and target.message:
            user = db.query(User).filter(User.id == target.target_user_id).first()
            from_user = db.query(User).filter(User.id == target.user_id).first()
            appointment = db.query(Appointment).filter(Appointment.id == target.thread.room_name).first()
            device_token = notification_service.get_device_token(user.id, db)
            title = notification_messages.NEW_CHAT_MESSAGE.get("title")
            full_name = get_doctor_full_name(from_user) if from_user.role == 'doctor' else from_user.full_name

            formatted_message = notification_messages.NEW_CHAT_MESSAGE.get("message").format(full_name=full_name)

            details = get_appointment_details(appointment)
            details['type'] = 'chat'
            notification_service.send_push_notification(device_token, formatted_message, title, details)

            NotificationService.create_notification(
                db, from_user_id=from_user.id, target_id=user.id,
                target_type="chat-message", title=title, message=formatted_message, appointment_id=target.thread.room_name
            )
    except Exception as e:
        db.rollback()
        print(f"Error in send_chat_notification: {e}")
    finally:
        db.close()

def send_refund_notification(mapper, connection, target):
    db = SessionLocal()
    print(f"Sending refund notification: {target.payment_status}")
    try:
        if target.payment_status == "refund_initiated" and target.appointment_id:
            target_user_id = target.appointment.patient.user_id
            device_token = notification_service.get_device_token(target_user_id, db)
            title = notification_messages.APPOINTMENT_REFUND_INITIATED.get('title')
            message = notification_messages.APPOINTMENT_REFUND_INITIATED.get('message').format(
                doctor_name=target.appointment.doctor.user.full_name
            )
            from_user_id = None
        elif target.payment_status == "refund_completed" and target.appointment_id:
            target_user_id = target.appointment.patient.user_id
            device_token = notification_service.get_device_token(target_user_id, db)
            title = notification_messages.APPOINTMENT_REFUND_COMPLETED.get('title')
            message = notification_messages.APPOINTMENT_REFUND_COMPLETED.get('message').format(
                doctor_name=target.appointment.doctor.user.full_name
            )
            from_user_id = None
        elif target.payment_status == "refund_failed" and target.appointment_id:
            target_user_id = target.appointment.patient.user_id
            device_token = notification_service.get_device_token(target_user_id, db)
            title = notification_messages.APPOINTMENT_REFUND_FAILED.get('title')
            message = notification_messages.APPOINTMENT_REFUND_FAILED.get('message').format(
                doctor_name=target.appointment.doctor.user.full_name
            )
            from_user_id = None
        elif target.payment_status == "refund_initiated" and target.subscription_id:
            target_user_id = target.subscription.user_id
            device_token = notification_service.get_device_token(target_user_id, db)
            title = notification_messages.SUBSCRIPTION_REFUND_INITIATED.get('title')
            message = notification_messages.SUBSCRIPTION_REFUND_INITIATED.get('message')
            from_user_id = None
        elif target.payment_status == "refund_completed" and target.subscription_id:
            target_user_id = target.subscription.user_id
            device_token = notification_service.get_device_token(target_user_id, db)
            title = notification_messages.SUBSCRIPTION_REFUND_COMPLETED.get('title')
            message = notification_messages.SUBSCRIPTION_REFUND_COMPLETED.get('message')
            from_user_id = None
        elif target.payment_status == "refund_failed" and target.subscription_id:
            target_user_id = target.subscription.user_id
            device_token = notification_service.get_device_token(target_user_id, db)
            title = notification_messages.SUBSCRIPTION_REFUND_FAILED.get('title')
            message = notification_messages.SUBSCRIPTION_REFUND_FAILED.get('message')
            from_user_id = None
        else:
            return
        notification_service.send_push_notification(device_token, message, title)
        NotificationService.create_notification(
            db, from_user_id=from_user_id, target_id=target_user_id,
            target_type="payment-refunded", title=title, message=message
        )
    except Exception as e:
        db.rollback()
        print(f"Error in send_refund_notification: {e}")
    finally:
        db.close()
    pass


event.listen(Appointment, 'after_insert', send_appointment_notification)
event.listen(Appointment, 'after_update', send_appointment_notification)

event.listen(CallLogs, 'after_insert', send_call_notification)
event.listen(ThreadMessages, 'after_update', send_chat_notification)

event.listen(Payment, 'after_insert', send_refund_notification)
event.listen(Payment, 'after_update', send_refund_notification)