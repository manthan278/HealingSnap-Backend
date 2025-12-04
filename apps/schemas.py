from enum import Enum
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional, List
from uuid import UUID
from datetime import time, datetime

from apps.core.utils.base_utils import handle_invalid_format

VALID_ROLES = {"doctor", "patient"}

class RequestLoginOTPSchema(BaseModel):
    country_code: str = Field(..., description="Country code of the user, example: +1")
    mobile: str = Field(..., description="Mobile number of the user")
    role: str = Field(..., description="User role, e.g., doctor or patient")
    timezone: str = Field(..., description="The user's timezone (e.g., 'Asia/Kolkata')")

    @field_validator("role")
    def validate_role(cls, value):
        if value not in VALID_ROLES:
            raise ValueError(f"Invalid role: {value}. Must be one of {VALID_ROLES}.")
        return value

class VerifyOTPSchema(BaseModel):
    country_code: str = Field(..., description="Country code of the user, example: +1")
    mobile: str = Field(..., description="Mobile number of the user")
    otp: str = Field(..., description="One-time password sent to the user")
    role: str
    logout_all: Optional[bool] = Field()


    @field_validator("role")
    def validate_role(cls, value):
        if value not in VALID_ROLES:
            raise ValueError(f"Invalid role: {value}. Must be one of {VALID_ROLES}.")
        return value

# Token Response Schema
class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    profile_completed: bool
    is_availability_set: bool
    is_verified: Optional[bool]
    has_bank_account: Optional[bool] = None

    class Config:
        from_attributes = True

class UserDetailsResponse(BaseModel):
    id: UUID
    role: str

    class Config:
        from_attributes = True

class ResendOTPSchema(BaseModel):
    country_code: str = Field(..., description="Country code of the user, example: +1")
    mobile: str = Field(..., description="Email or mobile number of the user")
    role: str

class GenderEnum(str, Enum):
    male = "male"
    female = "female"
    other = "other"

class BloodGroupEnum(str, Enum):
    A_positive = "A+"
    A_negative = "A-"
    B_positive = "B+"
    B_negative = "B-"
    AB_positive = "AB+"
    AB_negative = "AB-"
    O_positive = "O+"
    O_negative = "O-"

class PatientOnboardingSchema(BaseModel):
    full_name: str = Field(..., description="Full name of the patient")
    email: EmailStr = Field(..., description="Email of the patient")
    address: Optional[str] = Field(None, description="Address of the patient")
    age: Optional[int] = Field(None, description="Age of the patient")
    gender: Optional[GenderEnum] = Field(None, description="Gender of the patient (male, female, other)")
    blood_group: Optional[BloodGroupEnum] = Field(None, description="Blood group of the patient")
    disease: Optional[str] = Field(None, description="Diseases the patient has (multi-select)")
    allergic: Optional[str] = Field(None, description="Allergies of the patient (multi-select)")
    profile_picture: Optional[str] = Field(None, description="URL or path to the profile picture")

    @field_validator('gender', 'blood_group')
    def check_enum_values(cls, v, info):
        """Custom validation for Enum fields to provide more descriptive error messages."""
        if not v:
            return v

        field = info.field
        # Check if the value is valid according to the Enum
        if field.type_ == GenderEnum and v not in GenderEnum.__members__.values():
            raise ValueError(f"Invalid value for {field.name}. "
                             f"Must be one of {', '.join([e for e in GenderEnum.__members__.values()])}.")
        if field.type_ == BloodGroupEnum and v not in BloodGroupEnum.__members__.values():
            raise ValueError(f"Invalid value for {field.name}. "
                             f"Must be one of {', '.join([e for e in BloodGroupEnum.__members__.values()])}.")
        return v

    class Config:
        from_attributes = True

class DoctorOnboardingSchema(BaseModel):
    full_name: str = Field(..., description="Full name of the doctor")
    email: EmailStr = Field(..., description="Email of the doctor")
    specialization: List[str] = Field(..., description="Doctor's specializations (multi-select)")
#   qualifications: Optional[list[str]] = Field(None, description="Doctor's qualifications (file uploads)")
    consultation_fee: float = Field(..., description="Consultation fee of the doctor")
    experience: Optional[str] = Field(None, description="Experience of the doctor in years")
    languages_spoken: Optional[List[str]] = Field(None, description="Languages spoken by the doctor")

    @field_validator('specialization')
    def validate_specialization(cls, v):
        """Validate that specialization is a list of non-empty strings."""
        if not all(isinstance(s, str) and s.strip() != '' for s in v):
            raise ValueError('Specializations must be a list of non-empty strings.')
        return v

    class Config:
        from_attributes = True

class SlotDeletionRequest(BaseModel):
    slot_ids: List[str]

class DoctorReviewCreateSchema(BaseModel):
    doctor_id: str
    appointment_id: str
    rating: float = Field(..., ge=0, le=5, description="Rating between 0 and 5")
    feedback: Optional[str] = Field(None, description="Optional feedback for the doctor")

class DoctorReviewResponseSchema(BaseModel):
    patient_name: Optional[str] = Field(None, description="Full name of the patient")
    rating: Optional[int] = Field(None, description="Rating given by the patient")
    feedback: Optional[str] = Field(None, description="Feedback provided by the patient")
    created_at: datetime = Field(..., description="Date and time when the review was created")

    class Config:
        from_attributes = True

class DoctorAvailabilitySchema(BaseModel):
    id: str = Field(..., description="UUID of the availability slot")
    day_of_week: str = Field(..., description="Day of the week (e.g., Monday)")
    from_time: time = Field(..., description="Start time of availability")
    to_time: time = Field(..., description="End time of availability")
    date: Optional[datetime] = Field(None, description="Specific date of availability")
    is_active: bool = Field(..., description="Availability status")

    class Config:
        from_attributes = True

class AppointmentBookingSchema(BaseModel):
    doctor_id: str = Field(..., description="UUID of the doctor")
    availability_id: str = Field(..., description="UUID of the selected availability slot")
    appointment_date: datetime = Field(..., description="Date and time of the appointment")

    @field_validator('appointment_date')
    def appointment_date_must_be_future(cls, v):
        if v < datetime.utcnow():
            raise ValueError('Appointment date must be in the future.')
        return v

    @field_validator('doctor_id', 'availability_id')
    def validate_uuid_format(cls, value, info):
        """Use handle_invalid_format to handle invalid UUID format."""
        return handle_invalid_format(value, "uuid")

    @field_validator('appointment_date')
    def validate_appointment_date(cls, value):
        """Validate datetime format."""
        return handle_invalid_format(value, "datetime")

