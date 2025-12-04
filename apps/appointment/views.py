import uuid
import logging

import razorpay
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from datetime import timezone
from sqlalchemy.exc import SQLAlchemyError
from fastapi import APIRouter, Depends, HTTPException, status, Query, Path, Body, Response

from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_, and_, case

from datetime import datetime, timedelta, time

from typing import Optional

from .schemas import CancelAppointmentRequest, DisputeAppointmentRequest
from .. import models
from apps.core.utils.datetime_utils import minutes_to_hhmm
from ..core.response import ApiResponse
from ..core.utils.base_utils import get_doctor_full_name
from ..core.utils.wallet_utils import create_wallet_transaction
from ..core.wallet_models import WalletTransaction
from ..database import get_db
from ..auth.dependencies import role_required
from ..doctors.utils import construct_url
from ..config import settings
from . import schemas as appointment_schemas
from ..models import Notification, Appointment, User
from ..services.notification_db import NotificationService
from ..services.razor_pay import razorpay_service

router = APIRouter()
logger = logging.getLogger(__name__)

razorpay_client = razorpay.Client(auth=(settings.razorpay_key_id, settings.razorpay_key_secret))

@router.get("/patient", response_model=appointment_schemas.AppointmentListResponse)
def list_patient_appointments(
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1, description="Page number"),
    per_page: int = Query(20, ge=1, le=100, description="Number of appointments per page"),
    filter_status: Optional[str] = Query(
        None,
        description="Filter by appointment status. Can be a comma-separated string e.g., 'upcoming, refunded, ongoing'"
    ),
    search: Optional[str] = Query(None, description="Search by doctor's name"),
    patient_tz: str = Query(..., description="Patient Timezone"),
    current_user: models.User = Depends(role_required("patient"))
):
    """
    Retrieve a list of a patient's appointments with optional filtering and searching.
    Appointment times are stored in UTC but will be converted to the patient's local timezone before being returned.
    """
    # Ensure patient_profile exists
    if not current_user.patient_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient profile not found."
        )

    # Determine the patient's timezone (default to Asia/Kolkata if not set)
    try:
        patient_tz = ZoneInfo(patient_tz) if patient_tz else ZoneInfo("UTC")
    except ZoneInfoNotFoundError:
        patient_tz = ZoneInfo("Asia/Kolkata")
    # Use a timezone-aware current time in UTC for comparisons
    now = datetime.utcnow().replace(tzinfo=timezone.utc)
    try:
        # (Status update code for ongoing/expired appointments remains unchanged.)
        ongoing_appointments = db.query(models.Appointment).filter(
            models.Appointment.patient_id == current_user.patient_profile.id,
            models.Appointment.status == appointment_schemas.AppointmentStatus.confirmed.value
        ).all()
        upcoming_threshold = now + timedelta(days=7)

        for appointment in ongoing_appointments:
            from_time_hhmm = minutes_to_hhmm(appointment.from_time)
            to_time_hhmm = minutes_to_hhmm(appointment.to_time)

            # Explicitly set the time as 11:59PM if it is 00:00
            if to_time_hhmm == "00:00":
                to_time_hhmm = "23:59"
            if appointment.status == 'ongoing':
                continue
            # Combine appointment_date and from_time with UTC zone
            appointment_start_datetime = datetime.combine(
                appointment.appointment_date.date(), time(*map(int, from_time_hhmm.split(":")))
            )
            appointment_start_datetime = appointment_start_datetime.astimezone(timezone.utc)
            if appointment_start_datetime <= now:
                if appointment.appointment_end_date and appointment.appointment_end_date <= now:
                    appointment.status = appointment_schemas.AppointmentStatus.ongoing.value
                else:
                    if appointment.appointment_date == now.date():
                        appointment_end_datetime = datetime.combine(upcoming_threshold.date(), time(*map(int, to_time_hhmm.split(":"))),
                                                                    tzinfo=timezone.utc)
                    else:
                        upcoming_threshold = appointment.appointment_date + timedelta(days=7)
                        appointment_end_datetime = datetime.combine(upcoming_threshold, time(*map(int, to_time_hhmm.split(":"))),
                                                                    tzinfo=timezone.utc)
                    appointment.status = appointment_schemas.AppointmentStatus.ongoing.value
                    appointment.appointment_end_date = appointment_end_datetime
                db.add(appointment)
                logger.debug(f"Appointment ID {appointment.id} status updated to 'ongoing'.")

        past_appointments = db.query(models.Appointment).filter(
            models.Appointment.doctor_id == current_user.patient_profile.id,
            models.Appointment.status.in_([appointment_schemas.AppointmentStatus.ongoing.value]),
            models.Appointment.appointment_end_date <= now
        ).all()

        for appointment in past_appointments:
            if appointment.status == 'completed':
                continue
            appointment.status = appointment_schemas.AppointmentStatus.completed.value
            db.add(appointment)
            logger.debug(f"Appointment ID {appointment.id} status updated to 'completed'.")

        if ongoing_appointments or past_appointments:
            db.commit()
            logger.info(f"Updated statuses for {len(ongoing_appointments) + len(past_appointments)} appointments.")
    except SQLAlchemyError as e:
        db.rollback()
        logger.error(f"Database error during status updates: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while updating appointment statuses."
        )
    except Exception as e:
        db.rollback()
        logger.error(f"Unexpected error during status updates: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while updating appointment statuses."
        )

    # Build the base query for appointments
    query = db.query(models.Appointment).join(models.DoctorProfile).join(models.User) \
        .options(
        joinedload(models.Appointment.doctor).joinedload(models.DoctorProfile.user),
        joinedload(models.Appointment.payments)
    ).filter(models.Appointment.patient_id == current_user.patient_profile.id)

    # Exclude appointments with "draft" status
    query = query.filter(models.Appointment.status != appointment_schemas.AppointmentStatus.draft.value)

    if search:
        query = query.filter(models.User.full_name.ilike(f"%{search}%"))

    # Support comma-separated status filters (e.g., "upcoming, refunded, ongoing")
    if filter_status:
        statuses = [s.strip().lower() for s in filter_status.split(",") if s.strip()]
        conditions = []
        for s in statuses:
            if s == "upcoming":
                conditions.append(
                    and_(
                        models.Appointment.status == appointment_schemas.AppointmentStatus.confirmed.value,
                        models.Appointment.appointment_date >= now.date()
                    )
                )
            elif s == "refunded":
                conditions.append(
                    models.Appointment.status == appointment_schemas.PaymentStatus.refunded.value
                )
            elif s == "ongoing":
                conditions.append(
                    models.Appointment.status == appointment_schemas.AppointmentStatus.ongoing.value
                )
            elif s == "pending":
                conditions.append(
                    and_(
                        models.Appointment.appointment_date >= now.date(),
                        models.Appointment.status == appointment_schemas.AppointmentStatus.pending.value
                    )
                )
            elif s == "completed":
                conditions.append(
                    models.Appointment.status == appointment_schemas.AppointmentStatus.completed.value
                )
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid status filter: {s}."
                )
        query = query.filter(or_(*conditions))

    # Custom ordering: We want appointments with statuses "refunded" and "completed" at last.
    status_order = case(
        (
            models.Appointment.status.in_(["ongoing", "confirmed", "pending"]), 1
        ),
        (
            models.Appointment.status.in_(["refunded", "completed"]), 2
        ),
        else_=3
    )

    # Order by custom status order, then by appointment date and from_time (both ascending)
    query = query.order_by(
        status_order,
        models.Appointment.appointment_date.asc(),
        models.Appointment.from_time.asc()
    )

    total = query.count()
    appointments = query.offset((page - 1) * per_page).limit(per_page).all()

    formatted_appointments = []
    for appointment in appointments:
        from_time_hhmm = minutes_to_hhmm(appointment.from_time)
        to_time_hhmm = minutes_to_hhmm(appointment.to_time)

        # Explicitly set the time as 11:59PM if it is 00:00
        if to_time_hhmm == "00:00":
            to_time_hhmm = "23:59"
        # For each appointment, combine the stored UTC date/time into a UTC datetime...

        dt_from_utc = datetime.combine(appointment.appointment_date, time(*map(int, from_time_hhmm.split(":"))))
        dt_to_utc = datetime.combine(appointment.appointment_date, time(*map(int, to_time_hhmm.split(":"))))

        dt_from_local = dt_from_utc.astimezone(patient_tz)
        dt_to_local = dt_to_utc.astimezone(patient_tz)
        appointment_date_ts = appointment.appointment_date.timestamp()
        from_time_ts = dt_from_local.timestamp()
        to_time_ts = dt_to_local.timestamp()
        created_at_ts = appointment.created_at.timestamp() if appointment.created_at else None

        if appointment.status == 'refunded' and appointment.cancel_reason:
            cancel_data = appointment_schemas.AppointmentCancel(cancelled_by="Doctor" if appointment.cancelled_by == current_user.id else "Patient", cancel_reason = appointment.cancel_reason)
        else:
            cancel_data = {}
        # Populate patient details.
        patient_data = None
        if appointment.patient and appointment.patient.user:
            patient_data = appointment_schemas.PatientDetails(
                id=str(appointment.patient.id),
                full_name=appointment.patient.user.full_name,
                age=appointment.patient.age,
                gender=appointment.patient.gender,
                blood_group=appointment.patient.blood_group,
                disease=appointment.patient.disease,
                allergic=appointment.patient.allergic,
                profile_picture_url=(
                    construct_url(appointment.patient.profile_picture)
                    if appointment.patient.profile_picture else ""
                )
            )
        formatted_appointments.append(
            appointment_schemas.AppointmentItem(
                id=str(appointment.id),
                appointment_date=appointment_date_ts,
                from_time=from_time_ts,
                to_time=to_time_ts,
                duration=appointment.duration,
                status=appointment.status,
                payment_status=appointment.payment_status,
                doctor=appointment_schemas.DoctorDetails(
                    id=str(appointment.doctor.id),
                    full_name=get_doctor_full_name(appointment.doctor.user),
                    specialization=(
                        [spec.strip() for spec in appointment.doctor.specialization.split(",")]
                        if appointment.doctor.specialization else []
                    ),
                    qualifications=(
                        [q.strip() for q in appointment.doctor.qualifications.split(",")]
                        if appointment.doctor.qualifications else []
                    ),
                    average_rating=0.0,  # Calculate average_rating as needed
                    experience=appointment.doctor.experience,
                    languages_spoken=(
                        [lang.strip() for lang in appointment.doctor.languages_spoken.split(",")]
                        if appointment.doctor.languages_spoken else []
                    ),
                    consultation_fee=float(
                        appointment.doctor.consultation_fee) if appointment.doctor.consultation_fee else 0.00,
                    profile_picture_url=(construct_url(
                        appointment.doctor.profile_picture) if appointment.doctor.profile_picture else ""),
                    about=appointment.doctor.about
                ),
                patient=patient_data,  # For patient-side endpoint
                created_at=created_at_ts,
                appointment_amount=float(appointment.amount) if appointment.amount else 0.00,
                consultation_fee=appointment.consultation_fee if appointment.consultation_fee else 0,
                appointment_cancel=cancel_data,
                admin_note=appointment.admin_note
            )
        )
    logger.debug(f"Formatted appointments: {formatted_appointments}")
    response = {
        "appointments": formatted_appointments,
        "total": total,
        "page": page,
        "per_page": per_page
    }

    return appointment_schemas.AppointmentListResponse(**response)


