import re
import shutil
from zoneinfo import ZoneInfo

from pydantic import EmailStr
from pytz import timezone
from fastapi import APIRouter, Request, Depends, Form, Response, UploadFile, File, HTTPException, Query, status, Body
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse,RedirectResponse,JSONResponse, FileResponse

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from datetime import datetime, time, date

from ..config import settings
from ..constants import ALLERGIES, DISEASES, APPOINTMENT_STATUSES
from ..constants import ALLOWED_IMAGE_TYPES, BANNER_TABS, PATIENT_COLUMNS, DEFAULT_COLUMNS
from ..core.base_schemas import NotificationResponseSchema, NotificationSchema

from ..core.utils.datetime_utils import minutes_to_hhmm, appointment_date_timestamp, convert_to_indian_timezone
from ..core.utils.excel_utils import generate_excel_file
from ..core.utils.report_utils import get_transactions_query, calculate_doctor_totals, fetch_transaction_data, \
    get_payments_transactions_query, check_for_unpaid_dues, calculate_patient_totals, excel_transaction_data, \
    calculate_overall_totals
from ..core.wallet_models import Wallet, WalletTransaction
from ..doctors.utils import construct_url
from ..models import User, DoctorProfile, Appointment, Payment, PatientProfile, Thread, ThreadMessages, DoctorPayout, \
    Notification, DoctorBankAccount
from .models import Banner
from .schemas import BannerBase, UserCreateUpdateSchema, BannerCreateBase
from ..database import get_db
from sqlalchemy import desc, or_, and_, exists, String, cast
from uuid import UUID
from urllib.parse import urljoin
import os
from passlib.context import CryptContext
from apps.auth import token
from apps.auth import dependencies
from typing import List, Optional, Dict
from apps.core.utils.base_utils import save_upload_file, save_upload_videos_file, convert_utc_to_local, \
    get_doctor_full_name
from pathlib import Path
from dotenv import load_dotenv
from PIL import Image
from io import BytesIO
from . import schemas as banner_schemas
from fixtures.models import Language,Qualification,Specialty
import logging
local_tz = timezone("Asia/Kolkata")
router = APIRouter()
logger = logging.getLogger(__name__)

load_dotenv()
BASE_URL = os.getenv("BASE_URL", "")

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
# create_access_token

router = APIRouter()


# Initialize Jinja2 templates
templates = Jinja2Templates(directory="apps/templates/super_admin/")
templates.env.globals['now'] = datetime.now

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def resize_image(file, target_width, target_height):
    with Image.open(file.file) as img:
        original_width, original_height = img.size
        set_width  = 1920
        set_height = 400
        if original_width <= set_width and original_height <= set_height:
            img_byte_arr = BytesIO()
            file.file.seek(0)
            img_byte_arr.write(file.file.read())
            img_byte_arr.seek(0)
            return img_byte_arr
        else:
            img = img.resize((target_width, target_height), Image.Resampling.LANCZOS)
            img_byte_arr = BytesIO()
            file_extension = file.filename.split(".")[-1].lower()

            if file_extension in ['jpg', 'jpeg']:
                img.save(img_byte_arr, format='JPEG', quality=95)  # Save as JPEG
            elif file_extension == 'png':
                img.save(img_byte_arr, format='PNG', quality=95)  # Save as PNG
            elif file_extension == 'webp':
                img.save(img_byte_arr, format='WEBP', quality=95)  # Save as WEBP
            else:
                raise ValueError("Unsupported image format")
            img_byte_arr.seek(0)
            return img_byte_arr


def clean_string(value: Optional[str]) -> Optional[str]:
    if value:
        # Strip leading/trailing spaces and replace multiple spaces with a single one
        return re.sub(r'\s+', ' ', value.strip())
    return value

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    user_token = request.cookies.get("user_token")

    if user_token:
        try:
            dependencies.decode_access_token(user_token)  # Validate token
            return RedirectResponse(url="/admin/dashboard", status_code=302)
        except Exception as e:
            pass
    # You can pass context variables to the template if needed
    return templates.TemplateResponse("login.html", {"request": request})

# Verify password
def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

@router.post("/login", response_class=HTMLResponse)
async def login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    # Fetch user from the database
    user = db.query(User).filter(User.email == email, or_(User.role == "super_admin", User.role == "support_admin", User.role == "emp_admin")).first()
    if not user:
        return templates.TemplateResponse("login.html", {"request": request, "error": "Invalid credentials"})

    # Check if the password matches
    # only for testing purposes
    if not user.role == "patient":
        if not verify_password(password, user.password):
            return templates.TemplateResponse("login.html", {"request": request, "error": "Invalid credentials"})

    # If login is successful, show the user info on the same page
    token_val = token.create_access_token(data={"sub": str(user.id),"role": user.role})
    user.active_token = token_val
    db.commit()
    if user.role == 'super_admin':
        response = RedirectResponse(url="/admin/dashboard",status_code=303)
    elif user.role == 'support_admin':
        response = RedirectResponse(url="/admin/support",status_code=303)
    else:
        response = RedirectResponse(url="/admin/dashboard",status_code=303)


    response.set_cookie(
        key="user_token",
        value=token_val,
        httponly=False,
        secure=False,
        max_age=86400
    )
    return response
@router.get("/admin-logout", name="admin_logout")
async def logout(response: Response):
    """
    Logout API to clear the user token cookie and redirect to login.
    """
    response = RedirectResponse(url="/admin/login", status_code=303)
    response.delete_cookie("user_token")  # Remove the user_token cookie
    return response


@router.get("/dashboard", response_class=HTMLResponse, name="dashboard")
async def dashboard(request: Request, db: Session = Depends(get_db), current_user: str = Depends(dependencies.get_current_admin_user)):
    if current_user is None:
        return RedirectResponse(url="/admin/admin-logout", status_code=303)

    doctors = db.query(DoctorProfile).join(DoctorProfile.user).filter(DoctorProfile.is_verified == True, User.is_active == True).all()
    patients = db.query(PatientProfile).join(PatientProfile.user).filter(User.is_active == True).all()

    # If token and user are valid, render the dashboard page
    if current_user.role == 'super_admin':
        return templates.TemplateResponse("index.html",
                                          {"request": request, "current_user": current_user, "doctors": doctors,
                                           "patients": patients})
    elif current_user.role == 'support_admin':
        return RedirectResponse(url="/admin/support",status_code=303)
    else:
        return templates.TemplateResponse("index.html",
                                          {"request": request, "current_user": current_user, "doctors": doctors,
                                           "patients": patients})



