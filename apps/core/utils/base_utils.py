from uuid import UUID
from datetime import datetime, timedelta
import os, time
from pathlib import Path
from fastapi import HTTPException, UploadFile, status
from typing import List, Optional
import uuid
import shutil
from pytz import timezone, UTC
from sqlalchemy.orm import Session
from tzlocal import get_localzone

from datetime import time


from apps import models
from apps.constants import PLANS_DICTIONARY
from apps.core.utils.datetime_utils import minutes_to_hhmm
from apps.models import User
from apps.payment.history_messages import SUBSCRIPTION_PAYMENT_REFUNDED, APPOINTMENT_PAYMENT_DONE, \
    SUBSCRIPTION_PAYMENT_DONE, APPOINTMENT_PAYMENT_REFUND, APPOINTMENT_PAYMENT_PENDING, APPOINTMENT_PAYMENT_FAILED
from apps.services import notification_service
from apps.services.notification import notification_messages

LOCAL_TZ = get_localzone()
# Constants
MAX_FILE_SIZE = 1 * 1024 * 1032  # 1 MB
MAX_VIDEO_SIZE = 100 * 1024 * 1032 # 100 MB
MAX_TOTAL_UPLOAD_SIZE = 150 * 1024 * 1024
# Allowed file extensions and MIME types
ALLOWED_FILE_EXTENSIONS = {'.pdf', '.jpg', '.jpeg', '.png', '.webp'}
ALLOWED_VIDEO_MIME_TYPES = {"video/mp4", "video/mpeg", "video/avi", "video/mov", "video/webm"}
ALLOWED_VIDEO_EXTENSIONS = {'.mp4', '.mpeg', '.avi', '.mov', '.webm'}

# Upload directories
QUALIFICATIONS_DIR = Path("uploads/qualifications")
CERTIFICATIONS_DIR = Path("uploads/certifications")
DOCTOR_PROFILE_PICTURE_DIR = Path("uploads/profile_pictures")
DOCTOR_VIDEOS_DIR = Path("uploads/videos")


def handle_invalid_format(value: str, value_type: str) -> str:
    """Handle invalid format errors for UUID and datetime fields."""
    if value_type == "uuid":
        try:
            return str(UUID(value))  # Convert value to UUID
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid UUID format. Please provide a valid UUID.")

    if value_type == "datetime":
        try:
            return str(datetime.fromisoformat(value))  # Try to parse as ISO 8601
        except ValueError:
            raise HTTPException(status_code=400,
                                detail="Invalid datetime format. Please provide a valid datetime (ISO 8601).")

    return value


def save_upload_file(upload_dir: Path, file: UploadFile) -> str:
    """
    Saves an uploaded file to the specified directory with validation.
    """
    # Validate file type
    file_extension = Path(file.filename).suffix.lower()
    if file_extension not in ALLOWED_FILE_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid file type for {file.filename}. Allowed types: {', '.join(ALLOWED_FILE_EXTENSIONS)}"
        )

    # Generate a unique filename
    unique_filename = f"{uuid.uuid4()}_{file.filename}"
    file_path = upload_dir / unique_filename

    # Validate file size
    file.file.seek(0, os.SEEK_END)
    file_size = file.file.tell()
    file.file.seek(0)
    if file_size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File {file.filename} exceeds the maximum allowed size of 5MB."
        )

    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save file {file.filename}: {str(e)}"
        )
    finally:
        file.file.close()

    return str(file_path)


def save_upload_videos_file(upload_dir: Path, file: UploadFile) -> str:
    # Validate MIME type
    if file.content_type not in ALLOWED_VIDEO_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid video type for file {file.filename}. Allowed types: {', '.join(ALLOWED_VIDEO_MIME_TYPES)}."
        )

    # Extract and validate file extension
    file_extension = Path(file.filename).suffix.lower()
    if file_extension not in ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension {file_extension}. Allowed extensions: {', '.join(ALLOWED_VIDEO_EXTENSIONS)}."
        )

    # Generate a unique filename using UUID and file extension
    unique_filename = f"{uuid.uuid4()}{file_extension}"
    file_path = upload_dir / unique_filename

    # Validate video size
    try:
        file.file.seek(0, os.SEEK_END)
        file_size = file.file.tell()
        file.file.seek(0)  # Reset file pointer to the beginning
        if file_size > MAX_VIDEO_SIZE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Video {file.filename} exceeds the maximum allowed size of {MAX_VIDEO_SIZE // (1024 * 1024)}MB."
            )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error while validating video size for {file.filename}: {str(e)}"
        )

    # Ensure the upload directory exists
    try:
        upload_dir.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create upload directory {upload_dir}: {str(e)}"
        )

    # Save the video file
    try:
        with file_path.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save video {file.filename}: {str(e)}"
        )
    finally:
        file.file.close()

    # Return the relative path
    return str(file_path)