@router.get("/doctor", response_model=appointment_schemas.AppointmentListResponse)
def list_doctor_appointments(
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1, description="Page number"),
    per_page: int = Query(20, ge=1, le=100, description="Number of appointments per page"),
    filter_status: Optional[str] = Query(
        None,
        description="Filter by appointment status. Can be a comma-separated string e.g., 'upcoming, refunded, ongoing'"
    ),
    search: Optional[str] = Query(None, description="Search by patient's name"),
    doctor_tz: str = Query(..., description="Doctor Timezone"),
    current_user: models.User = Depends(role_required("doctor"))
):
    """
    Retrieve a list of a doctor's appointments with optional filtering and searching.
    """

    # Ensure doctor_profile exists
    if not current_user.doctor_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Doctor profile not found."
        )

    # Determine the doctor's timezone from the user record or default to Asia/Kolkata
    doctor_tz = ZoneInfo(doctor_tz) if current_user.timezone else ZoneInfo("UTC")

    # Use a timezone-aware current time in UTC for comparisons
    now = datetime.utcnow().replace(tzinfo=timezone.utc)
    try:
        # Fetch appointments that are within the next 7 days and status is 'confirmed'
        ongoing_appointments = db.query(models.Appointment).filter(
            models.Appointment.doctor_id == current_user.doctor_profile.id,
            models.Appointment.status == appointment_schemas.AppointmentStatus.confirmed.value
        ).all()
        upcoming_threshold = now + timedelta(days=7)

        for appointment in ongoing_appointments:
            from_time_hhmm = minutes_to_hhmm(appointment.from_time)
            to_time_hhmm = minutes_to_hhmm(appointment.to_time)

            # Explicitly set the time as 11:59PM if it is 00:00
            if to_time_hhmm == "00:00":
                to_time_hhmm = "23:59"
            if appointment.status == 'ongoing':
                continue

            appointment_start_datetime = datetime.combine(
                appointment.appointment_date.date(), time(*map(int, from_time_hhmm.split(":")))
            )
            appointment_start_datetime = appointment_start_datetime.astimezone(timezone.utc)
            if appointment_start_datetime <= now:
                if appointment.appointment_end_date and appointment.appointment_end_date <= now:
                    appointment.status = appointment_schemas.AppointmentStatus.ongoing.value
                else:
                    if appointment.appointment_date == now.date():
                        appointment_end_datetime = datetime.combine(upcoming_threshold.date(),
                                                                    time(*map(int, to_time_hhmm.split(":"))),
                                                                    tzinfo=timezone.utc)
                    else:
                        upcoming_threshold = appointment.appointment_date + timedelta(days=7)
                        appointment_end_datetime = datetime.combine(upcoming_threshold,
                                                                    time(*map(int, to_time_hhmm.split(":"))),
                                                                    tzinfo=timezone.utc)
                    appointment.status = appointment_schemas.AppointmentStatus.ongoing.value
                    appointment.appointment_end_date = appointment_end_datetime
                db.add(appointment)
                logger.debug(f"Appointment ID {appointment.id} status updated to 'ongoing'.")

        # Fetch appointments that have passed their to_time and are still 'pending' or 'confirmed'
        past_appointments = db.query(models.Appointment).filter(
            models.Appointment.doctor_id == current_user.doctor_profile.id,
            models.Appointment.status.in_([
                appointment_schemas.AppointmentStatus.ongoing.value
            ]),
            models.Appointment.appointment_end_date <= now
        ).all()

        for appointment in past_appointments:
            # Combine appointment_date's date with to_time to get appointment_end_datetime
            if appointment.status == 'completed':
                continue
            appointment.status = appointment_schemas.AppointmentStatus.completed.value
            db.add(appointment)
            logger.debug(f"Appointment ID {appointment.id} status updated to 'completed'.")

        # Commit the status updates
        if ongoing_appointments or past_appointments:
            db.commit()
            logger.info(f"Updated statuses for {len(ongoing_appointments) + len(past_appointments)} appointments.")
    except SQLAlchemyError as e:
        db.rollback()
        logger.error(f"Database error during status updates: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while updating appointment statuses."
        )
    except Exception as e:
        db.rollback()
        logger.error(f"Unexpected error during status updates: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while updating appointment statuses."
        )

    # Base query with joined loads and explicit joins for filtering
    query = db.query(models.Appointment).join(models.PatientProfile).join(models.User) \
        .options(
        joinedload(models.Appointment.patient)
        .joinedload(models.PatientProfile.user),
        joinedload(models.Appointment.payments)
    ).filter(models.Appointment.doctor_id == current_user.doctor_profile.id)

    # Exclude appointments with "draft" status
    query = query.filter(models.Appointment.status != appointment_schemas.AppointmentStatus.draft.value)

    # Apply search filter if provided
    if search:
        # Filter appointments where the patient's full_name matches the search term (case-insensitive)
        query = query.filter(models.User.full_name.ilike(f"%{search}%"))

    # Support comma-separated status filters (e.g., "upcoming, refunded, ongoing")
    if filter_status:
        statuses = [s.strip().lower() for s in filter_status.split(",") if s.strip()]
        conditions = []
        for s in statuses:
            if s == "upcoming":
                conditions.append(
                    and_(
                        models.Appointment.status == appointment_schemas.AppointmentStatus.confirmed.value,
                        models.Appointment.appointment_date >= now.date()
                    )
                )
            elif s == "refunded":
                conditions.append(
                    models.Appointment.status == appointment_schemas.PaymentStatus.refunded.value
                )
            elif s == "ongoing":
                conditions.append(
                    models.Appointment.status == appointment_schemas.AppointmentStatus.ongoing.value
                )
            elif s == "pending":
                conditions.append(
                    and_(
                        models.Appointment.appointment_date >= now.date(),
                        models.Appointment.status == appointment_schemas.AppointmentStatus.pending.value
                    )
                )
            elif s == "completed":
                conditions.append(
                    models.Appointment.status == appointment_schemas.AppointmentStatus.completed.value
                )
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid status filter: {s}."
                )
        query = query.filter(or_(*conditions))

    # Custom ordering: We want appointments with statuses "refunded" and "completed" at last.
    status_order = case(
        (models.Appointment.status.in_(["ongoing", "confirmed", "pending"]), 1),
        (models.Appointment.status.in_(["refunded", "completed"]), 2),
        else_=3
    )

    # Order by custom status order, then by appointment date and from_time (both ascending)
    query = query.order_by(
        status_order,
        models.Appointment.appointment_date.asc(),
        models.Appointment.from_time.asc()
    )

    # Total count for pagination
    total = query.count()

    # Apply pagination
    appointments = query.offset((page - 1) * per_page).limit(per_page).all()

    # Format the response: Convert all date and time fields to Unix timestamps.
    formatted_appointments = []
    for appointment in appointments:
        from_time_hhmm = minutes_to_hhmm(appointment.from_time)
        to_time_hhmm = minutes_to_hhmm(appointment.to_time)

        # Explicitly set the time as 11:59PM if it is 00:00
        if to_time_hhmm == "00:00":
            to_time_hhmm = "23:59"
        dt_from_utc = datetime.combine(appointment.appointment_date, time(*map(int, from_time_hhmm.split(":"))))
        dt_to_utc = datetime.combine(appointment.appointment_date, time(*map(int, to_time_hhmm.split(":"))))

        # convert each appointment to the doctor’s local timezone
        dt_from_local = dt_from_utc.astimezone(doctor_tz)
        dt_to_local = dt_to_utc.astimezone(doctor_tz)


        appointment_date_ts = appointment.appointment_date.timestamp()
        from_time_ts = dt_from_local.timestamp()
        to_time_ts = dt_to_local.timestamp()
        created_at_ts = appointment.created_at.timestamp() if appointment.created_at else None

        if appointment.status == 'refunded' and appointment.cancel_reason:
            cancel_data = appointment_schemas.AppointmentCancel(cancelled_by="Doctor" if appointment.cancelled_by == current_user.id else "Patient", cancel_reason = appointment.cancel_reason)
        else:
            cancel_data = {}


        formatted_appointments.append(
            appointment_schemas.AppointmentItem(
                id=str(appointment.id),
                appointment_date=appointment_date_ts,
                from_time=from_time_ts,
                to_time=to_time_ts,
                duration=appointment.duration,
                status=appointment.status,
                payment_status=appointment.payment_status,
                patient=appointment_schemas.PatientDetails(
                    id=str(appointment.patient.id),
                    full_name=appointment.patient.user.full_name,
                    age=appointment.patient.age,
                    gender=appointment.patient.gender,
                    blood_group=appointment.patient.blood_group,
                    disease=appointment.patient.disease if appointment.patient.disease else {},
                    allergic=appointment.patient.allergic if appointment.patient.allergic else {},
                    profile_picture_url=(construct_url(appointment.patient.profile_picture)
                                           if appointment.patient.profile_picture else "")
                ),
                doctor=None,
                created_at=created_at_ts,
                appointment_amount=float(appointment.amount) if appointment.amount else 0.00,
                consultation_fee=appointment.consultation_fee if appointment.consultation_fee else 0,
                appointment_cancel=cancel_data
            )
        )

    logger.debug(f"Formatted appointments: {formatted_appointments}")
    response = {
        "appointments": formatted_appointments,
        "total": total,
        "page": page,
        "per_page": per_page
    }

    return appointment_schemas.AppointmentListResponse(**response)


