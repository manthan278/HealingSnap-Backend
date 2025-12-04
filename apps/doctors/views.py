import uuid

from fastapi import APIRouter, Depends, HTTPException, status, Query, Path, Response, Form, UploadFile, File
from sqlalchemy.orm import Session, joinedload
from typing import List, Optional
from sqlalchemy import func, desc, and_, or_
from decimal import Decimal, InvalidOperation
from collections import defaultdict

from ..appointment.schemas import AppointmentStatus
from ..auth.dependencies import role_required
from apps.core.utils.datetime_utils import convert_time_to_minutes, convert_time_string_to_time, minutes_to_hhmm, \
    appointment_date_timestamp
from ..auth.token import decode_access_token
from ..config import settings
from ..constants import ALLOWED_IMAGE_TYPES
from ..core.response import ApiResponse
from ..core.utils.base_utils import get_doctor_full_name, save_upload_file, appointment_conflicts_with_holiday
from ..core.utils.wallet_utils import calculate_payable_amount
from ..core.wallet_models import Wallet, WalletTransaction
from ..database import get_db
from .. import models, schemas
from . import schemas as doctor_schemas
from .utils import generate_time_slots, get_next_available_date, construct_url
from .constants import PLATFORM_FEE_PERCENTAGE, BOOKING_FEE, GST_PERCENTAGE
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from datetime import datetime, date, time, timedelta, timezone

from ..models import DoctorProfile, Appointment, PatientProfile, DoctorBankAccount
from ..services.razor_pay import razorpay_service

router = APIRouter()

def is_overlapping(db: Session, doctor_id: uuid.UUID, day: str, from_dt: int, to_dt: int, local_tz: ZoneInfo) -> bool:

    overlapping = db.query(models.DoctorAvailability).filter(
        models.DoctorAvailability.doctor_id == doctor_id,
        models.DoctorAvailability.day_of_week == day,
        or_(
            and_(
                models.DoctorAvailability.from_time <= from_dt,
                models.DoctorAvailability.to_time > to_dt
            ),
            and_(
                models.DoctorAvailability.from_time < from_dt,
                models.DoctorAvailability.to_time >= to_dt
            ),
            and_(
                models.DoctorAvailability.from_time >= from_dt,
                models.DoctorAvailability.to_time <= to_dt
            )
        )
    ).first()
    return overlapping is not None


@router.post(
    "/availability",
    response_model=doctor_schemas.WeeklyAvailabilityResponse,
    status_code=status.HTTP_201_CREATED
)
def set_doctor_availability(
    weekly_availability: doctor_schemas.WeeklyAvailability,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(role_required("doctor"))
):
    """
    Set or update the doctor's weekly availability.

    The incoming session times (from_time and to_time) are provided (by the frontend)
    together with a local_timezone. Although the Pydantic validators convert them to UTC,
    here we convert them back into the doctor’s local timezone (for validation) and then
    store them in UTC.
    """
    # Ensure the doctor's profile is completed
    if not current_user.profile_completed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Profile onboarding incomplete. Please complete your profile before setting availability."
        )

    # Extract values from the request
    duration = weekly_availability.duration
    availability_list = weekly_availability.availabilities
    holiday_dates = weekly_availability.holiday_dates
    consultation_fee = weekly_availability.consultation_fee

    if consultation_fee is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Consultation fee is required when setting availability."
        )

    try:
        consultation_fee_decimal = Decimal(str(consultation_fee))
        if consultation_fee_decimal < 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Consultation fee must be non-negative."
            )
    except (InvalidOperation, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid consultation fee format."
        )

    doctor_tz = ZoneInfo(current_user.timezone) if current_user.timezone else ZoneInfo("Asia/Kolkata")

    is_availability = False

    for day_entry in availability_list:
        day = day_entry.day_of_week
        sessions = day_entry.sessions

        for idx, session in enumerate(sessions, start=1):
            new_from_time = convert_time_string_to_time(session.from_time)
            new_to_time = convert_time_string_to_time(session.to_time)

            new_from_time_minutes = convert_time_to_minutes(new_from_time)
            new_to_time_minutes = convert_time_to_minutes(new_to_time)


            # Check for overlapping sessions (using local times for comparison)
            if is_overlapping(db, current_user.id, day, new_from_time_minutes, new_to_time_minutes, doctor_tz):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Session {idx} on {day} (from {new_from_time} to {new_to_time}) overlaps with an existing session."
                )

            # Check for duplicate availability. Compare local time portions.
            existing = db.query(models.DoctorAvailability).filter(
                and_(
                    models.DoctorAvailability.doctor_id == current_user.id,
                    models.DoctorAvailability.day_of_week == day,
                    models.DoctorAvailability.from_time == new_from_time_minutes,
                    models.DoctorAvailability.to_time == new_to_time_minutes,
                    models.DoctorAvailability.duration == duration,
                    models.DoctorAvailability.is_active == True
                )
            ).first()

            if existing:
                continue  # Skip if duplicate exists

            new_availability = models.DoctorAvailability(
                doctor_id=current_user.id,
                day_of_week=day,
                from_time_display=new_from_time,
                to_time_display=new_to_time,
                duration=duration,
                is_active=True,
                session_order=int(idx)
            )
            db.add(new_availability)

        is_availability = True

    # Handle Holidays
    if holiday_dates:
        for holiday in holiday_dates:
            existing_holiday = db.query(models.DoctorHoliday).filter(
                models.DoctorHoliday.doctor_id == current_user.doctor_profile.id,
                models.DoctorHoliday.holiday_date == holiday
            ).first()
            if existing_holiday:
                continue
            else:
                new_holiday = models.DoctorHoliday(
                    doctor_id=current_user.doctor_profile.id,
                    holiday_date=holiday
                )
                db.add(new_holiday)

    # Set the consultation fee on the doctor profile
    if consultation_fee is not None:
        try:
            current_user.doctor_profile.consultation_fee = consultation_fee_decimal
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Error setting consultation fee: {str(e)}"
            )

    try:
        if is_availability:
            current_user.availability_set = True
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"An error occurred while updating availability: {str(e)}"
        )

    return {"message": "Availability saved successfully"}


