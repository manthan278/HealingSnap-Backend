import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import pytz

from apps.doctors.utils import construct_url
from fastapi import (APIRouter, Depends, HTTPException, Path, Query, Response,
                     status)
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from .. import models
from ..auth.dependencies import get_current_user, role_required
from ..core.response import ApiResponse
from ..core.utils.base_utils import get_active_subscription_info
from ..core.utils.datetime_utils import appointment_date_timestamp
from ..core.wallet_models import Wallet, WalletTransaction
from ..database import get_db
from ..doctors import schemas as doctor_schemas
from ..models import Appointment, DoctorProfile, PatientProfile, LoginSession, Thread, ThreadMessages, User
from . import schemas as patient_schemas

router = APIRouter()

@router.get(
    "/me",
    response_model=patient_schemas.PatientDetailsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get current patient details",
    description="Retrieve the profile details of the currently authenticated patient."
)
def get_my_details(
        current_user: models.User = Depends(role_required("patient")),
        db: Session = Depends(get_db)
):
    """
    Retrieve the profile details of the currently authenticated patient.
    """
    # Fetch the patient profile
    patient_profile = db.query(models.PatientProfile).filter(models.PatientProfile.user_id == current_user.id).first()
    if not patient_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient profile not found."
        )

    # Construct the profile_picture_url
    profile_picture_url = construct_url(patient_profile.profile_picture)

    # Create a PatientProfileResponse instance
    patient_profile_response = patient_schemas.PatientProfileResponse(
        id=patient_profile.id,
        address=patient_profile.address,
        profile_picture_url=profile_picture_url,
        age=patient_profile.age,
        gender=patient_profile.gender,
        blood_group=patient_profile.blood_group,
        diseases=patient_profile.disease,
        allergies=patient_profile.allergic,
    )

    subscription_object = get_active_subscription_info(db, current_user=current_user.id)

    # Construct the response
    user_data = patient_schemas.UserResponse(
        id=current_user.id,
        email=current_user.email,
        country_code=current_user.country_code,
        mobile_number=current_user.mobile_number,
        full_name=current_user.full_name,
        is_active=current_user.is_active,
        profile_completed=current_user.profile_completed,
        availability_set=current_user.availability_set,
        created_at=current_user.created_at,
        updated_at=current_user.updated_at,
        wallet_balance=patient_profile.user.wallet.balance if patient_profile.user.wallet else None,
        patient_profile=patient_profile_response,
        subscription=subscription_object
    )

    return patient_schemas.PatientDetailsResponse(user=user_data)


