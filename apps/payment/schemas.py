from pydantic import BaseModel, Field, ConfigDict, field_serializer
from typing import List, Optional
from datetime import date, time, datetime
import uuid
from decimal import Decimal

class BookingSlot(BaseModel):
    from_time: float = Field(
        ...,
        description="Unix timestamp representing the slot time. Only the time portion (HH:MM) is used."
    )

class BookingRequest(BaseModel):
    doctor_profile_id: uuid.UUID = Field(..., description="UUID of the doctor's profile.")
    booking_date: float = Field(..., description="Unix timestamp for the booking date. Only the date portion is used.")
    booking_slots: List[BookingSlot] = Field(
        ...,
        description="List of booking slots. Each slot's from_time is a Unix timestamp (only the time part is used)."
    )
    total_amount: int = Field(..., description="Total amount to be charged in rupees.")
    actual_charges: int = Field(..., description="The actual amount before deduction from patient's wallet")
    duration_per_slot: int = Field(..., description="Duration of each slot in minutes.")
    patient_tz: Optional[str]



    class Config:
        json_schema_extra = {
            "example": {
                "doctor_profile_id": "123e4567-e89b-12d3-a456-426614174000",
                "booking_date": 1672531200.0,  # Represents 2023-01-01 (only date is used)
                "booking_slots": [
                    {"from_time": 1672563600.0},  # Timestamp whose time portion (e.g., 09:00) is extracted
                    {"from_time": 1672565400.0},  # Timestamp for 09:30 (for example)
                    {"from_time": 1672567200.0}   # Timestamp for 10:00
                ],
                "total_amount": "1500.00",
                "duration_per_slot": 30
            }
        }

class CreateOrderResponse(BaseModel):
    razorpay_order_id: str
    amount: int
    currency: str
    key_id: str
    payment_id: uuid.UUID
    appointment_id: uuid.UUID

class PaymentVerificationRequest(BaseModel):
    payment_id: Optional[str] = None
    razorpay_payment_id: Optional[str] = None
    razorpay_order_id: Optional[str] = None
    razorpay_signature: Optional[str] = None
    status: Optional[str] = None
    appointment_id: uuid.UUID
    wallet_balance: Optional[int]
    wallet_amount: Optional[int]
    consultation_fee: Optional[int]
    use_wallet: bool = Field(..., description="Indicates whether the wallet is selected for payment.")
    payment_method: Optional[str] = None

class PaymentVerificationResponse(BaseModel):
    message: str
    success: bool

class ChargesBreakdown(BaseModel):
    consultation_fee: Decimal
    platform_fee: Decimal
    booking_fee: Decimal
    gst: Decimal
    total_charges: Decimal

class CalculateChargesResponse(BaseModel):
    charges: ChargesBreakdown

# ------------------------------------------------------------------------------
# Subscription Schemas
# ------------------------------------------------------------------------------

class SubscriptionPlanResponse(BaseModel):
    name: str
    description: Optional[str] = None
    price: float
    interval: str
    interval_count: int
    plan_id: str
    is_active: bool
    features: List[str]
    remaining_amount: Optional[int] = None
    can_update_subscription: bool = False
    is_downgrade_scheduled: Optional[str] = None
    downgrade_plan_id: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class SubscriptionRequest(BaseModel):
    plan_id: str
    amount: int
    currency: str
    is_upgrade: Optional[bool] = None
    subscription_id: Optional[str] = None

class SubscriptionCancelRequest(BaseModel):
    subscription_id: str


class SubscriptionResponse(BaseModel):
    id: uuid.UUID
    subscription_id: Optional[str] = None
    key : Optional[str] = None
    currency: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class SuccessSubscriptionBody(BaseModel):
    subscription_id: str
    status: str


class PaymentSchema(BaseModel):
    id: uuid.UUID
    amount: int
    payment_date: float
    payment_method: str
    payment_status: str
    appointment_date: Optional[float] = None
    patient_name: Optional[str] = None
    doctor_name: Optional[str] = None
    subscription_plan: Optional[dict] = None
    is_credit: Optional[bool] = None
    wallet: Optional[dict] = None

    class Config:
        from_attributes = True

class PaymentHistoryResponse(BaseModel):
    payments: List[PaymentSchema]
    page: int
    per_page: int
    total: int
    total_pages: int