@router.put(
    "/edit-availability",
    status_code=status.HTTP_200_OK
)
def edit_doctor_availability(
    response: Response,
    weekly_availability: doctor_schemas.WeeklyAvailability,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(role_required("doctor"))
):
    """
    Edit (replace) the doctor's weekly availability.

    This endpoint deletes all existing availabilities and holidays for the doctor
    and then inserts the new sessions from the payload. The incoming session times
    are provided in UTC (after Pydantic conversion) along with the local timezone.
    """
    # Ensure the doctor's profile is completed
    if not current_user.profile_completed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Profile onboarding incomplete. Please complete your profile before editing availability."
        )

    # Extract values from the request
    duration = weekly_availability.duration
    availability_list = weekly_availability.availabilities
    holiday_dates = weekly_availability.holiday_dates
    consultation_fee = weekly_availability.consultation_fee
    if consultation_fee is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Consultation fee is required when setting availability."
        )

    try:
        consultation_fee_decimal = Decimal(str(consultation_fee))
        if consultation_fee_decimal < 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Consultation fee must be non-negative."
            )
    except (InvalidOperation, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid consultation fee format."
        )

    # Determine the doctor's timezone (defaulting to 'Asia/Kolkata' if not set)
    doctor_tz = ZoneInfo(weekly_availability.local_timezone) if weekly_availability.local_timezone else ZoneInfo(current_user.timezone)
    #
    # --- Remove existing availabilities ---
    db.query(models.DoctorAvailability).filter(
        models.DoctorAvailability.doctor_id == current_user.id
    ).delete(synchronize_session=False)

    # --- Insert new availabilities ---
    for day_entry in availability_list:
        day = day_entry.day_of_week
        sessions = day_entry.sessions

        for idx, session in enumerate(sessions, start=1):

            # The session times are provided in UTC.
            new_from_time = convert_time_string_to_time(session.from_time)
            new_to_time = convert_time_string_to_time(session.to_time)

            new_from_time_minutes = convert_time_to_minutes(new_from_time)
            new_to_time_minutes = convert_time_to_minutes(new_to_time)


            # Check for overlapping sessions (using local times for comparison)
            if is_overlapping(db, current_user.id, day, new_from_time_minutes, new_to_time_minutes, doctor_tz):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Session {idx} on {day} (from {new_from_time} to {new_to_time}) overlaps with an existing session. "

                    )
                )

            new_availability = models.DoctorAvailability(
                doctor_id=current_user.id,
                day_of_week=day,
                from_time_display=new_from_time,
                to_time_display=new_to_time,
                duration=duration,
                is_active=True,
                session_order=idx
            )
            db.add(new_availability)

    # ----------------------- Remove existing holidays and add the new ones ------------------------------
    if current_user.doctor_profile:
        appointments = db.query(Appointment).filter(
            Appointment.doctor_id == current_user.doctor_profile.id,
            Appointment.status.in_([
                AppointmentStatus.ongoing.value, AppointmentStatus.pending.value, AppointmentStatus.confirmed.value
            ])).all()
        conflicting_holidays = set()
        conflicting_appointments = []
        for appointment in appointments:
            conflicting_date = appointment_conflicts_with_holiday(appointment, holiday_dates, doctor_tz)
            if conflicting_date:
                conflicting_holidays.add(conflicting_date)
                conflicting_appointments.append(appointment)
        if conflicting_holidays and not weekly_availability.cancel_appointments:
            response.status_code = status.HTTP_400_BAD_REQUEST
            return ApiResponse(
                success=False,
                status=400,
                error="You already have appointments on your holiday dates",
                appointment_dates=list(conflicting_holidays)
            )

        else:
            for appointment in conflicting_appointments:
                appointment.status = AppointmentStatus.refunded.value
                appointment.cancel_reason = "Doctor Not Available"
                appointment.cancelled_by = current_user.id
                db.add(appointment)

        # Clear old holidays for this doctor
        db.query(models.DoctorHoliday).filter(
            models.DoctorHoliday.doctor_id == current_user.doctor_profile.id
        ).delete(synchronize_session=False)

        # Insert new holidays
        for holiday in holiday_dates:
            new_holiday = models.DoctorHoliday(
                doctor_id=current_user.doctor_profile.id,
                holiday_date=holiday
            )
            db.add(new_holiday)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Doctor profile not found."
        )

    # ------------------------ Update the consultation fee on the doctor's profile ------------------------
    try:
        current_user.doctor_profile.consultation_fee = consultation_fee_decimal
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error setting consultation fee: {str(e)}"
        )

    # Mark that availability has been set
    current_user.availability_set = True

    try:
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"An error occurred while updating availability: {str(e)}"
        )

    return {"message": "Availability updated successfully"}


def next_occurrence(target_day: str, current_date: date) -> date:
    """
    Given a target day name (e.g., 'Monday') and the current date,
    return the date of the next occurrence of that day.
    If today is the target day, it returns today.
    """
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    target_index = days.index(target_day)
    current_index = current_date.weekday()  # Monday = 0
    days_ahead = (target_index - current_index) % 7
    return current_date if days_ahead == 0 else current_date + timedelta(days=days_ahead)


@router.get(
    "/availability",
    response_model=doctor_schemas.GetDoctorAvailabilityResponse,
    status_code=status.HTTP_200_OK,
    summary="Get all availabilities for the current doctor"
)
def get_doctor_availability(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(role_required("doctor"))
):
    """
    Retrieve all weekly availability sessions and holiday dates for the current doctor,
    along with the consultation fee from the doctor’s profile. The session times
    (from_time and to_time) are returned as Unix timestamps in the doctor’s local timezone.

    If more than one session exists on the same day, a "session_order" field is added
    to indicate the order (first, second, etc.) based on the local start time.
    """
    # Query the doctor's availability sessions.
    availabilities = db.query(models.DoctorAvailability).filter(
        models.DoctorAvailability.doctor_id == current_user.id
    ).all()

    # Ensure doctor profile exists (for consultation fee and holidays)
    if not current_user.doctor_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Doctor profile not found."
        )
    # Query the doctor's holidays.
    holidays = db.query(models.DoctorHoliday).filter(
        models.DoctorHoliday.doctor_id == current_user.doctor_profile.id
    ).all()

    # Group sessions by day_of_week.
    availabilities_data = defaultdict(list)

    for avail in availabilities:
        day = avail.day_of_week
        # Build a session dictionary.
        duration = avail.duration
        session_dict = {
            "id": avail.id,
            "is_active": avail.is_active,
            "from_time": minutes_to_hhmm(avail.from_time),
            "to_time": minutes_to_hhmm(avail.to_time),
            "session_order": avail.session_order
        }
        availabilities_data[day].append(session_dict)


    response = {
        "availabilities": availabilities_data,
        "holidays": holidays,
        "duration": duration,
        "consultation_fee": current_user.doctor_profile.consultation_fee or 0
    }
    return response


@router.delete(
    "/holidays",
    response_model=dict,
    status_code=status.HTTP_200_OK,
    summary="Delete multiple holidays by timestamps"
)
def delete_doctor_holidays(
        holiday_timestamps: List[float] = Query(
            ...,
            description="List of holiday timestamps (in seconds since epoch) provided in the doctor's device local timezone"
        ),
        db: Session = Depends(get_db),
        current_user: models.User = Depends(role_required("doctor"))
):
    """
    Delete one or more doctor's holidays.

    Each holiday is provided as a Unix timestamp (in seconds) in the doctor's device local timezone.
    The endpoint converts each timestamp to a local date (using the doctor's timezone) and then deletes
    any holiday records that match those dates. The holidays are stored in UTC format in the database.
    """
    # Ensure the current doctor has a doctor_profile.
    if not current_user.doctor_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Doctor profile not found."
        )

    doctor_tz = ZoneInfo(current_user.timezone) if current_user.timezone else ZoneInfo("Asia/Kolkata")

    # Convert each provided timestamp to the corresponding local date.
    holiday_dates = set()
    for ts in holiday_timestamps:
        dt_local = datetime.fromtimestamp(ts, tz=doctor_tz)
        holiday_dates.add(dt_local.date())

    if not holiday_dates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No valid holiday dates provided."
        )

    # Delete holiday records that match any of the computed dates.
    delete_query = db.query(models.DoctorHoliday).filter(
        models.DoctorHoliday.doctor_id == current_user.doctor_profile.id,
        models.DoctorHoliday.holiday_date.in_(holiday_dates)
    )
    deleted_count = delete_query.delete(synchronize_session=False)

    try:
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"An error occurred while deleting the holidays: {str(e)}"
        )

    return {
        "message": f"Deleted {deleted_count} holiday(s) for dates: {list(holiday_dates)}"
    }


