from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, time, date
from typing import List, Optional

from requests import Session

from apps.config import settings
from .. import models
from apps.core.utils.datetime_utils import minutes_to_hhmm


def generate_time_slots(start_time: date, end_time: date, duration: int) -> List[datetime]:
    """
    Generate a list of start times for slots between start_time and end_time with the given duration.

    :param start_time: The starting time of availability.
    :param end_time: The ending time of availability.
    :param duration: Duration of each slot in minutes.
    :return: List of slot start times.
    """
    slots = []
    current_datetime = start_time
    end_datetime = end_time
    slots.append(current_datetime)
    while current_datetime + timedelta(minutes=duration) < end_datetime:
        current_datetime += timedelta(minutes=duration)
        slots.append(current_datetime)


    return slots

def get_next_available_date(db: Session, doctor: models.DoctorProfile, patient_tz: str) -> Optional[float]:
    """
    Returns the Unix timestamp (in the doctor's local timezone) of the next available day
    on which the doctor is available, skipping holidays.
    """
    # Determine doctor's timezone from the associated user (default to Asia/Kolkata)
    doctor_tz = ZoneInfo(doctor.user.timezone) if doctor.user and doctor.user.timezone else ZoneInfo("UTC")
    # Patient's timezone (default to UTC if invalid)
    try:
        patient_tz = ZoneInfo(patient_tz)
    except Exception:
        patient_tz = ZoneInfo("UTC")

    # Get current local datetime in doctor's timezone

    now_local = datetime.now(doctor_tz)
    today_local = now_local.date()
    max_days_ahead = 30  # Look up to 30 days ahead

    # Get patient local date and time
    now_patient_local = datetime.now(patient_tz)

    # Collect holiday dates (assumed stored as date objects)
    appointments = db.query(models.Appointment).filter(
        models.Appointment.doctor_id == doctor.id,
        models.Appointment.status.in_(["draft", "pending", "confirmed", "ongoing"])
    ).all()


    holiday_dates = {holiday.holiday_date for holiday in doctor.holidays}
    for day_offset in range(max_days_ahead):
        potential_date = today_local + timedelta(days=day_offset)
        if potential_date in holiday_dates:
            continue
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

            if booked_from.date() == now_local.date():
                booked_slots.add((booked_from, booked_to))

        day_name = potential_date.strftime('%A')
        availabilities_sorted = sorted(doctor.user.availabilities, key=lambda x: x.session_order)
        for availability in availabilities_sorted:
            if availability.day_of_week == day_name and availability.is_active:
                # Convert the availability times to HH:MM format
                from_time_hhmm = minutes_to_hhmm(availability.from_time)
                to_time_hhmm = minutes_to_hhmm(availability.to_time)

                # Explicitly set the time as 11:59PM if it is 00:00
                if to_time_hhmm == "00:00":
                    to_time_hhmm = "23:59"
                # Combine date with time and set timezone
                start_dt = datetime.combine(potential_date, time(*map(int, from_time_hhmm.split(":"))),
                                            tzinfo=doctor_tz)
                end_dt = datetime.combine(potential_date, time(*map(int, to_time_hhmm.split(":"))),
                                          tzinfo=doctor_tz)


                # Generate slots
                slots = generate_time_slots(
                    start_time=start_dt,
                    end_time=end_dt,
                    duration=int(availability.duration)
                )
                for slot in slots:
                    first_slot_patient_tz = slot.astimezone(patient_tz)
                    slot_end = slot + timedelta(minutes=int(availability.duration))

                    if any(booked_start < slot_end and booked_end > slot for booked_start, booked_end in
                           booked_slots):
                        continue

                    if first_slot_patient_tz < now_patient_local:
                        continue
                    first_slot_patient_tz_naive = first_slot_patient_tz.replace(tzinfo=None)

                    day_of_week = first_slot_patient_tz_naive.strftime('%A')
                    return first_slot_patient_tz.timestamp(), first_slot_patient_tz.time(), day_of_week


    return None

def construct_url(file_path: Optional[str]) -> Optional[str]:
    if file_path:
        media_base_url = settings.media_base_url
        # Ensure that the file_path is relative and does not start with a slash
        return f"{media_base_url}{file_path.lstrip('/')}"
    return None

