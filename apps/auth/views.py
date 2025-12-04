import json
import time

from fastapi import APIRouter, Depends, HTTPException, status, Request, UploadFile, File, Form, Query, Response
from pydantic import EmailStr
from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import and_
from datetime import datetime
import pyotp
from typing import List
from requests_oauthlib import OAuth2Session
from fastapi.responses import RedirectResponse
from pathlib import Path


from .. import models, schemas
from ..config import settings
from .token import create_access_token
from ..constants import ALLOWED_IMAGE_TYPES
from ..core.response import ApiResponse
from ..database import get_db

from user_agents import parse
from .dependencies import get_current_user, role_required, decode_access_token
from .auth_validation import validate_phone_number, validate_mobile_number, validate_country_code
from ..encryption_utils import EncryptionService, get_encryption_service
from ..core import wallet_models as wm
from apps.core.utils.base_utils import save_upload_file, save_upload_videos_file

router = APIRouter()

# Define base upload directories
BASE_UPLOAD_DIR = Path("uploads")
QUALIFICATIONS_DIR = BASE_UPLOAD_DIR / "qualifications"
CERTIFICATIONS_DIR = BASE_UPLOAD_DIR / "certifications"
DOCTOR_PROFILE_PICTURE_DIR = BASE_UPLOAD_DIR / "profile_picture"
PATIENT_PROFILE_PICTURES_DIR = BASE_UPLOAD_DIR / "profile_pictures"
DOCTOR_VIDEOS_DIR = BASE_UPLOAD_DIR / "videos"

# Create directories if they don't exist
QUALIFICATIONS_DIR.mkdir(parents=True, exist_ok=True)
CERTIFICATIONS_DIR.mkdir(parents=True, exist_ok=True)
DOCTOR_PROFILE_PICTURE_DIR.mkdir(parents=True, exist_ok=True)
PATIENT_PROFILE_PICTURES_DIR.mkdir(parents=True, exist_ok=True)
DOCTOR_VIDEOS_DIR.mkdir(parents=True, exist_ok=True)


def get_user_by_identifier(mobile: str, db: Session) -> models.User:
    # Validates the identifier (email or phone number) and retrieves the corresponding user.
    mobile = mobile.strip()
    if not mobile:
        raise HTTPException(status_code=400, detail="mobile cannot be empty")

    # Find the user by mobile number
    if validate_phone_number(mobile):
        user = db.query(models.User).filter(models.User.mobile_number == mobile).first()
        if not user:
            raise HTTPException(status_code=404, detail="Invalid phone number")
    else:
        raise HTTPException(
            status_code=400,
            detail="Invalid identifier. Please provide a valid email or mobile number."
        )

    return user