@router.get(
    "/{doctor_profile_id}/availability",
    response_model=doctor_schemas.AvailableSlotsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get available slots for a doctor on a specific date",
    description="Retrieve all available consultation slots for a doctor on a given date, considering their availability and holidays."
)
def get_doctor_available_slots(
    doctor_profile_id: uuid.UUID = Path(..., description="UUID of the doctor's profile"),
    query_date: str = Query(..., alias="timestamp",
                            description="Unix timestamp representing the date for which availability is requested"),
    patient_tz: str = Query(..., alias="patient_tz",
                            description="Patient timezone"),
    first_slot_time: Optional[str] = Query(None, alias="first_slot_time",
                            description="First time of slot"),
    day_of_week: Optional[str] = Query(None, alias="day_of_week"),
    day_string: Optional[str] = Query(None, alias="day_string"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(role_required("patient"))
):
    doctor_profile = db.query(models.DoctorProfile).filter(
        models.DoctorProfile.id == doctor_profile_id
    ).first()
    if not doctor_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Doctor profile not found."
        )

    if hasattr(doctor_profile, "user") and doctor_profile.user:
        doctor_user = doctor_profile.user
    else:
        user_id = doctor_profile.user_id
        doctor_user = db.query(models.User).filter(models.User.id == user_id).first() if user_id else None

    try:
        doctor_tz = ZoneInfo(doctor_user.timezone) if doctor_user and doctor_user.timezone else ZoneInfo("UTC")
        patient_tz = ZoneInfo(patient_tz) if patient_tz else ZoneInfo("UTC")
    except ZoneInfoNotFoundError:
        doctor_tz = ZoneInfo("Asia/Kolkata")
        patient_tz = ZoneInfo("Asia/Kolkata")

    # timezone handling
    query_date = float(query_date)

    query_datetime_patient = datetime.fromtimestamp(query_date, tz=patient_tz)
    query_date_patient = query_datetime_patient.date()
    query_day_of_week = query_datetime_patient.strftime("%A")
    if day_of_week and query_day_of_week.lower() == day_of_week.lower():
        if first_slot_time:
            first_slot_hour, first_slot_min, first_slot_sec = map(int, first_slot_time.split(":"))
            if first_slot_hour == "00:00" and first_slot_min == "00:00":
                first_slot_min = "00:02"
            query_datetime_patient = datetime.combine(query_date_patient, time(first_slot_hour, first_slot_min, first_slot_sec), tzinfo=patient_tz)

            query_datetime_doctor = query_datetime_patient.astimezone(doctor_tz)
    else:
        query_datetime_doctor = query_datetime_patient.astimezone(doctor_tz)

    query_date_converted = query_datetime_doctor.date()


    # Check if the requested date is a holiday for the doctor
    holidays = db.query(models.DoctorHoliday).filter(
        models.DoctorHoliday.doctor_id == doctor_profile_id,
    ).all()


    user_id = doctor_user.id if doctor_user else None
    availabilities = db.query(models.DoctorAvailability).filter(
        models.DoctorAvailability.doctor_id == user_id,
        models.DoctorAvailability.is_active == True

    ).all()
    if not availabilities:
        requested_date_ts = datetime.combine(query_date_converted, time.min, tzinfo=patient_tz).timestamp()
        return doctor_schemas.AvailableSlotsResponse(
            requested_date=requested_date_ts,
            duration=0,
            slots=[]
        )

    durations = set([availability.duration for availability in availabilities])
    if len(durations) > 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Multiple durations found in availabilities. Cannot determine a single duration for available slots."
        )
    duration = durations.pop()
    # fetching old appointments of doctor
    appointments = db.query(models.Appointment).filter(
        models.Appointment.doctor_id == doctor_profile_id,
        models.Appointment.status.in_(["draft", "pending", "confirmed", "ongoing"])
    ).all()

    booked_slots = set()
    for appointment in appointments:
        from_time_hhmm = minutes_to_hhmm(appointment.from_time)
        to_time_hhmm = minutes_to_hhmm(appointment.to_time)

        # Explicitly set the time as 11:59PM if it is 00:00
        if to_time_hhmm == "00:00":
            to_time_hhmm = "23:59"
        booked_from = datetime.combine(appointment.appointment_date, time(*map(int, from_time_hhmm.split(":"))))
        booked_to = datetime.combine(appointment.appointment_date, time(*map(int, to_time_hhmm.split(":"))))
        booked_from = booked_from.astimezone(doctor_tz)
        booked_to = booked_to.astimezone(doctor_tz)

        if booked_from.date() == query_date_converted:
            booked_slots.add((booked_from, booked_to))
    available_slots = []
    now_patient_local = datetime.now(patient_tz)
    for availability in availabilities:
        if not query_date_converted.strftime('%A') == availability.day_of_week:
            for i in range(1, 8):
                next_date = query_date_converted + timedelta(days=i)
                if i == 1:
                    previous_date = query_date_converted - timedelta(days=i)
                    if previous_date.strftime('%A') == availability.day_of_week:
                        doctor_date = previous_date
                        break
                if next_date.strftime('%A') == availability.day_of_week:
                    doctor_date = next_date
                    break
        else:
            doctor_date = query_date_converted
        if holidays:
            if not doctor_date in [holiday.holiday_date for holiday in holidays]:
                from_time_hhmm = minutes_to_hhmm(availability.from_time)
                to_time_hhmm = minutes_to_hhmm(availability.to_time)
                # explicitly set the time as 11:59 PM if it is 00:00
                if to_time_hhmm == "00:00":
                    to_time_hhmm = "23:59"

                # Convert to doctor's timezone datetime
                start_dt_local = datetime.combine(doctor_date , time(*map(int, from_time_hhmm.split(":"))), tzinfo=doctor_tz)
                end_dt_local = datetime.combine(doctor_date  , time(*map(int, to_time_hhmm.split(":"))), tzinfo=doctor_tz)
                # Generate slots in doctor's timezone
                slots = generate_time_slots(start_dt_local, end_dt_local, int(availability.duration))
                for slot_start in slots:
                    slot_end = slot_start + timedelta(minutes=int(availability.duration))
                    if any(booked_start < slot_end and booked_end > slot_start for booked_start, booked_end in
                           booked_slots):
                        continue
                    slot_start_patient_tz = slot_start.astimezone(patient_tz)

                    if slot_start_patient_tz < now_patient_local:
                        continue


                    if slot_start_patient_tz.date() == query_datetime_patient.date():
                            available_slots.append(slot_start_patient_tz.timestamp())
        else:
            from_time_hhmm = minutes_to_hhmm(availability.from_time)
            to_time_hhmm = minutes_to_hhmm(availability.to_time)
            # explicitly set the time as 11:59 PM if it is 00:00
            if to_time_hhmm == "00:00":
                to_time_hhmm = "23:59"

            # Convert to doctor's timezone datetime
            start_dt_local = datetime.combine(doctor_date, time(*map(int, from_time_hhmm.split(":"))), tzinfo=doctor_tz)
            end_dt_local = datetime.combine(doctor_date, time(*map(int, to_time_hhmm.split(":"))), tzinfo=doctor_tz)
            # Generate slots in doctor's timezone
            slots = generate_time_slots(start_dt_local, end_dt_local, int(availability.duration))
            for slot_start in slots:
                slot_end = slot_start + timedelta(minutes=int(availability.duration))
                if any(booked_start < slot_end and booked_end > slot_start for booked_start, booked_end in
                       booked_slots):
                    continue
                slot_start_patient_tz = slot_start.astimezone(patient_tz)

                if slot_start_patient_tz < now_patient_local:
                    continue
                if slot_start_patient_tz.date() == query_datetime_patient.date():
                    available_slots.append(slot_start_patient_tz.timestamp())


    available_slots = sorted(list(set(available_slots)))
    requested_date_ts = datetime.combine(query_date_converted, time.min, tzinfo=patient_tz).timestamp()
    return doctor_schemas.AvailableSlotsResponse(
        requested_date=requested_date_ts,
        duration=duration,
        slots=available_slots
    )


