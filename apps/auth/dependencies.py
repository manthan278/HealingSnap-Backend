from fastapi import Depends, HTTPException, status, Request, Response
from jose import JWTError
from sqlalchemy.orm import Session
from fastapi.responses import RedirectResponse
from .token import decode_access_token
from .. import models
from ..core.response import ApiResponse
from ..database import get_db

def get_current_user(response: Response,request: Request, db: Session = Depends(get_db)):
    # Validates the JWT access token manually and retrieves the user from the database.
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    # Extract the token from the Authorization header
    token = request.headers.get("Authorization")
    if token and token.startswith("Bearer "):
        token = token[7:] # Remove the "Bearer " prefix
    else:
        token = request.cookies.get("user_token")
    if not token:
        raise credentials_exception
    # Decode the token using your custom decode function
    payload = decode_access_token(token)
    if not payload:
        raise credentials_exception

    # Extract the user ID (sub) and role from the payload
    user_id: str = payload.get("sub")
    role: str = payload.get("role")
    if not user_id or not role:
        raise credentials_exception

    # Query the database to fetch the user with the specific role
    user = db.query(models.User).filter(
        models.User.id == user_id,
        models.User.role == role
    ).first()

    if user:
        if user.role == 'doctor':
            if user.doctor_profile and (user.profile_completed and user.availability_set and user.doctor_profile.has_bank_account):
                is_verified = user.doctor_profile.is_verified if user.doctor_profile.is_verified != None else True
            else:
                is_verified = user.is_active
        else:
            is_verified = user.is_active
        if not is_verified:
            raise credentials_exception
    device_token = request.headers.get("device-token", None)
    if device_token:
        session = db.query(models.LoginSession).filter(
            models.LoginSession.user_id == user_id,
            models.LoginSession.is_active == True,
            models.LoginSession.role == role
        ).first()
        if session and session.device_token is not device_token:
            session = db.query(models.LoginSession).filter(
                models.LoginSession.user_id == user_id,
                models.LoginSession.is_active == True,
                models.LoginSession.role == role
            ).first()
            session.device_token = device_token
            db.commit()
            db.refresh(session)

    if not user:
        raise credentials_exception

    return user

def role_required(role: str):
    def role_checker(current_user: models.User = Depends(get_current_user)):
        if not current_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication credentials were not provided.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if current_user.role != role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Requires '{role}', you are '{current_user.role}'.",
            )

        # Ensure profile is complete and exists
        if role == "patient":
            if not current_user.profile_completed or not current_user.patient_profile:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Profile onboarding incomplete. Please complete your patient profile."
                )
        elif role == "doctor":
            if not current_user.profile_completed or not current_user.doctor_profile:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Doctor's profile is incomplete or availability is not set."
                )

        return current_user

    return role_checker


def get_current_admin_user(response: Response,request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get("user_token")
    payload = decode_access_token(token)
    user_id = payload.get("sub")
    role = payload.get("role")
    current_user = db.query(models.User).filter(
        models.User.id == user_id,
        models.User.role == role,
        models.User.active_token == token
    ).first()
    if not current_user:
        response = RedirectResponse(url="/admin/login")
        response.delete_cookie("user_token")
        return response
    return current_user