def validate_total_upload_size(
        video: Optional[UploadFile],
        profile_picture: Optional[UploadFile],
        proof_of_qualifications: List[UploadFile],
        certifications: Optional[List[UploadFile]]
) -> None:
    """
    Validates that the total size of all uploaded files does not exceed MAX_TOTAL_UPLOAD_SIZE.
    Raises HTTPException if the limit is exceeded.
    """
    total_size = 0

    # List to collect all files
    all_files = []

    if video:
        all_files.append(video)
    if profile_picture:
        all_files.append(profile_picture)
    all_files.extend(proof_of_qualifications)
    if certifications:
        all_files.extend(certifications)

    # Calculate total size
    for file in all_files:
        try:
            file_size = get_file_size(file)
            total_size += file_size
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Error calculating size for file {file.filename}: {str(e)}"
            )

    if total_size > MAX_TOTAL_UPLOAD_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Total upload size exceeds the maximum allowed limit of {MAX_TOTAL_UPLOAD_SIZE // (1024 * 1024)} MB."
        )


# Helper function to calculate the size of a single file
def get_file_size(file: UploadFile) -> int:
    file.file.seek(0, os.SEEK_END)
    size = file.file.tell()
    file.file.seek(0)  # Reset the file pointer to the beginning
    return size


def convert_to_12hr_format(time_str):
    # Handle time format with or without seconds
    try:
        # If the time string has seconds, remove them and convert
        if len(time_str) == 8:  # Format HH:MM:SS
            time_obj = datetime.strptime(time_str, "%H:%M:%S")  # Convert string to datetime object
        else:  # Handle other cases (e.g., without seconds)
            time_obj = datetime.strptime(time_str, "%H:%M")
            # Assign UTC timezone
        utc_time = time_obj.replace(tzinfo=timezone("UTC"))

        # Convert to local timezone
        local_time = utc_time.astimezone(LOCAL_TZ)
        # Convert datetime object to 12-hour format with AM/PM
        return local_time.strftime("%I:%M %p")
    except ValueError:
        return time_str


def convert_utc_to_local(utc_dt):
    """Convert UTC datetime to local timezone."""
    if utc_dt is None:
        return None
    return utc_dt.replace(tzinfo=UTC).astimezone(LOCAL_TZ)


def calculate_remaining_amount(subscription_object):
    
    # Calculate the remaining amount based on the current subscription period
    current_billing_end = subscription_object.get("current_billing_end")
    current_billing_start = subscription_object.get("current_billing_start")
    plan_amount = subscription_object.get("amount")
    total_days = (current_billing_end - current_billing_start).days
    current_dt = datetime.now()
    remaining_days = (current_billing_end - current_dt).days
    print("Remaining days: ", remaining_days)
    print("Plan amount", plan_amount)
    print("Total days",total_days)
    per_day = plan_amount / total_days
    try:
        current_billing_end = subscription_object.get("current_billing_end")
        current_billing_start = subscription_object.get("current_billing_start")
        plan_amount = subscription_object.get("amount")
        total_days = (current_billing_end - current_billing_start).days
        current_dt = datetime.now()
        remaining_days = (current_billing_end - current_dt).days
        print("Remaining days: ", remaining_days)
        print("Total days: ", total_days)
        print("Plan amount", plan_amount) 
        per_day = plan_amount / total_days
    except:
        per_day = 0
        remaining_days = 0
    return int(round(remaining_days * per_day, 2))


