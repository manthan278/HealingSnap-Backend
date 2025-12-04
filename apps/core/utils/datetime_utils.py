from datetime import time, datetime

import pytz


def convert_time_string_to_time(time_string: str) -> time:
    # Parse the time string to extract hours and minutes
    hour, minute = map(int, time_string.split(":"))
    return time(hour=hour, minute=minute)

def convert_time_to_minutes(time_obj: time) -> int:
    return time_obj.hour * 60 + time_obj.minute

def minutes_to_hhmm(minutes: int) -> str:
    """Convert time in minutes to HH:MM format."""
    hours = minutes // 60
    minutes = minutes % 60

    # if hours and minutes are equal to 11:59 PM then return 00:00
    if hours == 23 and minutes == 59:
        return "00:00"

    return f"{hours:02}:{minutes:02}"


def appointment_date_timestamp(appointment, tz):
    from_time_hhmm = minutes_to_hhmm(appointment.from_time)
    to_time_hhmm = minutes_to_hhmm(appointment.to_time)

    if to_time_hhmm == "00:00":
        to_time_hhmm = "23:59"
    dt_from_utc = datetime.combine(appointment.appointment_date, time(*map(int, from_time_hhmm.split(":"))))
    dt_to_utc = datetime.combine(appointment.appointment_date, time(*map(int, to_time_hhmm.split(":"))))

    dt_from_local = dt_from_utc.astimezone(tz)
    dt_to_local = dt_to_utc.astimezone(tz)

    appointment_date_ts = appointment.appointment_date.timestamp()
    from_time_ts = dt_from_local.timestamp()
    to_time_ts = dt_to_local.timestamp()

    return appointment_date_ts, from_time_ts, to_time_ts


def convert_to_indian_timezone(dt: datetime, timezone: str = None, datetime=True) -> str:
    indian_timezone = pytz.timezone('Asia/Kolkata')
    dt_converted = None
    if timezone:
        user_timezone = pytz.timezone(timezone)
    else:
        user_timezone = None
    if dt.tzinfo is None:
        if user_timezone:
            dt = user_timezone.localize(dt)
            dt_converted = dt.astimezone(user_timezone)
        else:
            dt = pytz.utc.localize(dt)
            dt_converted = dt.astimezone(pytz.utc)

    dt_indian = dt_converted.astimezone(indian_timezone) if dt_converted else dt.astimezone(indian_timezone)
    if datetime:
        return dt_indian.strftime('%d-%m-%Y %I:%M %p')
    else:
        return dt_indian.strftime('%d-%m-%Y')

