from inspect import classify_class_attrs
from pydantic import BaseModel
from pydantic import BaseModel, ConfigDict
from typing import List, Optional, Union, Dict
from datetime import datetime, time
from enum import Enum
from decimal import Decimal

class AppointmentStatus(str, Enum):
    draft = "draft"
    pending = "pending"
    completed = "completed"
    confirmed = "confirmed"
    refunded = "refunded"
    refund_initiated = "refund_initiated"
    ongoing = "ongoing"
    in_dispute = "in_dispute"

class PaymentStatus(str, Enum):
    completed = "completed"
    pending = "pending"
    cancelled = "cancelled"
    failed = "failed"
    expired = "expired"
    refunded = "refunded"

class AppointmentAction(str, Enum):
    accept = "accept"
    reject = "reject"

class AppointmentStatusUpdateRequest(BaseModel):
    action: AppointmentAction
    cancel_reason: str

class DoctorDetails(BaseModel):
    id: str
    full_name: Optional[str]
    specialization: List[str]
    qualifications: List[str]
    average_rating: float
    experience: Optional[str]
    languages_spoken: List[str]
    consultation_fee: float
    profile_picture_url: Optional[str]
    about: Optional[str]

class PatientDetails(BaseModel):
    id: str
    full_name: Optional[str]
    age: Optional[float]
    gender: Optional[str]
    blood_group: Optional[str]
    disease: Optional[Dict]
    allergic: Optional[Dict]
    profile_picture_url: Optional[str]

class AppointmentCancel(BaseModel):
    cancelled_by: Optional[str] = None
    cancel_reason: Optional[str] = None

class AppointmentItem(BaseModel):
    id: str
    appointment_date: float
    from_time: float
    to_time: float
    duration: int
    status: AppointmentStatus
    payment_status: PaymentStatus
    doctor: Optional[DoctorDetails] = None  # Default to None
    patient: Optional[PatientDetails] = None  # Default to None
    created_at: Optional[float]
    appointment_amount: Optional[float]
    consultation_fee: Optional[int]
    appointment_cancel: Optional[AppointmentCancel] = None
    admin_note: Union[str, None] = None

    model_config = ConfigDict(from_attributes=True)

class AppointmentListResponse(BaseModel):
    appointments: List[AppointmentItem]
    total: int
    page: int
    per_page: int

class CreateOrderResponse(BaseModel):
    razorpay_order_id: str
    amount: Decimal
    currency: str
    key_id: str
    payment_id: str
    appointment_id: str

class PaymentVerificationResponse(BaseModel):
    message: str
    success: bool


class CancelAppointmentRequest(BaseModel):
    appointment_id: str
    refund_method: str
    cancel_reason: Optional[str]
    patient_tz: str


class DisputeAppointmentRequest(BaseModel):
    appointment_id: str
    reason: str