@router.get("/doctors-management", name="doctors_management")
async def doctors_management(request: Request,
                             per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page"),
                             page: int = Query(1, ge=1),
                             draw: int = Query(1, ge=1),
                             db: Session = Depends(get_db),current_user: str = Depends(dependencies.get_current_admin_user)):
    if current_user is None:
        return RedirectResponse(url="/admin/login", status_code=303)

    if request.method == "GET" and  request.headers.get("X-Requested-With") == "XMLHttpRequest":
        search = request.query_params.get('search[value]').strip()
        if search:
            query = db.query(User).filter(User.role == 'doctor', User.profile_completed == True, User.availability_set == True).join(DoctorProfile).join(DoctorBankAccount).filter(
                or_(
                    User.full_name.ilike(f"%{search}%"),
                    User.email.ilike(f"%{search}%")
                )
            )
        else:
            query = db.query(User).filter(
                User.role == 'doctor',
                User.profile_completed == True,
                User.availability_set == True
            ).join(DoctorProfile).join(DoctorBankAccount)
        total_records = query.count()

        doctors = (
            query
            .order_by(User.created_at.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )
        doctors_data = []
        for doctor in doctors:
            created_date = convert_to_indian_timezone(doctor.created_at)
            doctors_data.append({
                "id": str(doctor.id),
                "profile_id": str(doctor.doctor_profile.id),
                "name": doctor.full_name.capitalize(),
                "email": doctor.email if doctor.email else "N/a",
                "number": doctor.mobile_number,
                "status": doctor.is_active,
                "is_verified": doctor.doctor_profile.is_verified,
                "created_at": created_date,
                "actions": ""
            })

        return JSONResponse({
            "draw": draw,
            "recordsTotal": total_records,
            "recordsFiltered": total_records,
            "data": doctors_data
        })

    else:
        return templates.TemplateResponse("doctor_management.html",
                                          {"request": request, "doctors": [], "current_user": current_user})


@router.get("/patient-management", response_class=HTMLResponse,name="patient_management")
async def patient_management(request: Request,
                            per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page"),
                            page: int = Query(1, ge=1),
                            draw: int = Query(1, ge=1),
                            current_user: str = Depends(dependencies.get_current_admin_user),db: Session = Depends(get_db)):
    if current_user is None:
        return RedirectResponse(url="/admin/login", status_code=303)
    if request.method == "GET" and  request.headers.get("X-Requested-With") == "XMLHttpRequest":
        search = request.query_params.get('search[value]').strip()
        if search:
            query = db.query(User).filter(User.role == 'patient', User.profile_completed == True).filter(
                or_(
                    User.full_name.ilike(f"%{search}%"),
                    User.email.ilike(f"%{search}%")
                )
            )
        else:
            query = db.query(User).filter(
                User.role == 'patient', User.profile_completed == True
            )
        total_records = query.count()

        patients = (
            query
            .order_by(User.created_at.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )
        patient_data = []
        for patient in patients:
            created_date = convert_utc_to_local(patient.created_at)
            patient_data.append({
                "id": str(patient.id),
                "profile_id": str(patient.patient_profile.id),
                "name": patient.full_name.capitalize(),
                "email": patient.email if patient.email else "N/a",
                "number": patient.mobile_number,
                "status": patient.is_active,
                "created_at": created_date.strftime("%Y-%m-%d %H:%M"),
                "actions": ""

            })

        return JSONResponse({
            "draw": draw,
            "recordsTotal": total_records,
            "recordsFiltered": total_records,
            "data": patient_data
        })

    else:
        return templates.TemplateResponse("patient_management.html", {"request": request, "data": [],"current_user":current_user})

@router.post("/update-doctor-verification")
async def update_doctor_verification(
        action_type: Optional[str] = Form(None),
        profile_id: str = Form(...),
        db: Session = Depends(get_db)):
    try:
        profile_id_uuid = UUID(profile_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid profile ID format")
    if action_type and action_type not in ["approve", "disapprove", "active", "inactive"]:
        raise HTTPException(status_code=400, detail="Invalid action type")

    doctor_profile = db.query(DoctorProfile).filter(DoctorProfile.id == profile_id_uuid).with_for_update().first()
    if not doctor_profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found")
    if action_type == "approve":
        doctor_profile.is_verified = True
    if action_type == "disapprove":
        doctor_profile.is_verified = False
    if action_type == "active":
        doctor_profile.user.is_active = True
    if action_type == "inactive":
        doctor_profile.user.is_active = False
    db.commit()

    if action_type == "approve":
        existing_wallet = db.query(Wallet).filter(Wallet.user_id == doctor_profile.user.id).first()
        if not existing_wallet:
            doctor_wallet = Wallet(user_id=doctor_profile.user.id)
            db.add(doctor_wallet)
            db.commit()
        else:
            pass
    print(f"Doctor profile has been {action_type} successfully.")
    return {"success": True, "message": f"Doctor profile has been {action_type} successfully."}

@router.post("/update-patient-verification")
async def update_patient_verification(
        action: str = Form(...),
        profile_id: str = Form(...),
        db: Session = Depends(get_db)):
    try:
        profile_id_uuid = UUID(profile_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid profile ID format")

    if action not in ["approve", "disapprove"]:
        raise HTTPException(status_code=400, detail="Invalid action type")

    patient_profile = db.query(PatientProfile).filter(PatientProfile.id == profile_id_uuid).first()

    if not patient_profile:
        raise HTTPException(status_code=404, detail="Patient profile not found")
    patient_profile.user.is_active = action == "approve"
    db.commit()
    return {"success": True, "message": f"Patient profile has been {action}d successfully."}




@router.get("/patient-profile/{user_id}", response_class=HTMLResponse, name="patient_profile")
async def get_patient_profile(request: Request, user_id: str, db: Session = Depends(get_db),current_user: str = Depends(dependencies.get_current_admin_user)):
    if current_user is None:
        return RedirectResponse(url="/admin/login", status_code=303)
    try:
        user_id_uuid = UUID(user_id)  # Convert the user_id to UUID
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user ID format")

    # Fetch the user from the database
    user = db.query(User).filter(User.id == user_id_uuid).first()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    disease_list = user.patient_profile.disease.get('diseases') if user.patient_profile.disease else []
    allergy_list = user.patient_profile.allergic.get('allergies') if user.patient_profile.allergic else []
    other_disease_value = user.patient_profile.disease.get('Other') if user.patient_profile.disease else None
    if other_disease_value:
        disease_list.append('Other')
    other_allergy_value = user.patient_profile.allergic.get('Other') if user.patient_profile.allergic else None
    if other_allergy_value:
        allergy_list.append('Other')


    return templates.TemplateResponse("patient_profile.html", {
        "request": request,
        "patient": user,
        "current_user":current_user,
        "allergies": ALLERGIES,
        "diseases": DISEASES,
        "disease_list": disease_list,
        "allergy_list": allergy_list,
        "other_disease_value": other_disease_value,
        "other_allergy_value": other_allergy_value
    })

@router.get("/doctor-profile/{user_id}", response_class=HTMLResponse, name="doctor_profile")
async def get_doctor_profile(request: Request, user_id: str, db: Session = Depends(get_db),current_user: str = Depends(dependencies.get_current_admin_user)):
    if current_user is None:
        return RedirectResponse(url="/admin/login", status_code=303)
    try:
        user_id_uuid = UUID(user_id)  # Convert the user_id to UUID
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user ID format")
    languages  = db.query(Language).all()
    qualifications_data = db.query(Qualification).all()
    specialty = db.query(Specialty).all()
    # Fetch the user from the database
    user = db.query(User).filter(User.id == user_id_uuid).first()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    success_message = request.query_params.get("success_message")
    error_message   = request.query_params.get("error_message")
    # Get the list of certifications and qualifications
    certifications_list = []
    qualifications_list = []
    certifications = user.doctor_profile.certification.split(',') if user.doctor_profile.certification else []
    qualifications = user.doctor_profile.proof_of_qualifications.split(',') if user.doctor_profile.proof_of_qualifications else []
    for certification in certifications:
        certification_with_url = construct_url(certification)
        certifications_list.append(certification_with_url)
    for qualification in qualifications:
        qualification_with_url = construct_url(qualification)
        qualifications_list.append(qualification_with_url)

    week_days = {"monday": [], "tuesday": [], "wednesday": [], "thursday": [], "friday": [], "saturday": [],
                 "sunday": []}
    availabilities_sorted = sorted(user.availabilities, key=lambda x: x.session_order)

    for availability in availabilities_sorted:
        day_of_week = availability.day_of_week.strip().lower()
        session = availability.session_order
        from_time = minutes_to_hhmm(availability.from_time)
        to_time = minutes_to_hhmm(availability.to_time)
        duration = availability.duration
        if day_of_week in week_days:  # Ensure the day is valid
            week_days[day_of_week].append({'session': session, 'from_time': from_time, 'to_time': to_time, 'duration': duration})

    cheque_url = construct_url(user.doctor_profile.bank_account.cancelled_cheque) if user.doctor_profile.bank_account and user.doctor_profile.bank_account.cancelled_cheque else None

    return templates.TemplateResponse("doctor_profile.html", {
        "request": request,
        "doctor": user,
        "current_user":current_user,
        "success_message":success_message,
        "error_message":error_message,
        "certifications":certifications_list,
        "qualifications":qualifications_list,
        "week_days":week_days,
        "languages":languages,
        "qualifications_data":qualifications_data,
        "specialty_data":specialty,
        "cheque_url": cheque_url
    })

@router.get("/banner-management", response_class=HTMLResponse, name="banner_management")
async def banner_management(request: Request,
                            per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page"),
                            page: int = Query(1, ge=1),
                            draw: int = Query(1, ge=1),
                            db: Session = Depends(get_db),
                            current_user: str = Depends(dependencies.get_current_admin_user)):

    if current_user is None:
        return RedirectResponse(url="/admin/login", status_code=303)
    doctors = db.query(DoctorProfile).filter(DoctorProfile.is_verified == True).all()

    if request.method == "GET" and  request.headers.get("X-Requested-With") == "XMLHttpRequest":
        base_url = str(request.base_url)
        search = request.query_params.get('search[value]').strip()
        if search:
            query = db.query(Banner).filter(Banner.is_active == True)

            banner_query = query.filter(
                or_(
                    cast(Banner.location, String).ilike(f"%{search}%"),
                    Banner.banner_tab.ilike(f"%{search}%")
                )
            )

        else:
            banner_query = db.query(Banner).filter(Banner.is_active == True)
        total_records = banner_query.count()
        banners = (
            banner_query
            .order_by(Banner.created_at.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )
        banner_data = []
        for banner in banners:
            banner_data.append({
                "id": str(banner.id),
                "file": urljoin(base_url, banner.file),
                "order": banner.order,
                "screen": BANNER_TABS.get(banner.banner_tab).get('label'),
                "location": banner.location.capitalize(),
                "internal_link": {"user_id": str(banner.doctor_profile.user.id), "full_name": banner.doctor_profile.user.full_name.capitalize()} if banner.internal_link else "N/A",
                "external_link": banner.external_link if banner.external_link else "N/A",
                "actions": ""
            })

        return JSONResponse({
            "draw": draw,
            "recordsTotal": total_records,
            "recordsFiltered": total_records,
            "data": banner_data
        })

    else:
        return templates.TemplateResponse("banner.html",
                                          {"request": request, "banners": [], "doctors": doctors,
                                           "current_user": current_user, "tabs": BANNER_TABS})


@router.get("/banner/{banner_id}")
async def banner(banner_id: UUID, request: Request, db: Session = Depends(get_db)):
    base_url = str(request.base_url) 
    banner = db.query(Banner).filter(Banner.id == banner_id).first()
    if not banner:
        raise HTTPException(status_code=404, detail="Banner not found")

    # Serialize banner data
    banner_data = {
        "id": banner.id,
        "order": banner.order,
        "location": banner.location,
        "tab": banner.banner_tab,
        "internal_link": banner.internal_link,
        "external_link": banner.external_link,
        "file": banner.file,
    }
    if banner.file:
        file = urljoin(base_url, banner.file)
        banner_data["file"] = file
    # Fetch DoctorProfile data if internal_link is not None
    if banner.internal_link:
        doctor_profile = db.query(DoctorProfile).filter(DoctorProfile.id == banner.internal_link).first()
        if doctor_profile:
            banner_data["internal_link"] = {
                "id": doctor_profile.id,
                "name": doctor_profile.user.full_name,  
            }
        else:
            banner_data["internal_link"] = None

    return {"success": True, "message": "Banner fetched successfully!", "banner": banner_data}
    

@router.post("/create-banner")
def create_banner(
request:BannerCreateBase = Form(...),
file: UploadFile = File(None),
db: Session = Depends(get_db)
):
    try:
        # Save the uploaded file securely
        external_link=request.external_link
        internal_link=request.internal_link
        order=request.order
        location=request.location
        file_extension = file.filename.split(".")[-1]

        allowed_extensions = {"jpg", "jpeg", "png", "webp"}

        if file_extension.lower() not in allowed_extensions:
            return {"success": False, "message": "Invalid file format. Allowed: jpg, jpeg, png, webp."}
        if not (external_link or internal_link):
            return {"success": False, "message": "Either 'external_link' or 'internal_link' must be provided."}
            
        # Define the uploads folder path
        upload_folder = "uploads"  # Adjust if your apps folder is located elsewhere
        banner_folder = os.path.join(upload_folder, "banners")



        # Check if the uploads folder exists; if not, create it
        if not os.path.exists(banner_folder):
            os.makedirs(banner_folder)

        img_byte_arr = resize_image(file, 1920, 400)
        dynamic_file_name = f"{order}_{file.filename}"
        file_folder_path = os.path.join(banner_folder, dynamic_file_name)

        with open(file_folder_path, "wb") as buffer:
            shutil.copyfileobj(img_byte_arr, buffer)

        if order:
            if int(order) < 0:
                return {"success": False, "message": "Order value cannot be negative"}
            existing_banner = db.query(Banner).filter(and_(Banner.order == order, Banner.location == location, Banner.banner_tab == request.display_screen), Banner.is_active == True).first()
            if existing_banner:
                return {"success": False, "message": "Banner with this order already booked"}
        
        # Create new banner instance
        new_banner = Banner(
            order=order,
            location=location,
            banner_tab=request.display_screen,
            external_link=external_link,
            internal_link=internal_link,
            file=file_folder_path,
        )

        # Save the banner to the database
        db.add(new_banner)
        db.commit()
        db.refresh(new_banner)

        return {"success": True, "message": "Banner created successfully!"}

    except HTTPException as http_err:
        return {"success": False, "message":  http_err }
    except Exception as e:
        print(e)
        return {"success": False,"message":"Internal server error. Please try again."}
   
@router.put("/update-banner/{banner_id}", name="update_banner")
def update_banner(
    request:BannerBase,
    file: UploadFile = File(None),
    db: Session = Depends(get_db),
):
    banner_id = request.banner_id
    external_link = request.external_link
    internal_link = request.internal_link
    order = request.order
    location = request.location
    display_screen = request.display_screen

    banner = db.query(Banner).filter(Banner.id == banner_id).first()
    if not banner:
        raise HTTPException(status_code=404, detail="Banner not found")

    existing_banner = db.query(Banner).filter(
        and_(
            Banner.order == order,
            Banner.location == location,
            Banner.banner_tab == display_screen,
            Banner.id != banner_id 
        ), Banner.is_active == True
    ).first()

    if existing_banner:
        return {"success": False, "message": "A banner with this order, location, and display screen already exists."}

    if order is not None and int(order) < 0:
        return {"success": False, "message": "Order value cannot be negative"}

    if file:
        file_extension = file.filename.split(".")[-1].lower()
        allowed_extensions = {"jpg", "jpeg", "png", "webp"}
        if file_extension not in allowed_extensions:
            return {"success": False, "message": "Invalid file format. Allowed: jpg, jpeg, png, webp."}

        file_path = f"uploads/banners/{order}_{file.filename}"
        img_byte_arr = resize_image(file, 1920, 400)
        with open(file_path, "wb") as buffer:
            buffer.write(img_byte_arr.getvalue())

        banner.file = file_path

    banner.order = order
    banner.banner_tab = display_screen
    banner.location = location
    banner.external_link = external_link
    banner.internal_link = internal_link

    db.commit()
    db.refresh(banner)

    return {"success": True, "message": "Banner updated successfully!"}

@router.post("/delete-banner/{banner_id}", name="delete_banner")
async def delete_banner(banner_id: UUID, db: Session = Depends(get_db)):
    banner = db.query(Banner).filter(Banner.id == banner_id).with_for_update().first()
    if not banner:
        raise HTTPException(status_code=404, detail="Banner not found")
    banner.is_active = False
    db.add(banner)
    db.commit()
    return {"success": True, "message": "Banner deleted successfully!"}

@router.post("/update-doctor-profile", name="update_doctor_profile")
async def update_doctor_profile(
    user_id: str = Form(...),
    full_name: str = Form(...),
    email: str = Form(...),
    specialization: Optional[List[str]] = Form(None),
    consultation_fee: Optional[str] = Form(None),
    experience: Optional[str] = Form(None),
    languages_spoken: Optional[List[str]] = Form(None),
    about: Optional[str] = Form(None),
    qualifications: Optional[List[str]] = Form(None),
    profile_picture: Optional[UploadFile] = File(None),
    proof_of_qualifications: Optional[List[UploadFile]] = File(None),
    certifications: Optional[List[UploadFile]] = File(None),
    video: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(dependencies.get_current_admin_user),
):
    try:
        # Validate the user_id
        try:
            user_id_uuid = UUID(user_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid user ID format")

        # Fetch the user from the database
        user = db.query(User).filter(User.id == user_id_uuid).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        # Update basic user details
        user.full_name = clean_string(full_name)
        user.email = clean_string(email)

        # Fetch or create the DoctorProfile associated with this user
        doctor_profile = (
            db.query(DoctorProfile).filter(DoctorProfile.user_id == user.id).first()
        )
        consultation_fee_value = float(consultation_fee) if consultation_fee else None
        # Update the DoctorProfile fields
        doctor_profile.specialization = ",".join(specialization) if specialization else None
        doctor_profile.experience = experience
        doctor_profile.languages_spoken = ",".join(languages_spoken) if languages_spoken else None
        doctor_profile.about = clean_string(about)
        doctor_profile.consultation_fee = consultation_fee_value
        doctor_profile.qualifications = ",".join(qualifications) if qualifications else None

        # Handle file uploads
        # Handle profile picture upload
        if profile_picture and profile_picture.filename != "" and video.filename != None:
            allowed_image_types = ["image/jpeg", "image/png"]
            if profile_picture.content_type not in allowed_image_types:
                error_message = f'Invalid image type. Only {allowed_image_types} are allowed for profile pictures.'
                return RedirectResponse(
                    url=f"/admin/doctor-profile/{user_id}?error_message={error_message}",
                    status_code=303,
                )

            try:
                saved_path = save_upload_file(DOCTOR_PROFILE_PICTURE_DIR, profile_picture)
                doctor_profile.profile_picture = saved_path
            except Exception as e:
                db.rollback()
                error_message = f'Failed to upload profile picture:{str(e)}'
                return RedirectResponse(
                    url=f"/admin/doctor-profile/{user_id}?error_message={error_message}",
                    status_code=303,
                )

        # Handle video upload
        if video and video.filename != '' and video.filename != None:
            try:
                saved_video = save_upload_videos_file(DOCTOR_VIDEOS_DIR, video)

                doctor_profile.video_path = saved_video
            except Exception as e:
                db.rollback()
                error_message = f'Failed to save video: {str(e)}'
                return RedirectResponse(
                    url=f"/admin/doctor-profile/{user_id}?error_message={error_message}",
                    status_code=303,
                )

        if proof_of_qualifications and any(file.filename != '' and file.size > 0 for file in proof_of_qualifications) :
            try:
                existing_qualifications = doctor_profile.proof_of_qualifications.split(',') if doctor_profile.proof_of_qualifications else []

                saved_qualifications = [
                    save_upload_file(QUALIFICATIONS_DIR, file) for file in proof_of_qualifications
                ]
                updated_qualifications = existing_qualifications + saved_qualifications

                doctor_profile.proof_of_qualifications = ",".join(updated_qualifications)
            except Exception as e:
                db.rollback()
                error_message = f'Failed to save qualification: {str(e)}'
                return RedirectResponse(
                    url=f"/admin/doctor-profile/{user_id}?error_message={error_message}",
                    status_code=303,
                )
        if certifications and any(file.filename != '' and file.size > 0 for file in certifications):
            try:
                existing_certification = doctor_profile.certification.split(',') if doctor_profile.certification else []

                saved_certifications = [
                    save_upload_file(CERTIFICATIONS_DIR, file) for file in certifications
                ]
                updated_certification = existing_certification + saved_certifications

                doctor_profile.certification = ",".join(updated_certification)
            except Exception as e:
                db.rollback()
                error_message = f'Failed to save certifications: {str(e)}'
                return RedirectResponse(
                    url=f"/admin/doctor-profile/{user_id}?error_message={error_message}",
                    status_code=303,
                )

        # Commit changes to the database
        db.commit()
        return RedirectResponse(
            url=f"/admin/doctor-profile/{user_id}?success_message=Profile updated successfully.",
            status_code=303,
        )

    except Exception as e:
        db.rollback()
        return RedirectResponse(url="/admin/update-doctor-profile", status_code=303)


@router.post("/delete-file")
async def delete_file(action: str = Form(...),
    profile_id: str = Form(...),
    file_path: str = Form(...),
    db: Session = Depends(get_db)):
    # Convert profile_id to UUID if needed
    try:
        profile_id_uuid = UUID(profile_id)  # Convert profile_id to UUID
    except ValueError:
        return JSONResponse({"success": True, "message": "Invalid profile ID format"})

    # Fetch doctor profile
    doctor_profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == profile_id_uuid).first()
    if not doctor_profile:
        return JSONResponse({"success": True, "message": "Doctor profile not found"})

    # Delete the respective file based on action
    if action == "profile_picture":
        if doctor_profile.profile_picture:
            # Implement file deletion logic here, such as removing from storage
            doctor_profile.profile_picture = None
            db.commit()
            return JSONResponse({"success": True, "message": "Profile picture deleted"})
        else:
            return JSONResponse({"success": True, "message": "Profile picture not found"})

    if action == "video":
        if doctor_profile.video_path:
            # Implement video file deletion logic here
            doctor_profile.video_path = None
            db.commit()
            return JSONResponse({"success": True, "message": "Video deleted"})
        else:
            return JSONResponse({"success": True, "message":"Video not found"})

    if action == "certifications":
        if doctor_profile.certification:
            path_list = doctor_profile.certification.split(',')

            # Remove the file path if present
            if file_path in path_list:
                path_list.remove(file_path)
            if not path_list:
                doctor_profile.certification = None
            else:
                doctor_profile.certification = ','.join(path_list)
            db.commit()
            return JSONResponse({"success": True, "message": "Certification deleted"})
        else:
            return JSONResponse({"success":True, "message": "Certification not found"})

    if action == "qualifications":
        if doctor_profile.proof_of_qualifications:
            path_list = doctor_profile.proof_of_qualifications.split(',')
            # Prevent deleting the last qualification
            if len(path_list) == 1 and path_list[0] == file_path:
                return JSONResponse({"success": False, "message": "Cannot delete the last remaining qualification"})
            # Remove the file path if present
            if file_path in path_list:
                path_list.remove(file_path)

            # Update the proof_of_qualifications field
            doctor_profile.proof_of_qualifications = ','.join(path_list) if path_list else None
            db.commit()
            return JSONResponse({"success": True, "message": "Qualifications deleted"})
        else:
            return JSONResponse({"success": True, "message": "Qualification not found"})

@router.get("/appointment-history", response_class=HTMLResponse, name="appointment_history")
async def appointment_history(
        request: Request,
        per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page"),
        page: int = Query(1, ge=1),
        draw: int = Query(1, ge=1),
        db: Session = Depends(get_db),
        current_user: str = Depends(dependencies.get_current_admin_user),
        doctor: Optional[str] = Query(""),
        patient: Optional[str] = Query(""),
        status: Optional[str] = Query("")):
    if current_user is None:
        return RedirectResponse(url="/admin/login", status_code=303)

    doctors = db.query(DoctorProfile).join(DoctorProfile.user).filter(DoctorProfile.is_verified == True,
                                                                      User.is_active == True).all()
    patients = db.query(PatientProfile).join(PatientProfile.user).filter(User.is_active == True).all()
    status_list = []

    if request.method == "GET" and  request.headers.get("X-Requested-With") == "XMLHttpRequest":
        doctor_ids = []
        patient_ids = []
        search = request.query_params.get('search[value]').strip()
        if search:
            query = db.query(Appointment).filter(Appointment.status != 'draft')

            query = (query.join(
                DoctorProfile, DoctorProfile.id == Appointment.doctor_id
            ).join(
                PatientProfile, PatientProfile.id == Appointment.patient_id
            ).
            filter(
                or_(
                    DoctorProfile.user.has(User.full_name.ilike(f"%{search}%")),
                    PatientProfile.user.has(User.full_name.ilike(f"%{search}%"))
                )
            ))

        else:
            query = db.query(Appointment).filter(Appointment.status != 'draft')
        if doctor:
            doctor_ids = [str(d) for d in doctor.split(',') if d]
            query = query.filter(Appointment.doctor_id.in_(doctor_ids))
        if patient:
            patient_ids = [str(p) for p in patient.split(',') if p]
            query = query.filter(Appointment.patient_id.in_(patient_ids))
        if status:
            for val in status.split(','):


                if val == 'Active':
                    status_list.append('confirmed')
                    status_list.append('ongoing')
                elif val == 'In Dispute':
                    status_list.append('in_dispute')
                else:
                    status_list.append(val.lower())


            query = query.filter(Appointment.status.in_(status_list))

        total_records = query.count()

        appointments = (
            query
            .order_by(desc(Appointment.created_at))
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )

        appintments_data = []
        for appointment in appointments:
            from_time_hhmm = minutes_to_hhmm(appointment.from_time)

            appointment_start_datetime = datetime.combine(
                appointment.appointment_date.date(), time(*map(int, from_time_hhmm.split(":")))
            )
            appointment_date = convert_to_indian_timezone(appointment_start_datetime, appointment.patient.user.timezone if appointment and appointment.patient.user.timezone else "UTC", False)
            appintments_data.append({
                "id": str(appointment.id),
                "doctor_name": appointment.doctor.user.full_name.capitalize(),
                "patient_name": appointment.patient.user.full_name.capitalize(),
                "appointment_date": convert_to_indian_timezone(appointment_start_datetime, appointment.patient.user.timezone if appointment and appointment.patient.user.timezone else "UTC"),
                "status": appointment.status,
                "payment_status": appointment.payment_status,
                "actions": ""
            })

        doctors_data = [{"id": str(doctor.id), "full_name": doctor.user.full_name.capitalize()} for doctor in doctors]
        patients_data = [{"id": str(patient.id), "full_name": patient.user.full_name.capitalize()} for patient in patients]
        if status_list:
            status_list = [
                "Active" if status.lower() in ["confirmed", "ongoing"] else "In Dispute" if status.lower() == 'in_dispute' else status.capitalize()
                for status in status_list
            ]
        return JSONResponse({
            "draw": draw,
            "recordsTotal": total_records,
            "recordsFiltered": total_records,
            "data": appintments_data,
            "doctors": doctors_data,
            "patients": patients_data,
            "appointment_statuses":APPOINTMENT_STATUSES,
            "selected_doctors": doctor_ids,
            "selected_patients": patient_ids,
            "selected_status": status_list,
        })


    return templates.TemplateResponse(
        "appointment_history.html",
        {"request": request,"data":[],"current_user":current_user,"doctors":doctors,"patients":patients,"doctor_key":doctor,"patient_key":patient}
    )


@router.get("/appointment/{appointment_id}", response_class=HTMLResponse, name="appointment_detail")
async def appointment_detail(appointment_id: str, request: Request, db: Session = Depends(get_db),current_user: str = Depends(dependencies.get_current_admin_user)):
    # Fetch appointment details
    appointment = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found")

    from_time_hhmm = minutes_to_hhmm(appointment.from_time)

    appointment_start_datetime = datetime.combine(
        appointment.appointment_date.date(), time(*map(int, from_time_hhmm.split(":")))
    )
    appointment.from_time = from_time_hhmm
    appointment.to_time = minutes_to_hhmm(appointment.to_time)

    return templates.TemplateResponse("appointment_detail.html", {
        "request": request,
        "appointment": appointment,
        "appointment_start_datetime": appointment_start_datetime,
        "current_user":current_user,
    })


@router.get("/banners", response_model=banner_schemas.BannerListResponse, summary="List All Banners")
def list_all_banners(
        db: Session = Depends(get_db),
        page: int = Query(1, ge=1, description="Page number"),
        per_page: int = Query(10, ge=1, le=100, description="Number of banners per page"),
        location: Optional[str] = Query(None, description="Filter by banner location (header or footer)"),
        tab: Optional[str] = Query(None),
        is_active: Optional[bool] = Query(None, description="Filter by active status")
):
    """
    Retrieve a paginated list of banners for management.
    Optionally filter by location (header or footer) and active status.
    """
    if not tab:
        tab = "home"
    query = db.query(Banner).filter(Banner.banner_tab == tab, Banner.is_active == True)

    if location:
        query = query.filter(Banner.location == location)

    total = query.count()

    banners = query.order_by(Banner.order.asc()).all()
    if not banners:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No banners found.")

    # Convert datetime fields to Unix timestamps before returning
    banner_list = []
    for banner_item in banners:

        banner_list.append(
            banner_schemas.BannerListingResponse(
                id=banner_item.id,
                file=construct_url(banner_item.file),
                order=banner_item.order,
                location=banner_item.location,
                is_active=banner_item.is_active,
                external_link=banner_item.external_link,
                internal_link=banner_item.internal_link,
                created_at=banner_item.created_at.timestamp() if banner_item.created_at else None,
            )
        )

    return banner_schemas.BannerListResponse(
        total=total,
        page=page,
        per_page=per_page,
        banners=banner_list
    )

# support tab views start from here
@router.get("/support", name="support")
async def support(
    request: Request,
    db: Session = Depends(get_db),
    current_user: str = Depends(dependencies.get_current_admin_user),
    offset: int = 0,
    limit: int = 10
):
    if current_user is None:
        return RedirectResponse(url="/super_admin/login", status_code=303)

    # Fetch all threads where current_user super_admin
    if current_user.role == 'super_admin':
        threads_query = (
            db.query(Thread).filter(
                Thread.support_chat == True, Thread.support_chat_completed == True,
                exists().where(ThreadMessages.thread_id == Thread.id).correlate(Thread)

            ).order_by(Thread.created_at.desc())
        )
    else:
        threads_query = (
            db.query(Thread)
            .join(ThreadMessages)
            .join(User, or_(ThreadMessages.target_user_id == User.id, ThreadMessages.user_id == User.id))
            .filter(
                ThreadMessages.message_sent == True,
                        Thread.support_chat_completed == True,
                exists().where(ThreadMessages.thread_id == Thread.id).correlate(Thread),
                or_(
                    ThreadMessages.user_id == current_user.id,
                    ThreadMessages.target_user_id == current_user.id
                )
            ).order_by(Thread.created_at.desc())
        )

    if threads_query:
        threads = threads_query.offset(offset).limit(limit).all()
        # Collect user_ids involved in the conversation
        user_ids = {
            message.user_id if message.user_id != current_user.id else message.target_user_id
            for thread in threads for message in thread.messages
        }

        # Fetch patient profiles for users in the conversation
        patient_profiles = db.query(PatientProfile).filter(PatientProfile.user_id.in_(user_ids)).all()
        patient_dict = {profile.user_id: profile for profile in patient_profiles}

        patients = []
        for thread in threads:
            for message in thread.messages:
                patient_id = message.user_id if message.user_id != current_user.id else message.target_user_id
                patient_profile = patient_dict.get(patient_id)

                # check if the support member is super admin or not
                member = db.query(User).filter(User.id == message.user_id).first()
                if not member or not member.role in ['support_admin', 'super_admin']:
                    member = db.query(User).filter(User.id == message.target_user_id).first()

                if patient_profile and current_user.role != 'super_admin':
                    patient = {
                        "user_id": str(patient_profile.user_id),
                        "name": patient_profile.user.full_name.capitalize(),
                        "profile_picture_url": construct_url(patient_profile.profile_picture),
                        "thread_id": str(thread.id),
                        "thread_date_time": convert_to_indian_timezone(thread.created_at),
                        "member": member.full_name.capitalize() if member else "Support Admin"
                    }
                    if patient["thread_id"] not in {p["thread_id"] for p in patients}:
                        patients.append(patient)
                else:
                    patient_profile = patient_dict.get(message.user_id)
                    if not patient_profile:
                        patient_profile = patient_dict.get(message.target_user_id)

                    if patient_profile:
                        patient = {
                            "user_id": str(patient_profile.user_id) if patient_profile else "",
                            "name": patient_profile.user.full_name.capitalize(),
                            "profile_picture_url": construct_url(patient_profile.profile_picture),
                            "thread_id": str(thread.id),
                            "thread_date_time": convert_to_indian_timezone(thread.created_at),
                            "member": member.full_name.capitalize() if member else "Admin"
                        }

                        if patient["thread_id"] not in {p["thread_id"] for p in patients}:
                            patients.append(patient)
                            break
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JSONResponse(content={"patients": patients})

    return templates.TemplateResponse("support.html", {
        "request": request,
        "current_user": current_user,
        "patients": []
    })


@router.put("/patient-profile/update", summary="Update Patient Profile")
async def update_patient_profile(
    request: Request,
    user_id: UUID = Form(...),
    full_name: str = Form(...),
    email: EmailStr = Form(...),
    gender: str = Form(...),
    blood_group: str = Form(...),
    age: int = Form(...),
    patient_diseases: Optional[List[str]] = Form(default=[]),
    patient_allergy: Optional[List[str]] = Form(default=[]),
    other_disease: Optional[str] = Form(None),
    other_allergy: Optional[str] = Form(None),
    address: str = Form(""),
    profile_picture: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    patient = db.query(PatientProfile).filter(PatientProfile.user_id == user_id).first()
    user = db.query(User).filter(User.id == user_id).first()

    if not patient or not user:
        raise HTTPException(status_code=404, detail="Patient profile not found")

    # combine the other field text in the same array of disease and allergy
    diseases_data = {
        "diseases": patient_diseases
    }
    if "Other" in patient_diseases and other_disease:
        diseases_data["Other"] = other_disease
        diseases_data["diseases"] = [d for d in patient_diseases if d != "Other"]

    allergies_data = {
        "allergies": patient_allergy
    }
    if "Other" in patient_allergy and other_allergy:
        allergies_data["Other"] = other_allergy
        allergies_data["allergies"] = [a for a in patient_allergy if a != "Other"]

    # Example print to check structure
    print("Diseases Data:", diseases_data)
    print("Allergies Data:", allergies_data)
    patient.gender = gender
    patient.blood_group = blood_group
    patient.age = age
    patient.disease = diseases_data
    patient.allergic = allergies_data
    patient.address = address
    user.full_name = full_name
    user.email = email

    # Handle profile picture
    if profile_picture and profile_picture.filename:
        if profile_picture.content_type not in ALLOWED_IMAGE_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid image type. Only JPEG and PNG are allowed."
            )
        saved_path = save_upload_file(PATIENT_PROFILE_PICTURES_DIR, profile_picture)
        patient.profile_picture = saved_path
    else:
        patient.profile_picture = None

    db.commit()

    return {"message": "Profile updated successfully", "profile": patient}

@router.get("/get_chat_messages/{thread_id}/{patient_id}")
async def get_chat_messages(thread_id: UUID, patient_id: UUID, page: int = Query(1, ge=1), db: Session = Depends(get_db)):
    # Query the thread and its messages based on the thread ID
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    patient_profile = db.query(PatientProfile).filter(PatientProfile.user_id == patient_id).first()
    patient_obj = {'full_name': patient_profile.user.full_name, "profile_picture_url": construct_url(patient_profile.profile_picture)}
    base_url = f"{settings.media_base_url}uploads/"

    if thread:
        messages = []
        offset = (page - 1) * 10
        limited_messages = db.query(ThreadMessages).filter(ThreadMessages.thread_id == thread.id).order_by(ThreadMessages.created_at.desc()).offset(offset).limit(10).all()

        for message in limited_messages:
            file_url = urljoin(base_url, message.file) if message.file else None
            if message.target_user_id != patient_profile.user_id:
                type = "incoming"
            else:
                type = "outgoing"

            messages.append({
                "type": type,
                "message_id": message.id,
                "message": message.message,
                "file": file_url,
                "timestamp": message.created_at.timestamp()
            })
        return {"messages": messages, "patient_obj": patient_obj}
    return {"messages": [], "patient_obj": patient_obj}


@router.get("/dispute", response_class=HTMLResponse, name="dispute-cases")
async def dashboard(request: Request, current_user: str = Depends(dependencies.get_current_admin_user)):
    if current_user is None:
        return RedirectResponse(url="/admin/admin-logout", status_code=303)

    return templates.TemplateResponse("dispute_cases.html", {"request": request,"current_user":current_user})


@router.get("/disputed-appointments")
async def get_dispute_appointments(request: Request, page: int = Query(1, ge=1),
                            per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page"),
                            draw: int = Query(1, ge=1),
                            db: Session = Depends(get_db))-> Dict:
    search = request.query_params.get('search[value]').strip()
    if search:
        query = db.query(Appointment).filter(
            or_(
                Appointment.status == 'in_dispute',
                Appointment.dispute_reason.isnot(None)
            )
        )
    else:
        query = db.query(Appointment).filter(
            or_(
                Appointment.status == 'in_dispute',
                Appointment.dispute_reason.isnot(None)
            )
        )
    total_records = query.count()
    disputed_appointments = (
        query
        .order_by(Appointment.created_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    data = []
    for appointment in disputed_appointments:
        from_time_hhmm = minutes_to_hhmm(appointment.from_time)
        appointment_date = datetime.combine(appointment.appointment_date, time(*map(int, from_time_hhmm.split(":"))))

        appointment_date_str = appointment_date.strftime("%Y-%m-%d %H:%M")

        data.append({
            "appointment_date": appointment_date_str,
            "patient_name": appointment.patient.user.full_name.capitalize(),
            "doctor_name": appointment.doctor.user.full_name.capitalize(),
            "dispute_reason": appointment.dispute_reason,
            "admin_note": appointment.admin_note if appointment.admin_note else "N/A",
            "status": appointment.status,
            "actions": "",
            "appointment_id": appointment.id

        })

    return {
        "draw": draw,
        "recordsTotal": total_records,
        "recordsFiltered": total_records,
        "data": data
    }


@router.post("/appointments/{appointment_id}/update-status")
async def update_appointment_status(
    appointment_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(dependencies.get_current_admin_user)
):
    data = await request.json()
    status = data.get("status")
    note = data.get("note", "")

    if status not in ["completed", "refunded"]:
        raise HTTPException(status_code=400, detail="Invalid status")

    appointment = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found")

    appointment.status = status
    if status == "completed":
        appointment.admin_note = note
    else:
        appointment.cancel_reason = note
        appointment.cancelled_by = current_user.id

    db.commit()

    return {"message": f"Appointment marked as {status}"}

@router.get("/users", response_class=HTMLResponse, name="admin-users-list")
def users(
        request: Request,
        per_page: int = Query(10, ge=1, le=1000, description="Number of reviews per page"),
        page: int = Query(1, ge=1),
        draw: int = Query(1, ge=1),
        db: Session = Depends(get_db),
        current_user: str = Depends(dependencies.get_current_admin_user)
):
    if request.method == "GET" and  request.headers.get("X-Requested-With") == "XMLHttpRequest":
        search = request.query_params.get('search[value]').strip()
        if search:
            user_query = db.query(User).filter(User.role.in_(["support_admin", "emp_admin"])).filter(
                or_(
                    User.full_name.ilike(f"%{search}%"),
                    User.email.ilike(f"%{search}%")
                )
            )
        else:
            user_query = db.query(User).filter(User.role.in_(["support_admin", "emp_admin"])).filter()
        total_records = user_query.count()
        users = (
            user_query
            .order_by(User.created_at.desc())
            .offset((page-1) * per_page)
            .limit(per_page)
            .all()
        )
        data_to_return = []
        for user in users:
            data_to_return.append({
                "user_id": str(user.id),
                "full_name": user.full_name,
                "email": user.email,
                "phone_number": user.mobile_number,
                "role": user.role,
                "is_active": user.is_active,
                "actions": ""
            })

        return JSONResponse({
            "draw": draw,
            "recordsTotal": total_records,
            "recordsFiltered": total_records,
            "data": data_to_return
        })
    else:
        users = []
    return templates.TemplateResponse("user_list.html", {"request": request, 'current_user':current_user})




@router.post("/users/create/", name="admin-users-create")
@router.patch("/users/update/{user_id}", name="admin-users-update")
@router.get("/users/{user_id}", name="admin-users-get")
def users(
        request: Request,
        user_id: str= None,
        request_body : UserCreateUpdateSchema = Body(None),
        db: Session = Depends(get_db),
):
    if request.method == "GET" and user_id:
        user = db.query(User).filter(User.id==user_id).first()
        return {
            "success": True,
            "data":{
                "user_id": str(user.id),
                "full_name": user.full_name,
                "email": user.email,
                "phone_number": user.mobile_number,
                "role": user.role,
                "is_active": user.is_active,
            }
        }
    elif request.method == "POST":
        # Check if users exists with the same email and role in the database already
        user = db.query(User).filter(User.email == request_body.email, User.role == request_body.role).first()
        user_with_mobile_number = db.query(User).filter(
            User.mobile_number == request_body.mobile_number,
            User.role == request_body.role,
            User.country_code == request_body.country_code
        ).first()
        if user:
            return {'success': False, 'message': 'User with this email already exists'}
        elif user_with_mobile_number:
            return {'success': False, 'message': 'User with this number already exists'}
        else:
            user = User(
                full_name=request_body.full_name,
                email=request_body.email,
                mobile_number=request_body.mobile_number,
                country_code=request_body.country_code,
                role=request_body.role,
                is_active=True if request_body.is_active == "active" else False,
                password= pwd_context.hash(request_body.password),
                profile_completed = True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            return {'success': True, 'message': 'User created successfully'}
    elif request.method == "PATCH":
        # Update user details from request_body data
        user = db.query(User).filter(User.id==user_id).first()
        if not user:
            return {'success': False, 'message': 'User not found'}
        update_data = request_body.dict(exclude_unset=True)
        update_data.update({
            "is_active": True if request_body.is_active == "active" else False
        })
        for key, value in update_data.items():
            if key == "password":
                if value != "":
                    value = pwd_context.hash(value)
                    setattr(user, key, value)
            else:
                setattr(user, key, value)

        try:
            db.commit()
            db.refresh(user)
        except IntegrityError:
            return {'success': False, 'message': 'User with this mobile number and role already exists'}
        return {'success': True, 'message': 'User updated successfully'}
    else:
        raise HTTPException(status_code=405, detail="Method not allowed")


@router.post("/reports")
async def reports(
    request: Request,
    db=Depends(get_db)
):
    pay_dues = False
    form_data = await request.form()
    draw = int(form_data.get("draw", 1))
    page = int(form_data.get("page", 1))
    per_page = int(form_data.get("per_page", 10))
    doctor_id = form_data.get("doctor_id")
    patient_id = form_data.get("patient_id")
    status = form_data.get('status')
    doctor_ids = None
    patient_ids = None
    if doctor_id:
        doctor_ids = [str(d) for d in doctor_id.split(',') if d]
    if patient_id:
        patient_ids = [str(p) for p in patient_id.split(',') if p]

    start_date = form_data.get("start_date")
    end_date = form_data.get("end_date")
    search = form_data.get('search[value]').strip()
    transactions_data = []
    payments_info_patient = {}
    payments_info_doctor = {}
    patient_columns = None
    if doctor_ids and not patient_ids:
        query = get_transactions_query(db, doctor_ids, patient_id, start_date, end_date, search, status)
        patient_columns = False
    elif doctor_ids and patient_ids:

        query = get_transactions_query(db, doctor_ids, patient_ids, start_date, end_date, search, status)
        patient_columns = False
    elif patient_ids:
        query = get_payments_transactions_query(db, patient_ids, start_date, end_date, search)
        patient_columns = True
    else:
        query = get_transactions_query(db, doctor_ids, patient_ids, start_date, end_date, search, status)

    if doctor_id:
        pay_dues = check_for_unpaid_dues(db, doctor_ids)

    total_records = query.count() if query else 0

    if total_records:
        transactions = query.offset((page - 1) * per_page).limit(per_page).all()
        if doctor_id:
            payments_info_doctor = calculate_doctor_totals(db, doctor_ids, patient_ids, start_date, end_date, search, status)
        elif patient_id:
            payments_info_patient = calculate_patient_totals(db, patient_ids, start_date, end_date, search)
        elif doctor_ids and patient_ids:
            payments_info_doctor = calculate_doctor_totals(db, doctor_ids, patient_ids,  start_date, end_date, search, status)

        else:
            payments_info_doctor = calculate_overall_totals(db, start_date, end_date, search, status)
        transactions_data = fetch_transaction_data(transactions, patient_columns)

    return {
        "draw": draw,
        "data": transactions_data,
        "recordsTotal": total_records,
        "recordsFiltered": total_records,
        "payments_info_doctor": payments_info_doctor,
        "payments_info_patient": payments_info_patient,
        "pay_dues": pay_dues
    }


@router.get("/reports/columns", response_model=Dict[str, List[Dict[str, str]]])
async def get_report_columns(user_type: str = Query("default", description="User type: 'default' or 'patient'"),
                             current_user: str = Depends(dependencies.get_current_admin_user)):
    """
    API to return dynamic column definitions based on user type.
    """

    if user_type == "patient":
        return {"columns": PATIENT_COLUMNS}
    return {"columns": DEFAULT_COLUMNS}


@router.post("/doctors/{doctor_id}/pay-dues")
def pay_doctor_dues(doctor_id: str, db: Session = Depends(get_db)):
    now = datetime.now()

    doctor_profile = db.query(DoctorProfile).filter(DoctorProfile.id == doctor_id).first()
    if not doctor_profile:
        raise HTTPException(status_code=404, detail="Doctor not found")

    doctor_user_id = doctor_profile.user_id

    doctor_wallet = db.query(Wallet).filter(Wallet.user_id == doctor_user_id).first()
    if not doctor_wallet:
        raise HTTPException(status_code=404, detail="Doctor wallet not found")

    query = (
        db.query(WalletTransaction)
        .filter(
            WalletTransaction.wallet_id == doctor_wallet.id,
            WalletTransaction.transaction_type == 'Credit',
            WalletTransaction.is_paid == False
        )
        .order_by(WalletTransaction.transaction_timestamp.asc())
        .all()
    )

    unpaid_transactions = [
        txn for txn in query
        if txn.transaction_timestamp.year < now.year or
        (txn.transaction_timestamp.year == now.year and txn.transaction_timestamp.month < now.month)
    ]

    if not unpaid_transactions:
        raise HTTPException(status_code=400, detail="No unpaid dues found for previous months.")

    total_amount = sum(txn.amount for txn in unpaid_transactions)

    start_date = unpaid_transactions[0].transaction_timestamp.date()
    end_date = unpaid_transactions[-1].transaction_timestamp.date()

    for txn in unpaid_transactions:
        txn.is_paid = True

    payout_record = DoctorPayout(
        doctor_id=doctor_id,
        start_date=start_date,
        end_date=end_date,
        amount=total_amount,
        payout_date=datetime.utcnow()
    )
    db.add(payout_record)

    doctor_wallet.balance += total_amount

    db.commit()

    return {
        "success": True,
        "message": "Dues paid successfully.",

    }


@router.get("/export-excel", response_class=FileResponse)
def export_to_excel(
    doctor_id: Optional[str] = None,
    patient_id: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    status:Optional[str] = None,

    db: Session = Depends(get_db),
):
    search = None
    doctor_ids = None
    patient_ids = None
    if doctor_id:
        doctor_ids = [str(d) for d in doctor_id.split(',') if d]
    if patient_id:
        patient_ids = [str(p) for p in patient_id.split(',') if p]
    if doctor_ids and not patient_ids:
        transactions = get_transactions_query(db, doctor_ids, patient_ids, start_date, end_date, search, status).all()
        patient_columns = False

    elif doctor_ids and patient_ids:
        transactions = get_transactions_query(db, doctor_ids, patient_ids, start_date, end_date, search, status).all()
        patient_columns = False

    elif patient_ids:
        transactions = get_payments_transactions_query(db, patient_ids, start_date, end_date, search).all()
        patient_columns = True

    else:
        patient_columns = False
        transactions = get_transactions_query(db, doctor_ids, patient_ids, start_date, end_date, search, status)
    if transactions:
        data = excel_transaction_data(transactions, patient_columns)

        file_path = generate_excel_file(data)

        return FileResponse(file_path, headers={"Content-Disposition": f"attachment; filename=report.xlsx"})


@router.get("/notifications", response_model=NotificationResponseSchema)
def list_admin_notifications(db: Session = Depends(get_db), current_user: str = Depends(dependencies.get_current_admin_user), limit: int = Query(5, ge=1, le=100), offset: int = Query(0, ge=0)):
    """
        Get all notifications for a specific user.
    """
    (db.query(Notification)
     .filter(Notification.target_id == current_user.id, Notification.status == 'sent')
     .update({"status": "seen"}))  # Bulk update

    db.commit()
    user_tz = ZoneInfo("UTC")
    notifications = (db.query(Notification).filter(Notification.target_id == current_user.id).order_by(Notification.created_at.desc())
                     .offset(offset).limit(limit).all())

    total_count = db.query(Notification).filter().count()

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

        notification_timezone = notification.created_at.astimezone(user_tz)
        notification_schema = NotificationSchema(
            id=notification.id,
            from_user_id=notification.from_user_id,
            target_id=notification.target_id,
            target_type=notification.target_type,
            title=notification.title,
            message=notification.message,
            status=notification.status,
            created_at=notification_timezone,
            appointment_details=appointment_details
        )

        notification_schemas.append(notification_schema)

    return {
                "results": notification_schemas,
                "total": total_count,
                "limit": limit,
                "offset": offset,
            }
