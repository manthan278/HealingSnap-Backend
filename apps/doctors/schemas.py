from fastapi import UploadFile, File
from pydantic import BaseModel, EmailStr, Field, field_validator, ConfigDict, conlist, root_validator
from typing import Optional, List, Union, Dict, ClassVar
from datetime import date, datetime, timezone
from decimal import Decimal
import uuid

from apps.core.utils.base_utils import get_doctor_full_name


class SessionBase(BaseModel):
    DEFAULT_DATE: ClassVar[date] = date(1900, 1, 1)
    local_timezone: str = Field(..., description="Local timezone as an IANA zone name (e.g., 'Asia/Kolkata')")
    from_time: str = Field(..., description="Start datetime in UTC")
    to_time: str = Field(..., description="End datetime in UTC")

    @root_validator(pre=True)
    def check_to_time(cls, values):
        to_time = values.get('to_time')

        # If to_time is 00:00, set it to 23:59
        if to_time == "00:00":
            values['to_time'] = "23:59"

        return values

class AvailabilityBase(BaseModel):
    day_of_week: str = Field(..., description="Day of the week (e.g., 'Monday')")
    sessions: List[SessionBase]

    @field_validator('day_of_week')
    def validate_day(cls, v, info):
        valid_days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        if v not in valid_days:
            raise ValueError("Invalid day of week")
        return v

class WeeklyAvailability(BaseModel):
    duration: int = Field(..., description="Duration of each consultation slot in minutes, for example: 30")
    availabilities: List[AvailabilityBase] = Field(..., description="List of daily availabilities.")
    holiday_dates: Optional[List[Union[date, float, int, str]]] = Field(
        None,
        description="List of holiday dates. Can be provided as a Unix timestamp or in YYYY-MM-DD format."
    )
    consultation_fee: Decimal = Field(..., description="Consultation fee in currency")
    # Move the local_timezone field here so the frontend sends it only once.
    local_timezone: str = Field(..., description="Local timezone as an IANA zone name (e.g., 'Asia/Kolkata')")
    cancel_appointments: bool = Field(False)

    @root_validator(pre=True)
    def inject_timezone_into_sessions(cls, values):
        tz = values.get("local_timezone")
        if not tz:
            raise ValueError("local_timezone is required")
        availabilities = values.get("availabilities", [])
        for avail in availabilities:
            sessions = avail.get("sessions", [])
            for session in sessions:
                # Inject local_timezone into each session if not provided
                if "local_timezone" not in session:
                    session["local_timezone"] = tz
        return values

    @field_validator("holiday_dates", mode="before")
    def convert_holiday_dates(cls, v):
        if v is None:
            return v
        converted = []
        for item in v:
            if isinstance(item, (int, float)):
                converted.append(datetime.fromtimestamp(item, tz=timezone.utc).date())
            elif isinstance(item, str):
                try:
                    converted.append(datetime.strptime(item, "%Y-%m-%d").date())
                except ValueError:
                    raise ValueError(f"Invalid date format: {item}. Use YYYY-MM-DD.")
            elif isinstance(item, date):
                converted.append(item)
            else:
                raise ValueError("Holiday dates must be a Unix timestamp, a date string in YYYY-MM-DD format, or a date object.")
        return converted

    @field_validator('consultation_fee')
    def validate_fee(cls, v, info):
        if v < 0:
            raise ValueError("Consultation fee must be non-negative")
        return v

    class Config:
        from_attributes = True

class WeeklyAvailabilityResponse(BaseModel):
    message: str

    class Config:
        from_attributes = True

class DoctorAvailabilityResponse(BaseModel):
    id: uuid.UUID
    is_active: bool
    from_time: str
    to_time: str
    session_order: int

    model_config = ConfigDict(from_attributes=True)

class DoctorHolidayResponse(BaseModel):
    id: uuid.UUID
    holiday_date: date

    model_config = ConfigDict(from_attributes=True)