@router.post("/send-login-otp")
def send_authentication_otp(
    response: Response,
    payload: schemas.RequestLoginOTPSchema,
    db: Session = Depends(get_db),
    encryption_service: EncryptionService = Depends(get_encryption_service)
):
    # Validate country code and mobile number
    country_code = validate_country_code(payload.country_code)
    mobile = validate_mobile_number(payload.mobile)
    role = payload.role
    user_timezone = payload.timezone
    full_mobile = f"{country_code}{mobile}"

    # Find the user by country code and mobile number with role
    user = db.query(models.User).filter(
        and_(
            models.User.country_code == country_code,
            models.User.mobile_number == mobile,
            models.User.role == role
        )
    ).first()
    if user:
        if user.role == 'doctor':
            if user.doctor_profile and (user.profile_completed and user.availability_set and user.doctor_profile.has_bank_account):
                is_verified = user.doctor_profile.is_verified if user.doctor_profile.is_verified != None else True
            else:
                is_verified = user.is_active
            if not is_verified:
                response.status_code = status.HTTP_400_BAD_REQUEST
                return ApiResponse(success=False, status=400, error="Your profile is not approved by admin.")
            is_active = user.is_active
            if not is_active:
                response.status_code = status.HTTP_400_BAD_REQUEST
                return ApiResponse(success=False, status=400, error="Your profile is currently inactive. Please reach out to the admin for assistance. ")
        else:
            is_active = user.is_active
            if not is_active:
                response.status_code = status.HTTP_400_BAD_REQUEST
                return ApiResponse(success=False, status=400, error="Your profile is currently inactive. Please reach out to the admin for assistance. ")
    otp_secret = pyotp.random_base32()

    # If user doesn't exist, create a new user
    if not user:
        user = models.User(
            country_code=country_code,
            mobile_number=mobile,
            role=payload.role,
            otp_secret=otp_secret,
            timezone=user_timezone
        )
        try:
            db.add(user)
            db.commit()
            db.refresh(user)
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=400, detail="User with this mobile and role already exists.")
        except Exception:
            db.rollback()
            raise HTTPException(status_code=500, detail="Error creating user. Please try again.")
    user.otp_secret = otp_secret

    if not user.timezone or user.timezone != user_timezone:
        user.timezone = user_timezone
    db.commit()

    # Use the user's existing or newly generated otp_secret

    # Generate OTP
    try:
        totp = pyotp.TOTP(user.otp_secret)
        otp = totp.now()
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Failed to generate OTP. Please try again later."
        )
    # encrypted_otp = encryption_service.encrypt_data(otp)

    # Send OTP (replace with your SMS or email logic)
    print(f"Login OTP for {user}: {otp}")  # Replace with actual email/SMS sending logic

    # Send OTP via TextLocal SMS
    # try:
    #     # Prepare message
    #     message = f"Your OTP is {otp}. It is valid for the next 5 minutes."
    #
    #     # Send SMS (ensure mobile number is in international format without '+')
    #     sms_sent = sms_service.send_sms(mobile_number=mobile, message=message)
    #     if not sms_sent:
    #         raise HTTPException(status_code=500, detail="Failed to send OTP. Please try again.")
    # except HTTPException as he:
    #     raise he
    # except Exception as e:
    #     raise HTTPException(status_code=500, detail="Failed to send OTP. Please try again.")

    return {"message": "OTP sent successfully", "otp": otp}


@router.post("/verify-login-otp")
def verify_otp_and_login(
        response: Response,
        payload: schemas.VerifyOTPSchema,
        request: Request,
        db: Session = Depends(get_db)
):
    # Validate country code and mobile number
    country_code = validate_country_code(payload.country_code)
    mobile = validate_mobile_number(payload.mobile)
    role = payload.role

    # Combine to form full mobile number
    full_mobile = f"{country_code}{mobile}"

    # Find the user by mobile number and role
    user = db.query(models.User).filter(
        and_(
            models.User.country_code == country_code,
            models.User.mobile_number == mobile,
            models.User.role == role
        )
    ).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found or role mismatch")
    else:
        session = db.query(models.LoginSession).filter(
            models.LoginSession.user_id == user.id,
            models.LoginSession.is_active == True,
            models.LoginSession.mobile_number == mobile,
            models.LoginSession.role == role
        ).first()
        if session:
            if payload.logout_all:
                db.delete(session)
                db.commit()
            else:
                response.status_code = status.HTTP_400_BAD_REQUEST
                return ApiResponse(success=False, status=400,
                                   error="You are already logged in on another device. Please log out from that device before continuing.",
                                   is_login=True)
    try:
        totp = pyotp.TOTP(user.otp_secret)
        is_valid_otp = totp.verify(payload.otp, valid_window=1)  # Allow +/- 30 seconds tolerance
        if not is_valid_otp:
            raise HTTPException(status_code=400, detail="Invalid or expired OTP")
    except Exception as e:
        if "Invalid" in str(e) or "Expired" in str(e):
            raise HTTPException(status_code=400, detail="Invalid or expired OTP")
        raise HTTPException(status_code=500, detail="OTP verification failed.")

    # Get IP and device information
    device_id: str = request.headers.get("device-id", "")
    if device_id:
        device_id = device_id.strip()
    else:
        # set device id to test if the requests are coming from postman or swagger
        device_id = "development-mode"
    ip_address = request.client.host
    user_agent = request.headers.get("user-agent", "Unknown Device")
    user_agent_parsed = parse(user_agent)
    device_info = f"{user_agent_parsed.browser} on {user_agent_parsed.os} ({user_agent_parsed.device})"

    # Check for existing active sessions for this user and role
    existing_session = (
        db.query(models.LoginSession)
        .filter(
            models.LoginSession.user_id == user.id,
            models.LoginSession.role == role,  # Filter by role
            models.LoginSession.device_id == device_id,
            models.LoginSession.is_active == True,
            models.LoginSession.mobile_number == mobile
        )
        .first()
    )

    # Initialize flag for sending notification
    send_notification = False

    # Handle existing session
    if existing_session:
        # Check if any critical session information has changed
        if (
            existing_session.ip_address != ip_address or
            existing_session.device_info != device_info
        ):
            send_notification = True

            # Update session details
            existing_session.ip_address = ip_address
            existing_session.device_info = device_info
            existing_session.created_at = datetime.utcnow()
            db.commit()
    else:
        # Deactivate all other active sessions for the user-role combination and update deactivated_at
        db.query(models.LoginSession).filter(
            models.LoginSession.user_id == user.id,
            models.LoginSession.role == role,
            models.LoginSession.is_active == True
        ).update(
            {"is_active": False, "deactivated_at": datetime.utcnow()},
            synchronize_session=False
        )
        db.commit()

        # Create a new session
        new_session = models.LoginSession(
            user_id=user.id,
            role=role,  # Assign role to session
            device_id=device_id,
            ip_address=ip_address,
            device_info=device_info,
            mobile_number=mobile

        )
        db.add(new_session)
        db.commit()

        send_notification = True

    # Generate JWT token
    access_token = create_access_token(
        data={"sub": str(user.id), "role": user.role, "device_id": device_id},
    )

    # Check doctor verified or not
    is_verified = None
    has_bank_account = None
    if user.profile_completed and user.role == "doctor":
        is_verified = user.doctor_profile.is_verified
        has_bank_account = user.doctor_profile.has_bank_account

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "profile_completed": user.profile_completed,
        "is_availability_set": user.availability_set,
        "is_verified": str(is_verified) if is_verified is not None else None,
        "has_bank_account": str(has_bank_account) if has_bank_account is not None else None,
    }