def get_active_subscription_info(db:Session, current_user=None,razorpay_subscription_id=None):
    if razorpay_subscription_id:
        subscription = db.query(models.Subscription).filter(
            models.Subscription.subscription_id == razorpay_subscription_id,
        ).first()
    else:
        subscription = db.query(models.Subscription).filter(
            models.Subscription.user_id == current_user,
            models.Subscription.status == "active"
        ).first()
    can_update_subscription = True
    if subscription:
        if subscription.created_at + timedelta(hours=24) > datetime.now():
            can_update_subscription = False
        if not subscription.next_billing_date:
            cancel_plan = False
        else:
            cancel_plan = True
        subscription_object = {
            "is_active": True if not subscription.status in ["cancelled", "expired"] else False,
            "features": PLANS_DICTIONARY.get(subscription.plan_id),
            "plan_id": subscription.plan_id,
            "id": subscription.subscription_id,
            "current_billing_start": subscription.start_date if subscription.start_date else datetime.now(),
            "current_billing_end": subscription.next_billing_date if subscription.next_billing_date else datetime.now() + timedelta(days=30),
            "amount": subscription.amount,
            "can_update_subscription": can_update_subscription,
            "is_downgrade_scheduled": subscription.is_downgrade_scheduled,
            "downgrade_plan_id": subscription.downgrade_plan_id,
            "cancel_plan": cancel_plan
        }
    else:
        subscription_object = {
            "is_active": False,
            "features": [],
            "plan_id": "",
            "id": "",
            "current_billing_start": None,
            "current_billing_end": None,
            "amount": None,
            "can_update_subscription": False,
            "is_downgrade_scheduled": False,
            "downgrade_plan_id": None,
            "cancel_plan": False
        }
    return subscription_object


def get_doctor_full_name(user):
    doctor_title = user.doctor_profile.doctor_title if user.doctor_profile.doctor_title else 'Dr'
    full_name = f"{doctor_title} {user.full_name.capitalize()}"
    return full_name


def get_appointment_details(appointment):
    from_time_hhmm = minutes_to_hhmm(appointment.from_time)
    to_time_hhmm = minutes_to_hhmm(appointment.to_time)

    if to_time_hhmm == "00:00":
        to_time_hhmm = "23:59"

    # Combine appointment date and times for comparison
    appointment_start_time = datetime.combine(appointment.appointment_date, time(*map(int, from_time_hhmm.split(":"))))
    appointment_end_time = datetime.combine(appointment.appointment_date, time(*map(int, to_time_hhmm.split(":"))))

    appointment_start_time = appointment_start_time.astimezone(UTC)
    appointment_end_time = appointment_end_time.astimezone(UTC)

    return {'appointmentId': str(appointment.id), 'appointment_start_time': appointment_start_time.timestamp(), 'appointment_end_time': appointment_end_time.timestamp()}


def update_payment_status(value: str, subscription: bool)-> str:
    if value == "refund_completed":
        return SUBSCRIPTION_PAYMENT_REFUNDED if subscription else APPOINTMENT_PAYMENT_REFUND
    elif value == "completed":
        return APPOINTMENT_PAYMENT_DONE if not subscription else SUBSCRIPTION_PAYMENT_DONE
    elif value == "pending":
        return APPOINTMENT_PAYMENT_PENDING
    elif value == "failed":
        return APPOINTMENT_PAYMENT_FAILED
    else:
        return ""

def get_credit(status: str):
    if status == "refund_completed":
        return False
    return True

def send_calling_notification(user_id, recipient_id, db):
    user = db.query(User).filter(User.id == user_id).first()

    device_token = notification_service.get_device_token(recipient_id, db)
    title = notification_messages.INCOMING_CALL.get("title")
    full_name = f"{user.doctor_profile.doctor_title} {user.full_name.upper()}" if user.role == 'doctor' else f"Patient {user.full_name}"
    message = notification_messages.INCOMING_CALL.get("message").format(
        full_name=full_name)
    if device_token:
        notification_service.send_push_notification(device_token, message, title)


def websocket_auth(user_id, role, device_id, db):
    session = db.query(models.LoginSession).filter(
        models.LoginSession.user_id == user_id,
        models.LoginSession.is_active == True,
        models.LoginSession.role == role,
        models.LoginSession.device_id == device_id
    ).first()

    return True if session else False


def admin_websocket_auth(user_id, role, token, db):
    current_user = db.query(models.User).filter(
        models.User.id == user_id,
        models.User.role == role,
        models.User.active_token == token
    ).first()

    return True if current_user else False

def appointment_conflicts_with_holiday(appointment, holiday_dates, doctor_tz):
    from_time_hhmm = minutes_to_hhmm(appointment.from_time)
    appointment_date = datetime.combine(
        appointment.appointment_date,
        time(*map(int, from_time_hhmm.split(":"))),
        tzinfo=timezone("UTC")
    )
    appointment_date_doctor = appointment_date.astimezone(doctor_tz)
    if appointment_date_doctor.date() in holiday_dates:
        return appointment_date_doctor.date()
    return ""