@router.get("/listing", response_model=doctor_schemas.DoctorListResponse)
def get_doctors_by_specialization(
        specialization: Optional[List[str]] = Query(
            None,
            description="List of specializations to filter by (e.g., 'psychologist', 'psychiatrist'). "
                        "If cleared, all doctors are returned."
        ),
        db: Session = Depends(get_db),
        page: int = Query(1, ge=1, description="Page number"),
        per_page: int = Query(20, ge=1, le=100, description="Number of doctors per page"),
        qualifications: Optional[List[str]] = Query(None, description="List of qualifications to filter by"),
        search: Optional[str] = Query(None, description="Search term for doctor's name or specialization"),
        current_user: models.User = Depends(role_required("patient"))
):
    """
    Retrieve a paginated list of doctors filtered by specializations, qualifications, and search term.

    - **specialization**: List of specializations to filter by (e.g., ["psychologist", "psychiatrist"]).
      If not provided, all doctors are returned.
    - **page**: The page number for pagination.
    - **per_page**: The number of doctors to return per page.
    - **qualifications**: (Optional) List of qualifications to filter doctors by.
    - **search**: (Optional) Search term to filter doctors by full name or specialization.
    - **current_user**: The currently authenticated user (must be a patient).
    """
    # Apply specialization filtering if the list is provided and nonempty.
    if specialization and len(specialization) > 0:
        # Normalize each specialization to lowercase.
        normalized_specs = [s.lower().strip() for s in specialization if s.strip()]
        # Build an OR condition for all provided specializations.
        spec_filter = or_(*[
            models.DoctorProfile.specialization.ilike(f"%{spec}%")
            for spec in normalized_specs
        ])
    else:
        spec_filter = True  # No specialization filtering; return all doctors

    # Subquery to calculate average ratings per doctor.
    avg_ratings_subquery = (
        db.query(
            models.DoctorReview.doctor_id,
            func.avg(models.DoctorReview.rating).label("average_rating")
        )
        .group_by(models.DoctorReview.doctor_id)
        .subquery()
    )

    # Main query to fetch doctors along with their average ratings.
    doctors_query = (
        db.query(
            models.DoctorProfile,
            func.coalesce(avg_ratings_subquery.c.average_rating, 0).label("average_rating")
        )
        .outerjoin(avg_ratings_subquery, models.DoctorProfile.id == avg_ratings_subquery.c.doctor_id)
        .join(models.DoctorProfile.user).join(DoctorBankAccount)  # Explicit join to User table.
        .options(
            joinedload(models.DoctorProfile.user).joinedload(models.User.availabilities),
            joinedload(models.DoctorProfile.reviews),
            joinedload(models.DoctorProfile.holidays)
        )
        .filter(
            spec_filter,
            models.DoctorProfile.is_verified == True,
            models.User.profile_completed == True,
            models.User.availability_set == True,
            models.User.is_active == True
        )
    )

    # Apply qualifications filter if provided.
    if qualifications:
        qualifications = [q.lower().strip() for q in qualifications if q.strip()]
        for qualification in qualifications:
            doctors_query = doctors_query.filter(
                func.lower(models.DoctorProfile.qualifications).like(f"%{qualification}%")
            )

    # Apply search filter if provided.
    if search:
        search_term = f"%{search.lower()}%"
        doctors_query = doctors_query.filter(
            or_(
                func.lower(models.User.full_name).like(search_term),
                func.lower(models.DoctorProfile.specialization).like(search_term)
            )
        )

    # Order by average rating (descending), then by consultation fee (ascending) as tie-breaker.
    doctors_query = doctors_query.order_by(
        desc("average_rating"),
        models.DoctorProfile.consultation_fee.asc()
    )

    total_doctors = doctors_query.count()
    doctors = doctors_query.offset((page - 1) * per_page).limit(per_page).all()
    if not doctors:
        raise HTTPException(
            status_code=400,
            detail="No doctors found with the specified specialization and criteria."

        )

    response = [
        doctor_schemas.DoctorResponse(
            id=str(doctor.DoctorProfile.id),
            full_name=get_doctor_full_name(doctor.DoctorProfile.user) if doctor.DoctorProfile.user else None,
            specialization=[spec.strip() for spec in doctor.DoctorProfile.specialization.split(",")]
            if doctor.DoctorProfile.specialization else [],
            qualifications=[q.strip() for q in doctor.DoctorProfile.qualifications.split(",")]
            if doctor.DoctorProfile.qualifications else [],
            average_rating=float(doctor.average_rating),
            experience=doctor.DoctorProfile.experience,
            languages_spoken=[lang.strip() for lang in doctor.DoctorProfile.languages_spoken.split(",")]
            if doctor.DoctorProfile.languages_spoken else [],
            consultation_fee=float(
                doctor.DoctorProfile.consultation_fee) if doctor.DoctorProfile.consultation_fee else 0.00,
            profile_picture_url=construct_url(doctor.DoctorProfile.profile_picture)
            if doctor.DoctorProfile.profile_picture else "",
            about=doctor.DoctorProfile.about if doctor.DoctorProfile.about else ""
        )
        for doctor in doctors
    ]

    return doctor_schemas.DoctorListResponse(
        doctors=response,
        total=total_doctors,
        page=page,
        per_page=per_page
    )