@router.get("/logout", response_model=dict)
def logout(
    request: Request,
    db: Session = Depends(get_db),
):
    # Capture device_id from request headers
    # Extract role from JWT token payload
    token = request.headers.get("Authorization")
    if not token or not token.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid authorization header")
    token = token[7:]
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Could not decode token")
    role = payload.get("role")
    user_id: str = payload.get("sub")

    if not role:
        raise HTTPException(status_code=401, detail="Role not found in token")

    # Fetch the active session for the current user and device_id
    active_session = (
        db.query(models.LoginSession)
        .filter(
            models.LoginSession.user_id == user_id,
            models.LoginSession.is_active == True,
            models.LoginSession.role == role
        )
        .first()
    )

    if not active_session:
        raise HTTPException(status_code=404, detail="Active session not found")

    # Deactivate the session
    db.delete(active_session)
    db.commit()

    return {"message": "Logged out from current device"}


@router.get("/user/details", response_model=schemas.UserDetailsResponse)
def get_user_details(current_user: models.User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "role": current_user.role,
    }


@router.post("/resend-otp")
def resend_otp(payload: schemas.ResendOTPSchema, db: Session = Depends(get_db)):
    # Validate country code and mobile number
    country_code = validate_country_code(payload.country_code)
    mobile = validate_mobile_number(payload.mobile)
    role = payload.role

    full_mobile = f"{country_code}{mobile}"

    # Find the user by country code and mobile number with role
    user = db.query(models.User).filter(
        and_(
            models.User.country_code == country_code,
            models.User.mobile_number == mobile,
            models.User.role == role
        )
    ).first()

    # If user doesn't exist, create a new user
    if not user:
        otp_secret = pyotp.random_base32()
        user = models.User(
            country_code=country_code,
            mobile_number=mobile,
            role=payload.role,
            otp_secret=otp_secret
        )
        try:
            db.add(user)
            db.commit()
            db.refresh(user)
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=400, detail="User with this mobile and role already exists.")
        except Exception:
            db.rollback()
            raise HTTPException(status_code=500, detail="Error creating user. Please try again.")

    # Use the user's existing or newly generated otp_secret
    otp_secret = user.otp_secret

    # Generate a new OTP
    try:
        totp = pyotp.TOTP(otp_secret)
        otp = totp.now()
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Failed to generate OTP. Please try again later."
        )

    # Send the OTP via SMS or email

    # Log OTP for debugging (optional, secure environments only)

    return {"message": "OTP resent successfully", "otp": {otp}}