@router.get(
    "/patients/{patient_profile_id}",
    response_model=patient_schemas.PatientDetailsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get detailed patient information",
    description="Retrieve the profile details of the patient identified by the provided patient profile ID."
)
def get_patient_details(
    patient_profile_id: str = Path(..., description="The UUID of the patient profile"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Retrieve the detailed profile of the patient corresponding to the given patient profile ID.
    """
    # Validate the patient_profile_id format and convert to UUID
    try:
        patient_profile_uuid = uuid.UUID(patient_profile_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid patient ID format.")

    # Fetch the patient profile
    patient_profile = db.query(models.PatientProfile).filter(models.PatientProfile.id == patient_profile_uuid).first()
    if not patient_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient profile not found."
        )

    # Construct the profile picture URL
    profile_picture_url = construct_url(patient_profile.profile_picture) if patient_profile.profile_picture else None

    # Build a PatientProfileResponse instance
    patient_profile_response = patient_schemas.PatientProfileResponse(
        id=patient_profile.id,
        address=patient_profile.address,
        profile_picture_url=profile_picture_url,
        age=patient_profile.age,
        gender=patient_profile.gender,
        blood_group=patient_profile.blood_group,
        diseases=patient_profile.disease,
        allergies=patient_profile.allergic
    )

    # Get the associated user record from the patient profile relationship
    patient_user = patient_profile.user
    subscription_object = get_active_subscription_info(db, current_user=current_user.id)


    # Build the UserResponse instance
    user_response = patient_schemas.UserResponse(
        id=patient_user.id,
        email=patient_user.email,
        country_code=patient_user.country_code,
        mobile_number=patient_user.mobile_number,
        full_name=patient_user.full_name,
        is_active=patient_user.is_active,
        profile_completed=patient_user.profile_completed,
        availability_set=patient_user.availability_set,
        created_at=patient_user.created_at,
        updated_at=patient_user.updated_at,
        patient_profile=patient_profile_response,
        wallet_balance = patient_profile.user.wallet.balance if patient_profile.user.wallet else None,
        subscription=subscription_object

    )

    return patient_schemas.PatientDetailsResponse(user=user_response)


@router.get("/reviews/{doctor_id}")
def patient_reviews(
        doctor_id: str,
        appointment_id: Optional[str] = None,
        db: Session = Depends(get_db),
        page: int = Query(1, ge=1, description="Page number"),
        per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page")
):
    doctor = (
        db.query(models.DoctorProfile)
        .options(
            joinedload(models.DoctorProfile.user),
            joinedload(models.DoctorProfile.reviews),
        )
        .filter(models.DoctorProfile.id == doctor_id)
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
        .filter(models.DoctorReview.doctor_id == doctor_id, (models.DoctorReview.appointment_id == appointment_id) if appointment_id else True)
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
def patient_wallet_history(
    response: Response,
    current_user: models.User = Depends(role_required("patient")),
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    tz: Optional[str] = None,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1, description="Page number"),
    per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page")
):
    user_timezone = ZoneInfo(tz) if tz else ZoneInfo("UTC")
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

    transaction_data = []
    for t in transactions:
        appointment = t.appointment
        appointment_end_date = appointment.appointment_date + timedelta(days=7)
        if t.transaction_timestamp.tzinfo is None:
            utc_timezone = pytz.utc
            transaction_timestamp_utc = utc_timezone.localize(t.transaction_timestamp)
        else:
            transaction_timestamp_utc = t.transaction_timestamp.astimezone(timezone.utc)

        transaction_date = transaction_timestamp_utc.astimezone(user_timezone)

        transaction_data.append({
            "id": t.id,
            "wallet_id": t.wallet_id,
            "amount": t.amount,
            "transaction_type": t.transaction_type,
            "transaction_timestamp": transaction_date.timestamp(),
            "appointment_date": appointment.appointment_date.timestamp() if appointment else None,
            "appointment_end_date": appointment_end_date.timestamp() if appointment else None,
            "patient_name": appointment.patient.user.full_name if appointment and appointment.patient else None,
            "doctor_name": appointment.doctor.user.full_name if appointment and appointment.doctor else None,
            "profile_picture_url": construct_url(appointment.doctor.profile_picture) if appointment.doctor.profile_picture else ""

        })


    total_pages = (total_count + per_page - 1) // per_page

    return {
        "total_balance": wallet.balance,
        "last_week_earnings": 0.0,
        "transactions": transaction_data,
        "page": page,
        "per_page": per_page,
        "total": total_count,
        "total_pages": total_pages

    }


@router.post("check-db")
def check_db(db: Session = Depends(get_db)):
    appointment = db.query(models.Appointment).first()
    login_sessions = db.query(models.LoginSession).filter(LoginSession.user_id == appointment.patient.user_id , LoginSession.is_active==True).first()

    return {"status": "success"}


@router.get("/support-chat-history")
async def support_chat_history(response: Response,
                               tz: str,
                  current_user: models.User = Depends(role_required("patient")),
                  db: Session = Depends(get_db),
                  page: int = Query(1, ge=1, description="Page number"),
                  per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page")):
    user_timezone = ZoneInfo(tz) if tz else ZoneInfo("UTC")

    subquery = (
        db.query(
            ThreadMessages.thread_id,
            func.max(ThreadMessages.created_at).label("latest_message_at")
        )
        .filter(ThreadMessages.user_id == current_user.id, Thread.support_chat == True)
        .group_by(ThreadMessages.thread_id)
        .subquery()
    )

    total_threads = db.query(func.count()).select_from(subquery).scalar()

    paginated_threads = (
        db.query(subquery.c.thread_id, subquery.c.latest_message_at)
        .order_by(subquery.c.latest_message_at.desc())
        .limit(per_page)
        .offset((page - 1) * per_page)
        .all()
    )

    thread_ids = [thread.thread_id for thread in paginated_threads]
    latest_message_dates = {thread.thread_id: thread.latest_message_at for thread in paginated_threads}

    threads = (
        db.query(Thread)
        .filter(Thread.id.in_(thread_ids), Thread.support_chat == True)
        .order_by(Thread.created_at.desc())
        .all()
    )

    chats = []
    for thread in threads:
        first_message = (
            db.query(ThreadMessages)
            .filter(
                ThreadMessages.thread_id == thread.id,
                ThreadMessages.user_id == current_user.id
            )
            .order_by(ThreadMessages.created_at.desc())
            .first()
        )

        if first_message:
            patient_profile = db.query(PatientProfile).filter_by(user_id=first_message.user_id).first()
            if patient_profile:
                support_user = db.query(User).filter_by(id=first_message.target_user_id).first()
                if thread.created_at.tzinfo is None:
                    utc_timezone = pytz.utc
                    chat_started_at_utc = utc_timezone.localize(thread.created_at)
                else:
                    chat_started_at_utc = first_message.created_at.astimezone(timezone.utc)

                chat_started_at = chat_started_at_utc.astimezone(user_timezone)
                chats.append({
                    "patient_id": first_message.user_id,
                    "support_name": support_user.full_name if support_user else "Support",
                    "patient_name": patient_profile.user.full_name,
                    "profile_picture_url": construct_url(patient_profile.profile_picture),
                    "thread_id": thread.id,
                    "chat_started_at": chat_started_at.timestamp()
                })

    response.status_code = status.HTTP_200_OK
    return ApiResponse(
        success=True,
        status=200,
        data={
            "total": total_threads,
            "page": page,
            "per_page": per_page,
            "chats": chats,
        },
    )