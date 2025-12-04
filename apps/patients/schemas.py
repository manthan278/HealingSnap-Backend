from pydantic import BaseModel, EmailStr, constr, Field, field_validator, ConfigDict, conlist, root_validator
from typing import Optional, List, Dict
from uuid import UUID
from datetime import datetime, date

from apps.doctors.schemas import DoctorProfileResponse


class PatientProfileResponse(BaseModel):
    id: UUID
    address: Optional[str]
    profile_picture_url: Optional[str]
    age: Optional[float]
    gender: Optional[str]
    blood_group: Optional[str]
    diseases: Optional[Dict]
    allergies: Optional[Dict]

    model_config = ConfigDict(from_attributes=True)

class UserResponse(BaseModel):
    id: UUID
    email: Optional[EmailStr]
    country_code: str
    mobile_number: str
    full_name: Optional[str]
    is_active: bool
    profile_completed: bool
    availability_set: bool
    created_at: datetime
    updated_at: datetime
    wallet_balance: Optional[float]
    patient_profile: Optional[PatientProfileResponse] = None
    subscription: dict

    model_config = ConfigDict(from_attributes=True)

class PatientDetailsResponse(BaseModel):
    user: UserResponse

    model_config = ConfigDict(from_attributes=True)


class PatientAppointmentDetail(BaseModel):
    id: UUID
    address: Optional[str]
    profile_picture_url: Optional[str]
    age: Optional[float]
    gender: Optional[str]


class AppointmentListResponseSchema(BaseModel):
    id: UUID
    patient_id: UUID
    doctor_id: UUID
    appointment_date: datetime
    status: str
    payment_status: str

    model_config = ConfigDict(from_attributes=True)

class AppointmentDetailsResponse(BaseModel):
    appointments: Optional[List[AppointmentListResponseSchema]]

    model_config = ConfigDict(from_attributes=True)