@router.post("/onboarding-patient", response_model=dict)
def complete_onboarding_patient(
    full_name: str = Form(...),
    email: EmailStr = Form(...),
    address: Optional[str] = Form(None),
    age: Optional[float] = Form(None),
    gender: Optional[schemas.GenderEnum] = Form(None),
    blood_group: Optional[schemas.BloodGroupEnum] = Form(None),
    diseases: Optional[str] = Form(default="{}"),
    allergies: Optional[str] = Form(default="{}"),
    profile_picture: Optional[UploadFile] = File(None),  # Accept the profile picture as a file
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Complete patient onboarding by updating their profile and uploading a profile picture.
    """
    diseases_data = json.loads(diseases)
    allergies_data = json.loads(allergies)
    # Ensure the user is a patient
    if current_user.role != "patient":
        raise HTTPException(status_code=403, detail="Unauthorized. Only patients can onboard here.")

    # Validate and update User table with name and email
    current_user.full_name = full_name
    current_user.email = email
    current_user.profile_completed = True

    # Update or create patient profile
    patient_profile = db.query(models.PatientProfile).filter(models.PatientProfile.user_id == current_user.id).first()
    if not patient_profile:
        patient_profile = models.PatientProfile(user_id=current_user.id)
        db.add(patient_profile)

    # Update patient profile fields
    if address is not None:
        patient_profile.address = address

    if age is not None:
        patient_profile.age = age

    if gender is not None:
        patient_profile.gender = gender.value.lower()

    if blood_group is not None:
        patient_profile.blood_group = blood_group.value

    patient_profile.disease = diseases_data

    patient_profile.allergic = allergies_data

    # Handle profile picture upload
    if profile_picture:
        # Validate the file type
        if profile_picture.content_type not in ALLOWED_IMAGE_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid image type. Only JPEG and PNG are allowed."
            )

        # Save the profile picture using the utility function
        try:
            saved_path = save_upload_file(PATIENT_PROFILE_PICTURES_DIR, profile_picture)
            patient_profile.profile_picture = saved_path
        except HTTPException as e:
            raise e  # Re-raise the HTTPException from save_upload_file
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to upload profile picture: {str(e)}"
            )

    try:
        db.commit()
        db.refresh(patient_profile)

        # create wallet for patient if the onboarding is completed
        patient_wallet = wm.Wallet(user_id=current_user.id)
        db.add(patient_wallet)
        db.commit()
        db.refresh(patient_wallet)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"An error occurred during patient onboarding: {str(e)}"
        )



    return {"message": "Patient onboarding completed successfully."}


@router.post("/onboarding-doctor", response_model=dict)
def complete_doctor_profile(
    video: Optional[UploadFile] = File(None),
    profile_picture: Optional[UploadFile] = File(None),
    qualifications: List[str] = Form(...),
    proof_of_qualifications: List[UploadFile] = File(...),
    certifications: Optional[List[UploadFile]] = File(None),
    doctor_title: str = Form(...),
    full_name: str = Form(...),
    email: EmailStr = Form(...),
    specialization: List[str] = Form(...),
    experience: Optional[str] = Form(None),
    languages_spoken: Optional[List[str]] = Form(None),
    about: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    # Ensure the user is a doctor
    if current_user.role != "doctor":
        raise HTTPException(status_code=403, detail="Unauthorized. Only doctors can onboard here.")

    # Update User table with name and email
    current_user.full_name = full_name
    current_user.email = email
    current_user.profile_completed = True

    # Update or create doctor profile
    doctor_profile = db.query(models.DoctorProfile).filter(models.DoctorProfile.user_id == current_user.id).first()
    if not doctor_profile:
        doctor_profile = models.DoctorProfile(user_id=current_user.id)
        db.add(doctor_profile)

    if experience is not None:
        doctor_profile.experience = experience

    doctor_profile.doctor_title = doctor_title
    doctor_profile.specialization = ",".join(specialization)
    doctor_profile.languages_spoken = ",".join(languages_spoken) if languages_spoken else ""

    if about:
        doctor_profile.about = about.strip()

    # Handle qualifications
    if qualifications is not None:
        doctor_profile.qualifications = ",".join(qualifications)

    # Handle proof of qualifications uploads
    try:
        saved_qualifications = [
            save_upload_file(QUALIFICATIONS_DIR, file) for file in proof_of_qualifications
        ]
        doctor_profile.proof_of_qualifications = ",".join(saved_qualifications)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save qualifications: {str(e)}"
        )

    # Handle certifications uploads
    if certifications:
        try:
            saved_certifications = [
                save_upload_file(CERTIFICATIONS_DIR, file) for file in certifications
            ]
            doctor_profile.certification = ",".join(saved_certifications)
        except Exception as e:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to save certifications: {str(e)}"
            )

    # Handle profile picture uploads (only if provided)
    if profile_picture:
        if profile_picture.content_type not in ALLOWED_IMAGE_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid image type. Only JPEG and PNG are allowed for profile picture."
            )
        try:
            saved_path = save_upload_file(DOCTOR_PROFILE_PICTURE_DIR, profile_picture)
            doctor_profile.profile_picture = saved_path
        except Exception as e:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to upload profile picture: {str(e)}"
            )

    # Handle video upload (optional)
    if video:
        try:
            # Save the video file
            saved_video = save_upload_videos_file(DOCTOR_VIDEOS_DIR, video)
            doctor_profile.video_path = saved_video
        except HTTPException as e:
            db.rollback()
            raise e  # Re-raise to send the original HTTPException
        except Exception as e:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to save video: {str(e)}"
            )

    try:
        db.commit()
        db.refresh(doctor_profile)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"An error occurred during profile onboarding: {str(e)}"
        )

    return {"message": "Doctor onboarding completed successfully."}

# ------------------------------------------------------------------------------
# Patient profile editing
# ------------------------------------------------------------------------------

@router.put("/edit-patient-profile", response_model=dict)
def edit_patient_profile(
    full_name: Optional[str] = Form(None),
    email: Optional[EmailStr] = Form(None),
    address: Optional[str] = Form(None),
    age: Optional[float] = Form(None),
    gender: Optional[schemas.GenderEnum] = Form(None),
    blood_group: Optional[schemas.BloodGroupEnum] = Form(None),
    diseases: Optional[str] = Form(default="{}"),
    allergies: Optional[str] = Form(default="{}"),
    profile_picture: Optional[UploadFile] = File(None),
    delete_picture: Optional[bool] = Form(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    diseases_data = json.loads(diseases)
    allergies_data = json.loads(allergies)
    # Ensure the user is a patient
    """
    Edit the patient profile. Only patients are allowed.
    """
    if current_user.role != "patient":
        raise HTTPException(status_code=403, detail="Only patients can edit their profile.")

    # Update basic user details if provided.
    if full_name:
        current_user.full_name = full_name
    if email:
        current_user.email = email

    # Retrieve the existing patient profile.
    patient_profile = db.query(models.PatientProfile).filter(models.PatientProfile.user_id == current_user.id).first()
    if not patient_profile:
        raise HTTPException(status_code=404, detail="Patient profile not found.")

    # Update patient profile fields
    if address is not None:
        patient_profile.address = address
    if age is not None:
        patient_profile.age = age
    if gender is not None:
        patient_profile.gender = gender.value.lower()
    if blood_group is not None:
        patient_profile.blood_group = blood_group.value

    # Convert comma-separated string into a cleaned comma-separated list

    patient_profile.disease = diseases_data

    patient_profile.allergic = allergies_data

    # Handle profile picture upload if provided.
    if delete_picture:
        patient_profile.profile_picture = None

    elif profile_picture:
        allowed_image_types = ["image/jpeg", "image/png"]
        if profile_picture.content_type not in allowed_image_types:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid image type. Only JPEG and PNG are allowed."
            )
        try:
            saved_path = save_upload_file(PATIENT_PROFILE_PICTURES_DIR, profile_picture)
            patient_profile.profile_picture = saved_path
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to upload profile picture: {str(e)}"
            )

    try:
        db.commit()
        db.refresh(patient_profile)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error updating patient profile: {str(e)}"
        )

    return {"message": "Patient profile updated successfully."}


# ------------------------------------------------------------------------------
# Doctor profile editing
# ------------------------------------------------------------------------------

@router.put("/edit-doctor-profile", response_model=dict)
def edit_doctor_profile(
    doctor_title: Optional[str] = Form(None),
    full_name: Optional[str] = Form(None),
    email: Optional[EmailStr] = Form(None),
    specialization: Optional[List[str]] = Form(None),
    consultation_fee: Optional[float] = Form(None),
    experience: Optional[str] = Form(None),
    languages_spoken: Optional[List[str]] = Form(None),
    about: Optional[str] = Form(None),
    qualifications: Optional[List[str]] = Form(None),
    # Files for proof of qualifications (at least one should be provided if updating)
    proof_of_qualifications: Optional[List[UploadFile]] = File(None),
    certifications: Optional[List[UploadFile]] = File(None),
    profile_picture: Optional[UploadFile] = File(None),
    delete_picture: Optional[bool] = Form(None),
    video: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Edit the doctor profile. Only doctors are allowed.
    """
    if current_user.role != "doctor":
        raise HTTPException(status_code=403, detail="Only doctors can edit their profile.")

    # Update basic user details if provided.
    if full_name:
        current_user.full_name = full_name
    if email:
        current_user.email = email

    # Retrieve the existing doctor profile.
    doctor_profile = db.query(models.DoctorProfile).filter(models.DoctorProfile.user_id == current_user.id).first()
    if not doctor_profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    # Update doctor profile fields if provided.
    if specialization is not None:
        doctor_profile.specialization = ",".join(specialization)
    if consultation_fee is not None:
        doctor_profile.consultation_fee = consultation_fee

    if experience is not None:
        doctor_profile.experience = experience

    if languages_spoken is not None:
        doctor_profile.languages_spoken = ",".join(languages_spoken)
    if about is not None:
        doctor_profile.about = about.strip()
    if qualifications is not None:
        doctor_profile.qualifications = ",".join(qualifications)

    if proof_of_qualifications:
        try:
            new_proofs = [save_upload_file(QUALIFICATIONS_DIR, file) for file in proof_of_qualifications]
            if doctor_profile.proof_of_qualifications:
                existing_proofs = [pq.strip() for pq in doctor_profile.proof_of_qualifications.split(",") if pq.strip()]
            else:
                existing_proofs = []
            all_proofs = existing_proofs + new_proofs
            doctor_profile.proof_of_qualifications = ",".join(all_proofs)
        except Exception as e:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to update proof of qualifications: {str(e)}"
            )

    # Handle certifications file uploads by appending new files.
    if certifications:
        try:
            new_certs = [save_upload_file(CERTIFICATIONS_DIR, file) for file in certifications]
            if doctor_profile.certification:
                existing_certs = [cert.strip() for cert in doctor_profile.certification.split(",") if cert.strip()]
            else:
                existing_certs = []
            all_certs = existing_certs + new_certs
            doctor_profile.certification = ",".join(all_certs)
        except Exception as e:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to update certifications: {str(e)}"
            )

    if delete_picture:
        doctor_profile.profile_picture = None


    # Handle profile picture upload.
    elif profile_picture:

        allowed_image_types = ["image/jpeg", "image/png"]
        if profile_picture.content_type not in allowed_image_types:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid image type. Only JPEG and PNG are allowed for profile picture."
            )
        try:
            saved_path = save_upload_file(DOCTOR_PROFILE_PICTURE_DIR, profile_picture)
            doctor_profile.profile_picture = saved_path
        except Exception as e:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to update profile picture: {str(e)}"
            )

    # Handle video upload.
    if video:
        try:
            saved_video = save_upload_videos_file(DOCTOR_VIDEOS_DIR, video)

            doctor_profile.video_path = saved_video
        except Exception as e:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to update video: {str(e)}"
            )
    if doctor_title:
        doctor_profile.doctor_title = doctor_title

    try:
        db.commit()
        db.refresh(doctor_profile)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error updating doctor profile: {str(e)}"
        )

    return {"message": "Doctor profile updated successfully."}