@router.get("/doctors/{doctor_id}", response_model=doctor_schemas.DoctorProfileResponse)
def view_doctor_profile(
        doctor_id: str,
        patient_tz: str,
        db: Session = Depends(get_db),
        current_user: models.User = Depends(role_required("patient"))
):
    """
      Retrieve a detailed doctor's profile, including all related data and average rating.

      - **doctor_id**: The UUID of the doctor to retrieve.
      - **current_user**: The currently authenticated user (must be a patient).
    """

    # Validate the UUID format of doctor_id
    try:
        doctor_id = uuid.UUID(doctor_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid doctor ID format.")

    # Fetch the doctor profile with related user and reviews
    doctor = (
        db.query(models.DoctorProfile)
        .options(
            joinedload(models.DoctorProfile.user)  # Eagerly load User
            .joinedload(models.User.availabilities),  # Then eagerly load Availabilities via User
            joinedload(models.DoctorProfile.reviews),  # Eagerly load Reviews
            joinedload(models.DoctorProfile.holidays)  # Eagerly load Holidays
        )
        .filter(models.DoctorProfile.id == doctor_id)
        .first()
    )
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Doctor not found."
        )

    # Ensure the doctor has completed their profile and set availability
    if not (doctor.user.profile_completed and doctor.user.availability_set):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Doctor's profile is incomplete or availability is not set."
        )


    # Determine the doctor's local timezone (default to Asia/Kolkata if not set)
    try:
        if doctor.user and doctor.user.timezone:
            doctor_tz = ZoneInfo(doctor.user.timezone)
        else:
            doctor_tz = ZoneInfo("Asia/Kolkata")
    except ZoneInfoNotFoundError:
        doctor_tz = ZoneInfo("Asia/Kolkata")


    # Calculate average rating
    average_rating = db.query(
        func.coalesce(func.avg(models.DoctorReview.rating), 0)
    ).filter(
        models.DoctorReview.doctor_id == doctor_id
    ).scalar()

    # Profile Picture URL
    profile_picture_url = construct_url(doctor.profile_picture) if doctor.profile_picture else ""

    # Video URL
    video_url = construct_url(doctor.video_path) if doctor.video_path else ""

    # Certifications URLs
    if doctor.certification:
        certifications_urls = [
            construct_url(cert.strip()) for cert in doctor.certification.split(",") if cert.strip()
        ]
    else:
        certifications_urls = []

    # Proof of Qualifications URLs
    if doctor.proof_of_qualifications:
        proof_of_qualifications_urls = [
            construct_url(pq.strip()) for pq in doctor.proof_of_qualifications.split(",") if pq.strip()
        ]
    else:
        proof_of_qualifications_urls = []

    # Calculate the next available date
    next_available_date, first_slot_time, day_of_week = get_next_available_date(db, doctor, patient_tz)



    # Convert reviews created_at from UTC to doctor's local timezone and get Unix timestamps.
    formatted_reviews = []
    for review in doctor.reviews:
        created_at_local_ts = None
        if review.created_at:
            # Assume review.created_at is stored in UTC.
            created_at_local_ts = review.created_at.replace(tzinfo=timezone.utc).astimezone(doctor_tz).timestamp()
        appointment_date, from_time, _ = appointment_date_timestamp(review.appointment, doctor_tz)
        appointment_details = {'appointment_id': review.appointment_id, 'from_time': from_time}

        formatted_reviews.append(
            doctor_schemas.DoctorReviewResponse(
                id=review.id,
                patient_id=review.patient_id,
                doctor_id=review.doctor_id,
                patient_name=review.patient.user.full_name,
                doctor_name=get_doctor_full_name(review.doctor.user),
                profile_picture_url=construct_url(review.patient.profile_picture),
                rating=review.rating,
                feedback=review.feedback,
                created_at=created_at_local_ts,
                appointment=appointment_details
            )
        )
        if len(formatted_reviews) == 2:
            break

    # Prepare the response
    doctor_response = doctor_schemas.DoctorProfileResponse(
        id=doctor.id,
        user=doctor.user,
        specialization=doctor.specialization.split(",") if doctor.specialization else [],
        qualifications=doctor.qualifications.split(",") if doctor.qualifications else [],
        consultation_fee=float(doctor.consultation_fee) if doctor.consultation_fee else 0.00,
        experience=doctor.experience,
        languages_spoken=doctor.languages_spoken.split(",") if doctor.languages_spoken else [],
        average_rating=round(float(average_rating), 2),
        about=doctor.about if doctor.about else "",
        reviews=formatted_reviews,
        profile_picture_url=profile_picture_url,
        video_url=video_url,
        certifications_urls=certifications_urls,
        proof_of_qualifications_urls=proof_of_qualifications_urls,
        next_available_date=next_available_date,
        first_slot_time=str(first_slot_time),
        day_of_week=day_of_week
    )
    return doctor_response