@router.patch(
    "/doctor/{appointment_id}/status",
    summary="Update the status of an appointment (accept or reject)"
)
def update_appointment_status(
    appointment_id: str = Path(..., description="The ID of the appointment to update"),
    status_update: appointment_schemas.AppointmentStatusUpdateRequest = Body(..., description="Action to perform on the appointment"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(role_required("doctor"))
):
    """
    Allows a doctor to accept or reject a pending appointment.

    - **appointment_id**: UUID of the appointment.
    - **action**: 'accept' to confirm the appointment or 'reject' to refund it.
    """

    # Validate appointment_id format
    try:
        appointment_uuid = uuid.UUID(appointment_id)
    except ValueError:
        logger.error(f"Invalid appointment ID format: {appointment_id}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid appointment ID format."
        )

    # Fetch the appointment with related doctor profile
    appointment = db.query(models.Appointment).options(
        joinedload(models.Appointment.doctor).joinedload(models.DoctorProfile.user)
    ).join(models.DoctorProfile).filter(
        models.Appointment.id == appointment_uuid,
        models.DoctorProfile.user_id == current_user.id
    ).first()

    if not appointment:
        logger.warning(f"Appointment not found: {appointment_id} for doctor: {current_user.id}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Appointment not found."
        )

    if appointment.status != appointment_schemas.AppointmentStatus.pending.value:
        logger.info(
            f"Attempt to update appointment with invalid status: {appointment.status} for appointment_id: {appointment_id}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot update appointment with status '{appointment.status}'. Only 'pending' "
                   f"appointments can be updated."
        )

    # Determine the new status based on the action
    if status_update.action == appointment_schemas.AppointmentAction.accept:
        new_status = appointment_schemas.AppointmentStatus.confirmed.value
    elif status_update.action == appointment_schemas.AppointmentAction.reject:
        new_status = appointment_schemas.AppointmentStatus.refunded.value

    else:
        logger.error(f"Invalid action received: {status_update.action} for appointment_id: {appointment_id}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid action. Must be 'accept' or 'reject'."
        )

    # Update the appointment status
    appointment.status = new_status

    appointment.cancel_reason = status_update.cancel_reason
    appointment.cancelled_by = current_user.id

    try:
        db.add(appointment)
        db.commit()
    except SQLAlchemyError as e:
        db.rollback()
        logger.error(f"Database error while updating appointment {appointment_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while updating the appointment status."
        )
    except Exception as ex:
        db.rollback()
        logger.error(f"Unexpected error while updating appointment {appointment_id}: {ex}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred."
        )

    db.refresh(appointment)

    return {"success": True, "message": "Appointment Rejected"}



@router.get("/check_appointment_time", status_code=status.HTTP_200_OK)
async def check_appointment_time(response: Response, appointment_id: uuid.UUID, patient_tz: str, db: Session = Depends(get_db)):
    appointment = db.query(models.Appointment).filter(models.Appointment.id == appointment_id).first()
    if not appointment:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return {"error": "No Appointment found."}

    patient_tz = ZoneInfo(patient_tz)
    current_date_time = datetime.now(patient_tz)

    from_time_hhmm = minutes_to_hhmm(appointment.from_time)
    to_time_hhmm = minutes_to_hhmm(appointment.to_time)

    # explicitly set the time as 11:59 PM if it is 00:00
    if to_time_hhmm == "00:00":
        to_time_hhmm = "23:59"


    # Combine appointment date and times for comparison
    appointment_start_time = datetime.combine(appointment.appointment_date, time(*map(int, from_time_hhmm.split(":"))))
    appointment_end_time = datetime.combine(appointment.appointment_date, time(*map(int, to_time_hhmm.split(":"))))

    appointment_start_time = appointment_start_time.astimezone(patient_tz)
    appointment_end_time = appointment_end_time.astimezone(patient_tz)

    # Apply all the specific conditions
    if current_date_time < appointment_start_time:
        return {"chat": False, "audio": False, "video": False}

    if appointment_start_time <= current_date_time <= appointment_end_time:
        return {"chat": True, "audio": True, "video": True}

    if current_date_time > appointment_end_time:
        return {"chat": True, "audio": False, "video": False}

    return {"chat": False, "audio": False, "video": False}


@router.post(
    "/patient/cancel",
    summary="Cancel an appointment and initiate refund"
)
def cancel_appointment(
        response: Response,
        cancel_request: CancelAppointmentRequest,
        db: Session = Depends(get_db),
        current_user: models.User = Depends(role_required("patient"))
):
    """
    Allows a patient to cancel a confirmed appointment.

    This endpoint verifies that the appointment belongs to the patient, and if a completed payment exists,
    initiates a refund via Razorpay. The appointment status is then updated to "refunded".
    """
    # Validate appointment_id format
    try:
        appointment_uuid = uuid.UUID(cancel_request.appointment_id)
    except ValueError:
        logger.error(f"Invalid appointment ID format: {cancel_request.appointment_id}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid appointment ID format."
        )

    db.query(Notification).filter(Notification.target_id == current_user.id,
                                                         Notification.status == 'sent',
                                                         Notification.appointment_id == appointment_uuid).update({"status": "seen"})

    db.commit()
    # Fetch the appointment, ensuring it belongs to the current patient.
    appointment = (
        db.query(models.Appointment)
        .options(
            joinedload(models.Appointment.patient),
            joinedload(models.Appointment.doctor).joinedload(models.DoctorProfile.user),
            joinedload(models.Appointment.payments)
        )
        .filter(
            models.Appointment.id == appointment_uuid,
            models.Appointment.patient_id == current_user.patient_profile.id  # Ensure ownership
        )
        .first()
    )

    if not appointment:
        logger.warning(f"Appointment not found: {cancel_request.appointment_id} for patient: {current_user.id}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Appointment not found."
        )

    try:
        if cancel_request.refund_method == 'wallet':
            patient_wallet = current_user.wallet
            doctor_wallet = appointment.doctor.user.wallet
            if not patient_wallet or not doctor_wallet:
                response.status_code = status.HTTP_400_BAD_REQUEST
                return ApiResponse(success=False, error="No Wallet found.", status=400)

            amount = appointment.amount
            wallet_transaction = db.query(WalletTransaction).filter(WalletTransaction.wallet_id == doctor_wallet.id, WalletTransaction.appointment_id == appointment.id).first()

            try:
                # patient side transaction
                payment = models.Payment(
                    appointment_id=appointment.id,
                    amount=0,
                    payment_method='wallet',
                    payment_status="refund_completed",
                )
                db.add(payment)
                db.commit()
                create_wallet_transaction(
                    db, patient_wallet, float(amount), "Credit", appointment.id, payment.id, True
                )
                if wallet_transaction:
                    # doctor side transaction
                    create_wallet_transaction(
                        db, doctor_wallet, wallet_transaction.amount, "Debit", appointment.id, None, None)
                    wallet_transaction.is_paid = None
                    db.add(wallet_transaction)
            except Exception as e:
                logger.error(f"{str(e.args)}")
                response.status_code = status.HTTP_400_BAD_REQUEST
                return ApiResponse(success=False, error="Error occured while initiating refund.", status=500)

        else:
            refund = razorpay_service.refund_payment(str(appointment.payments[0].razorpay_payment_id), appointment.payments[0].amount * 100)
            if not refund:
                response.status_code = status.HTTP_400_BAD_REQUEST
                return ApiResponse(success=False, error="Error while refunding payment", status=400)
            payment = models.Payment(
                appointment_id=appointment.id,
                amount=appointment.payments[0].amount,
                payment_method='razorpay',
                payment_status="refund_completed",
                razorpay_payment_id=appointment.payments[0].razorpay_payment_id,
                razorpay_order_id=appointment.payments[0].razorpay_order_id
            )
            db.add(payment)
            db.commit()

        if appointment.status != "refunded":
            appointment.status = "refunded"
        appointment.payment_status = "refunded"

        if not appointment.cancel_reason and not appointment.cancelled_by:
            appointment.cancel_reason = cancel_request.cancel_reason
            appointment.cancelled_by = current_user.id
        elif not appointment.admin_note:
            appointment.cancel_by_doctor = True
        appointment.refund_completed = True
        db.add(appointment)

        db.commit()

    except SQLAlchemyError as e:
        db.rollback()
        logger.error(f"Database error while updating appointment {cancel_request.appointment_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while updating the appointment status."
        )
    except Exception as ex:
        db.rollback()
        logger.error(f"Unexpected error while updating appointment {cancel_request.appointment_id}: {ex}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred."
        )


    return ApiResponse(success=True, message="Appointment cancelled and amount refunded")


@router.get("/terminate-session", status_code=status.HTTP_200_OK)
def terminate_booking_session(
        response: Response,
        appointment_id: str ,
        db: Session = Depends(get_db),
        current_user: models.User = Depends(role_required("patient"))
):
    appointment = db.query(Appointment).filter(Appointment.id == appointment_id, Appointment.patient_id == current_user.patient_profile.id).first()

    if not appointment:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return ApiResponse(success=False, status=400, error="Appointment not found")
    if appointment.status != 'draft':
        response.status_code = status.HTTP_400_BAD_REQUEST
        return ApiResponse(success=False, status=400, error="Appointment could not be cancelled as it is not in draft status.")

    db.delete(appointment)
    db.commit()
    return ApiResponse(success=True, status=200,
                       message="Appointment deleted.")


@router.post("/raise-dispute", status_code=status.HTTP_200_OK)
def dispute_appointment(
        request: DisputeAppointmentRequest,
        response: Response,
        db: Session = Depends(get_db),
        current_user: models.User = Depends(role_required("patient"))
):
    appointment = db.query(Appointment).filter(
        Appointment.id == request.appointment_id,
        Appointment.patient_id == current_user.patient_profile.id
    ).first()

    if not appointment:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return ApiResponse(success=False, status=400, error="Appointment not found")
    if appointment.status == 'in_dispute':
        response.status_code = status.HTTP_400_BAD_REQUEST
        return ApiResponse(success=False, status=400, error="Appointment already in dispute.")
    if appointment.admin_note:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return ApiResponse(success=False, status=400, error="Already dispute has been raised.")
    appointment.status = "in_dispute"
    appointment.dispute_reason = request.reason
    db.commit()

    # fetch super admin user to send the notification
    chat_members = db.query(User).filter(User.role.in_(["emp_admin", "super_admin"])).all()
    for member in chat_members:
        NotificationService.create_notification(
            db, from_user_id=current_user.id, target_id=member.id,
            target_type="dispute_appointment", title="Dispute Message", message=f"Patient {appointment.patient.user.full_name.capitalize()} has raised a dispute regarding one of their appointments.", appointment_id=appointment.id
        )

    return ApiResponse(success=True, status=200, message="Appointment marked as in dispute.")
