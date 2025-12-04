from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, status, Query, Response, Request

from sqlalchemy.orm import Session

from apps import models
from apps.auth import dependencies
from apps.auth.dependencies import get_current_user
from apps.constants import ALLERGIES, DISEASES, HOME_PAGE_CONTENT, APP_MESSAGES
from apps.core.base_schemas import ProfileSchema, NotificationResponseSchema, NotificationSchema
from apps.core.response import ApiResponse
from apps.core.streaming import dispute_event_stream
from apps.core.utils.base_utils import get_active_subscription_info, get_doctor_full_name
from apps.core.utils.datetime_utils import appointment_date_timestamp
from apps.database import get_db
from apps.models import Notification
from sse_starlette.sse import EventSourceResponse



core_router = APIRouter()
active_clients = set()

@core_router.get("/user-settings", status_code=status.HTTP_200_OK)
def user_settings(
    request: Request,
    response: Response,
    tz: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):

    try:
        user_tz = ZoneInfo(tz)
    except ZoneInfoNotFoundError:
        user_tz = ZoneInfo("UTC")
    device_id = request.headers.get("device-id", None)
    session = db.query(models.LoginSession).filter(
        models.LoginSession.user_id == current_user.id,
        models.LoginSession.is_active == True,
        models.LoginSession.role == current_user.role,
        models.LoginSession.device_id == device_id
    ).first()
    if not session:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return ApiResponse(success=False, status=400, error="You have been logout", is_login=False, hit_logout=False)

    if current_user.role == 'patient':
        subscription_object = get_active_subscription_info(db, current_user.id)
    else:
        subscription_object = {}

    wallet_balance = current_user.wallet.balance if current_user.wallet else 0
    if current_user.role == 'doctor':
        is_verified = current_user.doctor_profile.is_verified
        if not is_verified:
            response.status_code = status.HTTP_400_BAD_REQUEST
            return ApiResponse(success=False, status=400, error="Your profile is not approved by admin.", is_login=False, hit_logout=True)
        is_active = current_user.is_active
        if not is_active:
            response.status_code = status.HTTP_400_BAD_REQUEST
            return ApiResponse(success=False, status=400,
                               error="Your profile is currently inactive. Please reach out to the admin for assistance.", is_login=False, hit_logout=True)
    else:
        is_active = current_user.is_active
        if not is_active:
            response.status_code = status.HTTP_400_BAD_REQUEST
            return ApiResponse(success=False, status=400,
                               error="Your profile is currently inactive. Please reach out to the admin for assistance. ", is_login=False, hit_logout=True)

    cancelled_appointments = []
    if current_user.role == 'patient':
        unseen_notifications = db.query(Notification).filter(Notification.target_id == current_user.id,
                                                             Notification.status == 'sent', Notification.target_type == "appointment-refunded").all()

        for notification in unseen_notifications:
            appointment_date, from_time, _ = appointment_date_timestamp(notification.appointment, user_tz)
            doctor_name = get_doctor_full_name(notification.appointment.doctor.user)
            appointment_details = {'appointment_id': notification.appointment_id, 'from_time': from_time,
                                   'doctor_id': notification.appointment.doctor_id, 'doctor_name': doctor_name,
                                   'patient_name': notification.appointment.patient.user.full_name}
            cancelled_appointments.append(appointment_details)


    data = ProfileSchema(wallet_balance=wallet_balance, subscription=subscription_object,
                         cancelled_appointments=cancelled_appointments, is_login=True, hit_logout=True)

    return data


@core_router.get("/notifications", response_model=NotificationResponseSchema)
def list_notifications(tz: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user), limit: int = Query(10, ge=1, le=100), offset: int = Query(0, ge=0)):
    """
        Get all notifications for a specific user.
    """
    try:
        user_tz = ZoneInfo(tz)
    except ZoneInfoNotFoundError:
        user_tz = ZoneInfo("UTC")

    notifications = (db.query(Notification).filter(Notification.target_id == current_user.id).order_by(Notification.created_at.desc())
                     .offset(offset).limit(limit).all())

    total_count = db.query(Notification).filter(Notification.target_id == current_user.id).count()
    unseen_count = (db.query(Notification)
                    .filter(Notification.target_id == current_user.id, Notification.status == 'sent')
                    .update({"status": "seen"}))  # Bulk update

    if unseen_count:
        db.commit()
    notification_schemas = []
    for notification in notifications:
        db.refresh(notification)
        if notification.appointment_id:
            appointment_date, from_time, to_time = appointment_date_timestamp(notification.appointment, user_tz)
            doctor_name = get_doctor_full_name(notification.appointment.doctor.user)
            appointment_details = {'appointment_id': notification.appointment_id, 'from_time': from_time, 'to_time': to_time,
                                   'doctor_id': notification.appointment.doctor_id, 'doctor_name': doctor_name,
                                   'patient_name': notification.appointment.patient.user.full_name}
        else:
            appointment_details = {}

        notification_schema = NotificationSchema(
            id=notification.id,
            from_user_id=notification.from_user_id,
            target_id=notification.target_id,
            target_type=notification.target_type,
            title=notification.title,
            message=notification.message,
            status=notification.status,
            created_at=notification.created_at,
            appointment_details=appointment_details
        )

        notification_schemas.append(notification_schema)

    return {
                "results": notification_schemas,
                "total": total_count,
                "limit": limit,
                "offset": offset,
            }


@core_router.get("/disputes")
async def stream_disputes(request: Request, db: Session = Depends(get_db), current_user: str = Depends(dependencies.get_current_admin_user)):
    if current_user and isinstance(current_user, str) or isinstance(current_user, models.User):
        client = request.client
        active_clients.add(client)
        try:
            return EventSourceResponse(dispute_event_stream(db, request, current_user), media_type="text/event-stream")
        finally:
            active_clients.discard(client)


@core_router.get("/allergies-diseases")
def patient_medical_info():
    return {"allergies": ALLERGIES, "diseases": DISEASES}


@core_router.get("/home-tabs")
def home_tabs():
    return {"tabs": HOME_PAGE_CONTENT, "messages": APP_MESSAGES}