@router.post(
    "/calculate-charges",
    status_code=status.HTTP_200_OK,
    summary="Calculate total charges for booked slots",
    description="Calculate the total amount payable based on booked slots, including platform fee, booking fee, and GST."
)
def calculate_total_charges(
        response: Response,
        charge_request: doctor_schemas.CalculateChargesRequest,
        db: Session = Depends(get_db),
        current_user: models.User = Depends(role_required("patient"))
):
    """
    Calculate the total charges for a consolidated appointment based on provided slot timings and doctor's
    consultation fee.

    The booking date and slot timings are interpreted in the user's local timezone (from the User table)
    and then converted to UTC for further processing.
    """
    patient_tz = ZoneInfo(charge_request.patient_tz) if charge_request.patient_tz else ZoneInfo("UTC")
    booking_datetime_patient = datetime.fromtimestamp(charge_request.booking_date)

    # Convert each booking slot timestamp to UTC
    converted_booking_slots = []
    for slot in charge_request.slot_timings:
        slot_dt_patient = datetime.fromtimestamp(slot).replace(tzinfo=patient_tz)
        converted_booking_slots.append(slot_dt_patient.time())

    wallet = current_user.wallet
    charges_with_wallet = None
    # Validate Doctor Profile
    doctor_profile = db.query(models.DoctorProfile).filter(
        models.DoctorProfile.id == charge_request.doctor_profile_id
    ).first()

    patient_profile = db.query(models.PatientProfile).filter(
        models.PatientProfile.user_id == current_user.id
    ).first()

    if not doctor_profile or not patient_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Doctor profile or Patient profile not found."
        )

    sorted_slots = sorted([datetime.strptime(slot.strftime("%H:%M"), "%H:%M") for slot in converted_booking_slots])
    for i in range(1, len(sorted_slots)):
        expected_time = sorted_slots[i - 1] + timedelta(minutes=charge_request.duration_per_slot)
        if sorted_slots[i] != expected_time:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Slot timings are not consecutive. Expected {expected_time.time().strftime('%H:%M')}, got {sorted_slots[i].time().strftime('%H:%M')}."
            )

    first_slot_time_patient = datetime.combine(booking_datetime_patient.date(), sorted_slots[0].time()).replace(tzinfo=patient_tz)

    # Add duration while keeping UTC timezone
    consolidated_duration = charge_request.duration_per_slot * len(sorted_slots)
    end_slot_time_patient = first_slot_time_patient + timedelta(minutes=consolidated_duration)
    # remove seconds from time
    consolidated_from_time = first_slot_time_patient.strftime("%H:%M")
    consolidated_to_time = end_slot_time_patient.strftime("%H:%M")

    new_from_time = convert_time_string_to_time(consolidated_from_time)
    new_to_time = convert_time_string_to_time(consolidated_to_time)

    new_from_time_minutes = convert_time_to_minutes(new_from_time)
    new_to_time_minutes = convert_time_to_minutes(new_to_time)


    # Fetch Consultation Fee
    consultation_fee = doctor_profile.consultation_fee
    if consultation_fee is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Consultation fee not set for this doctor."
        )

    number_of_slots = len(charge_request.slot_timings)
    total_consultation_fee = int(round(consultation_fee * number_of_slots))

    platform_fee_without_wallet = int(round(total_consultation_fee * PLATFORM_FEE_PERCENTAGE))
    booking_fee_total = int(round(BOOKING_FEE))
    subtotal_without_wallet = int(round(total_consultation_fee + platform_fee_without_wallet + booking_fee_total))
    gst_without_wallet = int(round(subtotal_without_wallet * GST_PERCENTAGE))
    total_charges_without_wallet = int(round(subtotal_without_wallet + gst_without_wallet))
    if wallet:
        consultation_fee_with_wallet, wallet_balance = calculate_payable_amount(total_charges_without_wallet, wallet)
        consultation_fee_with_wallet = int(round(consultation_fee_with_wallet))
        wallet_balance = int(round(wallet_balance))


        if wallet_balance > consultation_fee_with_wallet:
            amount_deducted = int(round(wallet.balance - wallet_balance))
        else:
            amount_deducted = int(round(wallet.balance))

        # Response when wallet is used
        charges_with_wallet = doctor_schemas.ChargesBreakdown(
            consultation_fee=total_consultation_fee,
            consultation_fee_with_wallet=amount_deducted,
            platform_fee=platform_fee_without_wallet,
            booking_fee=booking_fee_total,
            gst=gst_without_wallet,
            total_charges=consultation_fee_with_wallet,
            wallet_balance=int(round(wallet.balance)),
            wallet_amount=total_consultation_fee,
            actual_charges=total_consultation_fee
        )

    if wallet:
        wallet_balance = int(round(wallet.balance))
    else:
        wallet_balance = 0

    # Response when wallet is not used
    charges_without_wallet = doctor_schemas.ChargesBreakdown(
        consultation_fee=total_consultation_fee,
        consultation_fee_with_wallet=0,
        platform_fee=platform_fee_without_wallet,
        booking_fee=booking_fee_total,
        gst=gst_without_wallet,
        total_charges=total_charges_without_wallet,
        wallet_balance=wallet_balance,
        wallet_amount=0,
        actual_charges=total_consultation_fee
    )

    # Calculate Total Amount in Paise
    try:
        amount_rupees = total_charges_without_wallet
        amount_in_paise = int(amount_rupees * 100)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error calculating amount: {str(e)}"
        )
    # Reservation and Order Creation
    with db.begin_nested():
        # Check for slot conflicts
        overlapping_appointment = db.query(models.Appointment).filter(
            models.Appointment.patient_id != current_user.patient_profile.id,
            models.Appointment.doctor_id == charge_request.doctor_profile_id,
            models.Appointment.appointment_date == booking_datetime_patient.date(),
            models.Appointment.from_time <= new_to_time_minutes,
            models.Appointment.to_time >= new_from_time_minutes,
            models.Appointment.status.in_(["draft", "pending", "confirmed", "ongoing"])
        ).with_for_update().first()

        if overlapping_appointment:
            response.status_code = status.HTTP_200_OK
            return ApiResponse(success=False, error="Slots are already booked.")

        patient_profile = db.query(models.PatientProfile).filter(
            models.PatientProfile.user_id == current_user.id
        ).first()

        appointment = models.Appointment(
            patient_id=patient_profile.id,
            doctor_id=doctor_profile.id,
            appointment_date=booking_datetime_patient.date(),
            from_time=new_from_time_minutes,
            to_time=new_to_time_minutes,
            duration=consolidated_duration,
            amount=amount_rupees,
            consultation_fee=total_consultation_fee,
            platform_fee=platform_fee_without_wallet,
            booking_fee=booking_fee_total,
            gst_amount=gst_without_wallet,
            status="draft",
            payment_status="pending",
        )
        db.add(appointment)
        db.flush()



        payment = models.Payment(
            appointment_id=appointment.id,
            amount=amount_rupees,
            payment_method="razorpay",
            payment_status="pending",
        )
        db.add(payment)
        appointment.payment_status = "pending"
        appointment.payments.append(payment)

    db.commit()
    db.refresh(payment)


    return doctor_schemas.CalculateChargesResponse(
        charges_with_wallet=charges_with_wallet if wallet else None,
        charges_without_wallet=charges_without_wallet,
        payment_id = payment.id,
        appointment_id = appointment.id,
        gst_percent = GST_PERCENTAGE * 100
    )


@router.post(
    "/create-razorpay-order",
    status_code=status.HTTP_200_OK,
    summary="Create Razorpay Order",
    description="Generate a Razorpay order based on appointment ID, payment ID, and amount."
)
def create_razorpay_order(
        response: Response,
        request: doctor_schemas.RazorpayOrderRequest,
        db: Session = Depends(get_db),
        current_user: models.User = Depends(role_required("patient"))
):
    """
    Generate a Razorpay order for an appointment based on the provided amount.
    """
    appointment = db.query(models.Appointment).filter(
        models.Appointment.id == request.appointment_id,
        models.Appointment.patient_id == current_user.patient_profile.id
    ).first()

    if not appointment:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return ApiResponse(success=False, status=400, error="Appointment not found")


    payment = db.query(models.Payment).filter(
        models.Payment.id == request.payment_id,
        models.Payment.appointment_id == request.appointment_id
    ).first()

    if not payment:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return ApiResponse(success=False, status=400, error="Payment record not found.")

    receipt_id = f"receipt_{uuid.uuid4().hex[:32]}"

    notes = {"appointment_id": str(appointment.id), "patient_id": str(appointment.patient_id)}
    razorpay_order = razorpay_service.create_order(request.amount, receipt_id, notes)

    if not razorpay_order:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error creating Razorpay order."
        )

    payment.razorpay_order_id = razorpay_order["id"]
    db.commit()
    db.refresh(payment)

    return doctor_schemas.RazorpayOrderResponse(
        razorpay_order_id=razorpay_order["id"],
        currency="INR",
        key_id=settings.razorpay_key_id,

    )

@router.post("/review", response_model=dict)
def submit_review(
        review_data: schemas.DoctorReviewCreateSchema,
        db: Session = Depends(get_db),
        current_user: models.User = Depends(role_required("patient")),
):
    if not current_user.patient_profile:
        raise HTTPException(status_code=404, detail="Patient not found.")
    # Check if the doctor exists
    doctor = db.query(DoctorProfile).filter(DoctorProfile.id == review_data.doctor_id).first()
    appointment = db.query(Appointment).filter(Appointment.id == review_data.appointment_id).first()
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found.")
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    # Create a new review
    review = models.DoctorReview(
        doctor_id=doctor.id,
        patient_id=current_user.patient_profile.id,
        appointment_id=appointment.id,
        rating=review_data.rating,
        feedback=review_data.feedback
    )
    db.add(review)
    db.commit()

    return {"message": "Review submitted successfully."}


@router.get("/status")
def get_doctor_verification_status(
        response: Response,
        token: str,
        db: Session = Depends(get_db),
):
    payload = decode_access_token(token)
    if payload:
        user_id = payload.get('sub')
    else:
        user_id = None

    if user_id:
        doctor_profile = db.query(models.DoctorProfile).filter(models.DoctorProfile.user_id == user_id).first()

        if not doctor_profile:
            response.status_code = status.HTTP_400_BAD_REQUEST
            return ApiResponse(success=False, status=400, error="No profile found")

        return doctor_schemas.DoctorVerificationStatus(is_verified=doctor_profile.is_verified)

    else:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return ApiResponse(success=False, status=400, error="User not authorized.")