@router.delete("/doctor/certification", response_model=dict, status_code=status.HTTP_200_OK)
def delete_certification_image(
    image_path: str = Query(..., description="The file path or unique identifier of the certification image to delete"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(role_required("doctor"))
):
    """
    Delete a certification image from the doctor's profile.
    """
    doctor_profile = db.query(models.DoctorProfile).filter(models.DoctorProfile.user_id == current_user.id).first()
    if not doctor_profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    if not doctor_profile.certification:
        raise HTTPException(status_code=404, detail="No certification images found.")

    existing_certs = [cert.strip() for cert in doctor_profile.certification.split(",") if cert.strip()]
    if image_path not in existing_certs:
        raise HTTPException(status_code=404, detail="Certification image not found.")

    updated_certs = [cert for cert in existing_certs if cert != image_path]
    doctor_profile.certification = ",".join(updated_certs) if updated_certs else None

    db.add(doctor_profile)
    try:
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error deleting certification image: {str(e)}")

    # Optional: Remove the physical file from disk.
    # import os
    # if os.path.exists(image_path):
    #     os.remove(image_path)

    return {"message": "Certification image deleted successfully."}


@router.delete("/doctor/proof-of-qualification", response_model=dict, status_code=status.HTTP_200_OK)
def delete_proof_of_qualification_image(
    image_path: str = Query(..., description="The file path or unique identifier of the proof of qualification image to delete"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(role_required("doctor"))
):
    """
    Delete a proof-of-qualification image from the doctor's profile.
    """
    doctor_profile = db.query(models.DoctorProfile).filter(models.DoctorProfile.user_id == current_user.id).first()
    if not doctor_profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    if not doctor_profile.proof_of_qualifications:
        raise HTTPException(status_code=404, detail="No proof of qualification images found.")

    existing_proofs = [proof.strip() for proof in doctor_profile.proof_of_qualifications.split(",") if proof.strip()]
    if image_path not in existing_proofs:
        raise HTTPException(status_code=404, detail="Proof of qualification image not found.")

    updated_proofs = [proof for proof in existing_proofs if proof != image_path]
    doctor_profile.proof_of_qualifications = ",".join(updated_proofs) if updated_proofs else None

    db.add(doctor_profile)
    try:
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error deleting proof of qualification image: {str(e)}")

    # Optional: Remove the physical file from disk.
    # import os
    # if os.path.exists(image_path):
    #     os.remove(image_path)

    return {"message": "Proof of qualification image deleted successfully."}


# Google OAuth2 session
oauth = OAuth2Session(
    client_id=settings.google_client_id,
    redirect_uri=settings.google_redirect_uri,
    scope=["openid", "email", "profile"]
)

# Authenticate with Google
@router.get("/google/login")
def google_login():
    authorization_url, _ = oauth.authorization_url(settings.google_authorization_url)
    return RedirectResponse(authorization_url)


@router.get("/google/callback")
def google_callback(code: str, role: str, db: Session = Depends(get_db)):
    # Validate role
    if role not in ["doctor", "patient", "pharmacy", "delivery"]:
        raise HTTPException(status_code=400, detail="Invalid role specified.")
    try:
        # Fetch token and user info from Google
        token = oauth.fetch_token(
            settings.google_token_url,
            client_secret=settings.google_client_secret,
            code=code
        )
        user_info = oauth.get(settings.google_userinfo_url).json()
    except Exception as e:
        raise HTTPException(status_code=400, detail="Failed to fetch Google token or user info.")

    # Check if user exists in the database
    user = db.query(models.User).filter(models.User.email == user_info["email"]).first()

    if not user:
        # Create a new user if not exists
        user = models.User(
            email=user_info["email"],
            first_name=user_info["given_name"],
            last_name=user_info["family_name"],
            hashed_password="",  # Not required for Google login
            is_active=True,
            role=role  # Assign the role provided
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    # Generate JWT Token
    access_token = create_access_token({"sub": str(user.id), "role": user.role})

    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/check-user-account-status")
def check_user_account_status(request: Request, db: Session = Depends(get_db)):
    token = request.headers.get("Authorization")
    if not token or not token.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid authorization header")
    token = token[7:]  # Remove "Bearer " prefix
    # Decode token
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Could not decode token")
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="User ID not found in token")
    # Get user from DB
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Check user status
    if not user.is_active and user.role == "patient":
        return {"status": "inactive", "message": "Your profile is inactive. You cannot log in."}

    return {"status": "active", "message": "Your profile is active."}