class GetDoctorAvailabilityResponse(BaseModel):
    availabilities: Dict[str, List[DoctorAvailabilityResponse]]
    holidays: List[DoctorHolidayResponse]
    duration: int
    consultation_fee: Decimal

    model_config = ConfigDict(from_attributes=True)

class DoctorResponse(BaseModel):
    id: str
    full_name: str
    specialization: Optional[List[str]]
    qualifications: Optional[List[str]]
    average_rating: float
    experience: Optional[str]
    languages_spoken: Optional[List[str]]
    consultation_fee: Optional[float]
    profile_picture_url: Optional[str]
    about: Optional[str]

    model_config = ConfigDict(from_attributes=True)

class DoctorListResponse(BaseModel):
    doctors: List[DoctorResponse]
    total: int
    page: int
    per_page: int

    model_config = ConfigDict(from_attributes=True)

class DoctorReviewResponse(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    doctor_id:uuid.UUID
    patient_name: str
    doctor_name: str
    profile_picture_url: Optional[str]
    rating: Optional[float]
    feedback: Optional[str]
    created_at: datetime
    appointment: dict

    model_config = ConfigDict(from_attributes=True)

class UserResponse(BaseModel):
    id: uuid.UUID
    email: Optional[str]
    country_code: str
    mobile_number: str
    full_name: Optional[str]
    is_active: bool
    role: str
    profile_completed: bool
    availability_set: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @root_validator(pre=True)
    def set_full_name_for_doctor(cls, values):
        role = values.role

        # Modify full_name if the role is doctor
        if role == "doctor":
            values.full_name = get_doctor_full_name(values)

        return values


class DoctorProfileResponse(BaseModel):
    id: uuid.UUID
    user: UserResponse
    specialization: Optional[List[str]]
    qualifications: List[str]
    consultation_fee: Optional[float]
    experience: Optional[str]
    languages_spoken: Optional[List[str]]
    average_rating: float
    about: Optional[str]
    reviews: List[DoctorReviewResponse] = []

    # URL Fields
    profile_picture_url: Optional[str] = None
    video_url: Optional[str] = None
    certifications_urls: Optional[List[str]] = []
    proof_of_qualifications_urls: Optional[List[str]] = []
    next_available_date: Optional[float]
    first_slot_time: Optional[str]
    day_of_week: Optional[str]
    model_config = ConfigDict(from_attributes=True)

class AvailableSlotsResponse(BaseModel):
    requested_date: float = Field(..., description="The requested date as a Unix timestamp at midnight")
    duration: int = Field(..., description="Duration of each available slot in minutes")
    slots: List[float] = Field(..., description="List of available time slots as Unix timestamps")

    class Config:
        json_schema_extra = {
            "example": {
                "requested_date": 1735689600.0,
                "duration": 50,
                "slots": [1735693200.0, 1735696800.0, 1735700400.0]  # Example slot timestamps
            }
        }

class CalculateChargesRequest(BaseModel):
    doctor_profile_id: uuid.UUID = Field(..., description="UUID of the doctor's profile.")
    booking_date: float = Field(
        ...,
        description=(
            "Unix timestamp representing the booking date. Only the date portion will be used (the time part is ignored). "
            "For example, 1672531200.0 represents 2023-01-01."
        )
    )
    slot_timings: conlist(float) = Field(
        ...,
        description=(
            "List of Unix timestamps representing the slot timings. Only the time portion (HH:MM) will be extracted "
            "from each timestamp. For example, a timestamp corresponding to 09:00 AM on any date."
        )
    )
    duration_per_slot: int = Field(..., description="Duration of each slot in minutes.")
    patient_tz: Optional[str]

    class Config:
        json_schema_extra = {
            "example": {
                "doctor_profile_id": "123e4567-e89b-12d3-a456-426614174000",
                "booking_date": 1672531200.0,  # Represents 2023-01-01
                "slot_timings": [
                    1672563600.0,  # Corresponds to a time like 09:00 (time portion only)
                    1672565400.0,  # Corresponds to a time like 09:30 (time portion only)
                    1672567200.0   # Corresponds to a time like 10:00 (time portion only)
                ]
            }
        }


class ChargesBreakdown(BaseModel):
    consultation_fee: int = Field(..., description="Total consultation fee based on number of slots")
    consultation_fee_with_wallet: int
    platform_fee: int = Field(..., description="Platform fee based on consultation fee")
    booking_fee: int = Field(..., description="Fixed booking fee")
    gst: int = Field(..., description="GST applied on subtotal")
    total_charges: int = Field(..., description="Total amount payable")
    wallet_balance: Optional[int] = None
    wallet_amount: Optional[int] = None
    actual_charges: Optional[int] = None


class CalculateChargesResponse(BaseModel):
    charges_with_wallet: Optional[ChargesBreakdown]
    charges_without_wallet: ChargesBreakdown
    payment_id: uuid.UUID
    appointment_id: uuid.UUID
    gst_percent: float


class RazorpayOrderRequest(BaseModel):
    appointment_id: str
    payment_id: str
    amount: int

class RazorpayOrderResponse(BaseModel):
    razorpay_order_id: str
    currency: str
    key_id: str


class DoctorVerificationStatus(BaseModel):
    is_verified: Optional[bool]

    model_config = ConfigDict(from_attributes=True)

class BankAccountBase(BaseModel):
    customer_name: str = Field(..., description="Customer name")
    account_number: str = Field(..., description="Bank account number")
    bank_name: str = Field(..., description="Bank name")
    branch_name: str = Field(..., description="Branch name")
    ifsc_code: str = Field(..., description="IFSC code")
    cancel_cheque: UploadFile = File()

class BankAccountCreate(BankAccountBase):
    pass

class BankAccountResponse(BaseModel):
    id: uuid.UUID
    customer_name: str = Field(..., description="Customer name")
    account_number: str = Field(..., description="Bank account number")
    bank_name: str = Field(..., description="Bank name")
    branch_name: str = Field(..., description="Branch name")
    ifsc_code: str = Field(..., description="IFSC code")
    cancel_cheque: Optional[str] = Field(None)
    created_at: float
    updated_at: float

    model_config = ConfigDict(from_attributes=True)

class DoctorProfileDetailsResponse(BaseModel):
    id: uuid.UUID = None
    specialization: Optional[List[str]] = []
    qualifications: Optional[List[str]] = []
    proof_of_qualifications_urls: Optional[List[str]] = []
    certifications_urls: Optional[List[str]] = []
    consultation_fee: Optional[Decimal] = None
    profile_picture_url: Optional[str] = None
    experience: Optional[str] = None
    languages_spoken: Optional[List[str]] = []
    is_verified: Optional[bool] = None
    video_url: Optional[str] = None
    about: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class DoctorUserDetailsResponse(BaseModel):
    id: uuid.UUID
    email: Optional[EmailStr] = None
    country_code: str
    mobile_number: str
    doctor_title: Optional[str] = None
    full_name: Optional[str] = None
    is_active: bool
    profile_completed: bool
    availability_set: bool
    created_at: float
    updated_at: float
    wallet_balance: Optional[float]
    doctor_profile: Optional[DoctorProfileDetailsResponse] = None

    model_config = ConfigDict(from_attributes=True)

class DoctorDetailsResponse(BaseModel):
    user: DoctorUserDetailsResponse

    model_config = ConfigDict(from_attributes=True)


class WalletTransactionSchema(BaseModel):
    id: uuid.UUID
    wallet_id: uuid.UUID
    amount: float
    transaction_type: str
    transaction_timestamp: float
    appointment_date: Optional[float] = None
    appointment_end_date: Optional[float] = None
    patient_name: Optional[str] = None
    doctor_name: Optional[str] = None
    profile_picture_url: Optional[str]


    class Config:
        from_attributes = True

class WalletHistoryResponse(BaseModel):
    unpaid_earnings: Optional[float] = None
    total_balance: float
    transactions: List[WalletTransactionSchema]
    page: int
    per_page: int
    total: int
    total_pages: int