@router.post("/bank-account", status_code=status.HTTP_200_OK)
def save_doctor_bank_account(
    response: Response,
    customer_name: str = Form(..., description="Customer name"),
    account_number: str = Form(..., description="Bank account number"),
    bank_name: str = Form(..., description="Bank name"),
    branch_name: str = Form(..., description="Branch name"),
    ifsc_code: str = Form(..., description="IFSC code"),
    cancel_cheque: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(role_required("doctor"))
):
    """
    Create or update the doctor's bank account details.
    - **customer_name**: Name on the bank account.
    - **account_number**: Bank account number.
    - **bank_name**: Name of the bank.
    - **branch_name**: Name of the bank branch.
    - **ifsc_code**: Bank IFSC code.
    """
    # Ensure the doctor profile exists
    doctor_profile = db.query(models.DoctorProfile).filter(models.DoctorProfile.user_id == current_user.id).first()
    if not doctor_profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile not found.")

    # Check if a bank account record already exists for this doctor
    bank_account = db.query(models.DoctorBankAccount).filter(models.DoctorBankAccount.doctor_id == doctor_profile.id).first()
    if cancel_cheque:
        if cancel_cheque.content_type not in ALLOWED_IMAGE_TYPES:
            response.status_code = status.HTTP_400_BAD_REQUEST
            return ApiResponse(success=False, status=400, error=f"Invalid image type. Only JPEG and PNG are allowed for profile picture")
        try:
            # import here to avoid circular import error
            from apps.main import CHEQUES_DIR
            saved_path = save_upload_file(CHEQUES_DIR, cancel_cheque)
        except Exception as e:
            response.status_code = status.HTTP_400_BAD_REQUEST
            return ApiResponse(success=False, status=400, error=f"Error while saving image: {e.args}")

    if bank_account:
        bank_account.customer_name = customer_name
        bank_account.account_number = account_number
        bank_account.bank_name = bank_name
        bank_account.branch_name = branch_name
        bank_account.ifsc_code = ifsc_code
        bank_account.updated_at = datetime.utcnow()
        if cancel_cheque:
            bank_account.cancelled_cheque = saved_path
    else:
        # Create a new bank account record
        bank_account = models.DoctorBankAccount(
            id=uuid.uuid4(),
            doctor_id=doctor_profile.id,
            customer_name=customer_name,
            account_number=account_number,
            bank_name=bank_name,
            branch_name=branch_name,
            ifsc_code=ifsc_code,
            cancelled_cheque=saved_path if cancel_cheque else None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        db.add(bank_account)

    # Mark that the doctor now has a bank account
    doctor_profile.has_bank_account = True
    db.add(doctor_profile)

    try:
        db.commit()
        db.refresh(bank_account)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Error saving bank account details: {str(e)}")

    # Determine the doctor's local timezone (default to Asia/Kolkata if not provided).
    local_tz = ZoneInfo(current_user.timezone) if current_user.timezone else ZoneInfo("Asia/Kolkata")

    # Convert the created_at and updated_at datetimes (stored in UTC) into the doctor's local timezone
    created_at_local_ts = bank_account.created_at.replace(tzinfo=timezone.utc).astimezone(local_tz).timestamp()
    updated_at_local_ts = bank_account.updated_at.replace(tzinfo=timezone.utc).astimezone(local_tz).timestamp()

    # Build the response dictionary
    response_data = {
        "id": bank_account.id,
        "customer_name": bank_account.customer_name,
        "account_number": bank_account.account_number,
        "bank_name": bank_account.bank_name,
        "branch_name": bank_account.branch_name,
        "ifsc_code": bank_account.ifsc_code,
        "created_at": created_at_local_ts,
        "updated_at": updated_at_local_ts,
    }

    return response_data


@router.get(
    "/bank-account",
    response_model=doctor_schemas.BankAccountResponse,
    status_code=status.HTTP_200_OK,
    summary="Get doctor's bank account details",
    description="Retrieve the bank account details of the currently authenticated doctor. The created_at and updated_at fields are converted to Unix timestamps in the doctor's local timezone."
)
def get_doctor_bank_account(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(role_required("doctor"))
):
    # Ensure the doctor profile exists.
    doctor_profile = db.query(models.DoctorProfile).filter(
        models.DoctorProfile.user_id == current_user.id
    ).first()
    if not doctor_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Doctor profile not found."
        )

    # Retrieve the bank account record for the doctor.
    bank_account = db.query(models.DoctorBankAccount).filter(
        models.DoctorBankAccount.doctor_id == doctor_profile.id
    ).first()
    if not bank_account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bank account details not found."
        )

    # Determine the doctor's local timezone (default to Asia/Kolkata if not provided).
    local_tz = ZoneInfo(current_user.timezone) if current_user.timezone else ZoneInfo("Asia/Kolkata")

    # Convert the created_at and updated_at datetimes (stored in UTC) into the doctor's local timezone
    created_at_local_ts = bank_account.created_at.replace(tzinfo=timezone.utc).astimezone(local_tz).timestamp()
    updated_at_local_ts = bank_account.updated_at.replace(tzinfo=timezone.utc).astimezone(local_tz).timestamp()

    # Build the response dictionary.
    response_data = {
        "id": bank_account.id,
        "customer_name": bank_account.customer_name,
        "account_number": bank_account.account_number,
        "bank_name": bank_account.bank_name,
        "branch_name": bank_account.branch_name,
        "ifsc_code": bank_account.ifsc_code,
        "cancel_cheque": construct_url(bank_account.cancelled_cheque),
        "created_at": created_at_local_ts,
        "updated_at": updated_at_local_ts,
    }

    return response_data


def split_field(field: Optional[str]) -> List[str]:
    return [item.strip() for item in field.split(",")] if field else []


@router.get(
    "/me",
    response_model=doctor_schemas.DoctorDetailsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get current doctor details",
    description="Retrieve the profile details of the currently authenticated doctor."
)
def get_my_doctor_details(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(role_required("doctor")),
):
    """
    Retrieve the profile details of the currently authenticated doctor.
    """
    # Ensure the doctor profile exists
    if not current_user.doctor_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Doctor profile not found."
        )

    # Determine the doctor's local timezone (default to Asia/Kolkata if not set)
    user_tz = ZoneInfo(current_user.timezone) if current_user.timezone else ZoneInfo("Asia/Kolkata")

    doctor_profile = current_user.doctor_profile

    # Build the profile picture URL
    profile_picture_url = construct_url(doctor_profile.profile_picture) if doctor_profile.profile_picture else None

    # Video URL
    video_url = construct_url(doctor_profile.video_path) if doctor_profile.video_path else ""

    # Certifications URLs
    if doctor_profile.certification:
        certifications_urls = [
            construct_url(cert.strip()) for cert in doctor_profile.certification.split(",") if cert.strip()
        ]
    else:
        certifications_urls = []

    # Proof of Qualifications URLs
    if doctor_profile.proof_of_qualifications:
        proof_of_qualifications_urls = [
            construct_url(pq.strip()) for pq in doctor_profile.proof_of_qualifications.split(",") if pq.strip()
        ]
    else:
        proof_of_qualifications_urls = []

    # Build the DoctorProfileDetailsResponse instance
    doctor_profile_response = doctor_schemas.DoctorProfileDetailsResponse(
        id=doctor_profile.id,
        specialization=split_field(doctor_profile.specialization) if doctor_profile.specialization else [],
        qualifications=split_field(doctor_profile.qualifications) if doctor_profile.qualifications else [],
        proof_of_qualifications_urls=proof_of_qualifications_urls,
        certifications_urls=certifications_urls,
        consultation_fee=doctor_profile.consultation_fee or Decimal("0.00"),
        profile_picture_url=profile_picture_url,
        experience=doctor_profile.experience,
        languages_spoken=split_field(doctor_profile.languages_spoken) if doctor_profile.languages_spoken else [],
        is_verified=doctor_profile.is_verified,
        video_url=video_url,
        about=doctor_profile.about
    )

    # Convert the created_at and updated_at from UTC to user's local timezone and then to Unix timestamps
    created_at_local_ts = current_user.created_at.replace(tzinfo=timezone.utc).astimezone(user_tz).timestamp()
    updated_at_local_ts = current_user.updated_at.replace(tzinfo=timezone.utc).astimezone(user_tz).timestamp()


    # Build the UserResponse instance including the doctor_profile data
    user_response = doctor_schemas.DoctorUserDetailsResponse(
        id=current_user.id,
        email=current_user.email,
        country_code=current_user.country_code,
        mobile_number=current_user.mobile_number,
        doctor_title=doctor_profile.doctor_title,
        full_name=current_user.full_name,
        is_active=current_user.is_active,
        profile_completed=current_user.profile_completed,
        availability_set=current_user.availability_set,
        created_at=created_at_local_ts,
        updated_at=updated_at_local_ts,
        wallet_balance=current_user.wallet.balance if current_user.wallet else None,
        doctor_profile=doctor_profile_response
    )

    return doctor_schemas.DoctorDetailsResponse(user=user_response)


@router.get("/reviews")
def doctor_reviews(
        appointment_id: Optional[str] = None,
        current_user: models.User = Depends(role_required("doctor")),
        db: Session = Depends(get_db),
        page: int = Query(1, ge=1, description="Page number"),
        per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page"),
):

    doctor = (
        db.query(models.DoctorProfile)
        .options(
            joinedload(models.DoctorProfile.user),
            joinedload(models.DoctorProfile.reviews),
        )
        .filter(models.DoctorProfile.user_id == current_user.id)
        .first()
    )
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Doctor not found."
        )

    if doctor.user and doctor.user.timezone:
        doctor_tz = ZoneInfo(doctor.user.timezone)
    else:
        doctor_tz = ZoneInfo("Asia/Kolkata")

    offset = (page - 1) * per_page
    reviews_query = (
        db.query(models.DoctorReview)
        .filter(models.DoctorReview.doctor_id == doctor.id, (models.DoctorReview.appointment_id == appointment_id) if appointment_id else True)
        .order_by(models.DoctorReview.rating.desc(), models.DoctorReview.created_at.desc())
        .offset(offset)
        .limit(per_page)
    )

    reviews = reviews_query.all()

    formatted_reviews = []
    for review in reviews:
        created_at_local_ts = None
        if review.created_at:
            created_at_local_ts = review.created_at.replace(tzinfo=timezone.utc).astimezone(doctor_tz).timestamp()

        appointment_date, from_time, _ = appointment_date_timestamp(review.appointment, doctor_tz)
        appointment_details = {'appointment_id': review.appointment_id, 'from_time': from_time}
        formatted_reviews.append({
            "id": review.id,
            "patient_id": review.patient_id,
            "doctor_id": review.doctor_id,
            "patient_name": review.patient.user.full_name,
            "doctor_name": review.doctor.user.full_name,
            "profile_picture_url": construct_url(review.patient.profile_picture),
            "rating": review.rating,
            "feedback": review.feedback,
            "created_at": created_at_local_ts,
            "appointment": appointment_details
        })

    return {"reviews": [doctor_schemas.DoctorReviewResponse(**item).model_dump() for item in formatted_reviews],
            "page": page,
            "per_page": per_page,
            "total": len(doctor.reviews),
            "total_pages": (len(doctor.reviews) + per_page - 1) // per_page}


@router.get("/wallet/history", response_model=doctor_schemas.WalletHistoryResponse)
def doctor_wallet_history(
    response: Response,
    current_user: models.User = Depends(role_required("doctor")),
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1, description="Page number"),
    per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page")
):
    # Fetch the wallet for the doctor
    wallet = db.query(Wallet).filter(Wallet.user_id == current_user.id).first()
    if not wallet:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return ApiResponse(success=False, error="No Wallet found.", status=400)

    # Fetch wallet transactions with optional date filters
    query = db.query(WalletTransaction).filter(WalletTransaction.wallet_id == wallet.id)

    if start_date:
        query = query.filter(WalletTransaction.transaction_timestamp >= start_date)
    if end_date:
        query = query.filter(WalletTransaction.transaction_timestamp <= end_date)

    total_count = query.count()

    transactions = (
        query
        .join(Appointment, WalletTransaction.appointment_id == Appointment.id, isouter=True)
        .join(PatientProfile, Appointment.patient_id == PatientProfile.id, isouter=True)
        .join(DoctorProfile, Appointment.doctor_id == DoctorProfile.id, isouter=True)
        .options(
            joinedload(WalletTransaction.appointment).joinedload(Appointment.patient),
            joinedload(WalletTransaction.appointment).joinedload(Appointment.doctor)
        )
        .order_by(WalletTransaction.transaction_timestamp.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    unpaid_earnings = db.query(func.sum(WalletTransaction.amount)) \
                       .filter(WalletTransaction.wallet_id == wallet.id, WalletTransaction.transaction_type == "Credit", WalletTransaction.is_paid == False) \
                       .scalar() or 0.0

    transaction_data = []
    for t in transactions:
        appointment = t.appointment
        appointment_end_date = appointment.appointment_date + timedelta(days=7)
        transaction_data.append({
            "id": t.id,
            "wallet_id": t.wallet_id,
            "amount": t.amount,
            "transaction_type": t.transaction_type,
            "transaction_timestamp": t.transaction_timestamp.timestamp(),
            "appointment_date": appointment.appointment_date.timestamp() if appointment else None,
            "appointment_end_date": appointment_end_date.timestamp() if appointment else None,
            "patient_name": appointment.patient.user.full_name if appointment and appointment.patient else None,
            "doctor_name": appointment.doctor.user.full_name if appointment and appointment.doctor else None,
            "profile_picture_url": construct_url(
                appointment.patient.profile_picture) if appointment.patient.profile_picture else ""

        })

    total_pages = (total_count + per_page - 1) // per_page

    return {
        "total_balance": wallet.balance,
        "unpaid_earnings": unpaid_earnings,
        "transactions": transaction_data,
        "page": page,
        "per_page": per_page,
        "total": total_count,
        "total_pages": total_pages

    }