import uuid

import pyotp


from datetime import datetime, time
from sqlalchemy import (Boolean, Column, Date, DateTime, Enum, Float,
                        ForeignKey, Integer, Numeric, String, Text,
                        UniqueConstraint, JSON)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from apps.core.wallet_models import Wallet, WalletTransaction
from apps.super_admin.models import Banner

from .base import Base

# Roles
APPOINTMENT_STATUS = ("draft", "pending", "confirmed", "refunded", "completed", "ongoing", "in_dispute")
PAYMENT_STATUS = ("pending", "completed", "failed", "cancelled", "expired", "refunded")
USER_ROLES = ("patient", "doctor", "super_admin", "support_admin", "emp_admin")
DAY_OF_WEEK = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
SUBSCRIPTION_STATUS = ("pending", "active", "cancelled", "expired")

class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, unique=True, index=True)
    email = Column(String, nullable=True)
    country_code = Column(String(10), nullable=False)
    mobile_number = Column(String, nullable=False, index=True)
    full_name = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    role = Column(Enum(*USER_ROLES, name="user_roles"), nullable=False)
    otp_secret = Column(String, nullable=False, default=lambda: pyotp.random_base32())
    profile_completed = Column(Boolean, default=False)  # Track profile completion
    availability_set = Column(Boolean, default=False)

    # Store the user's timezone (e.g., "Asia/Kolkata")
    timezone = Column(String, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    password = Column(String, default="password", nullable=False)
    active_token = Column(String, nullable=True)

    # One-to-one relationships
    doctor_profile = relationship("DoctorProfile", back_populates="user", uselist=False)
    patient_profile = relationship("PatientProfile", back_populates="user", uselist=False)
    wallet = relationship("Wallet", back_populates="user", uselist=False)

    # One-to-many relationships
    login_sessions = relationship("LoginSession", back_populates="user", cascade="all, delete-orphan")
    availabilities = relationship("DoctorAvailability", back_populates="doctor", cascade="all, delete-orphan")


    # A user can have multiple subscriptions
    subscriptions = relationship("Subscription", back_populates="user", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint('country_code', 'mobile_number', 'role', name='_country_mobile_role_uc'),)


class LoginSession(Base):
    __tablename__ = "login_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)  # Corrected ForeignKey
    role = Column(Enum(*USER_ROLES, name="user_roles"), nullable=False)
    mobile_number = Column(String, nullable=True)
    ip_address = Column(String, nullable=False)
    device_id = Column(String, nullable=False)
    device_info = Column(String, nullable=False)
    device_token = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)  # Session status
    deactivated_at = Column(DateTime, nullable=True)  # Track deactivation time

    # Relationship with User
    user = relationship("User", back_populates="login_sessions")


class PatientProfile(Base):
    __tablename__ = "patient_profiles"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)  # Corrected ForeignKey
    address = Column(String, nullable=True)
    profile_picture = Column(String, nullable=True)

    age = Column(Float, nullable=True)
    gender = Column(Enum("male", "female", "other", name="gender_enum"), nullable=True)
    blood_group = Column(String, nullable=True)
    disease = Column(JSON, nullable=True)
    allergic = Column(JSON, nullable=True)

    # One-to-one relationship
    user = relationship("User", back_populates="patient_profile")

    # Relationship to appointments (many-to-one with User as patient)
    appointments = relationship("Appointment", back_populates="patient")
    reviews = relationship("DoctorReview", back_populates="patient", cascade="all, delete-orphan")


class DoctorProfile(Base):
    __tablename__ = "doctor_profiles"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)  # Corrected ForeignKey

    doctor_title = Column(String, nullable=True)
    specialization = Column(String, nullable=False)
    qualifications = Column(String, nullable=False)
    proof_of_qualifications = Column(String, nullable=False)
    certification = Column(String, nullable=True)  # Comma-separated file paths
    consultation_fee = Column(Numeric(12, 2), nullable=True)
    profile_picture = Column(String, nullable=True)
    experience = Column(String, nullable=True)
    languages_spoken = Column(String, nullable=True)
    is_verified = Column(Boolean, nullable=True)
    has_bank_account = Column(Boolean, nullable=True)
    # New field for single video upload
    video_path = Column(String, nullable=True)
    about = Column(Text, nullable=True)

    # One-to-one relationship to User
    user = relationship("User", back_populates="doctor_profile")

    # Other relationship
    appointments = relationship("Appointment", back_populates="doctor")
    reviews = relationship("DoctorReview", back_populates="doctor", cascade="all, delete-orphan")
    holidays = relationship("DoctorHoliday", back_populates="doctor", cascade="all, delete-orphan")
    banners = relationship("Banner", back_populates="doctor_profile")
    payouts = relationship("DoctorPayout", back_populates="doctor", cascade="all, delete-orphan")

    # one-to-one relationship for bank account details
    bank_account = relationship("DoctorBankAccount", back_populates="doctor_profile", uselist=False)


class DoctorBankAccount(Base):
    __tablename__ = "doctor_bank_accounts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    doctor_id = Column(UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), nullable=False, unique=True)
    customer_name = Column(String, nullable=True)
    account_number = Column(String, nullable=True)
    bank_name = Column(String, nullable=True)
    branch_name = Column(String, nullable=True)
    ifsc_code = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    cancelled_cheque = Column(String, nullable=True)


    # Relationship to DoctorProfile (assuming one-to-one)
    doctor_profile = relationship("DoctorProfile", back_populates="bank_account")

    __table_args__ = (
        UniqueConstraint('doctor_id', name='_doctor_bank_account_uc'),
    )


class DoctorReview(Base):
    __tablename__ = "doctor_reviews"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    doctor_id = Column(UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), nullable=False)  # Corrected ForeignKey
    patient_id = Column(UUID(as_uuid=True), ForeignKey("patient_profiles.id"), nullable=False)
    appointment_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id"), nullable=False)
    rating = Column(Float, nullable=True)
    feedback = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    doctor = relationship("DoctorProfile", back_populates="reviews")
    patient = relationship("PatientProfile", back_populates="reviews")
    appointment = relationship("Appointment", back_populates="reviews")


class DoctorHoliday(Base):
    __tablename__ = "doctor_holidays"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    doctor_id = Column(UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), nullable=False)
    holiday_date = Column(Date, nullable=True)

    # Ensure a doctor cannot have duplicate holiday dates
    __table_args__ = (
        UniqueConstraint('doctor_id', 'holiday_date', name='_doctor_holiday_uc'),
    )

    # Relationship with DoctorProfile
    doctor = relationship("DoctorProfile", back_populates="holidays")


class DoctorAvailability(Base):
    __tablename__ = "doctor_availabilities"  # Corrected table name for consistency

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    doctor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)  # Corrected ForeignKey
    day_of_week = Column(Enum(*DAY_OF_WEEK, name="day_of_week_enum"), nullable=False)
    from_time = Column(Integer, nullable=False)
    to_time = Column(Integer, nullable=False)
    duration = Column(Integer, nullable=False, default=15)
    is_active = Column(Boolean, default=True)
    session_order = Column(Integer, default=1)

    doctor = relationship("User", back_populates="availabilities")

    @property
    def from_time_display(self):
        return time(hour=self.from_time // 60, minute=self.from_time % 60)

    @property
    def to_time_display(self):
        return time(hour=self.to_time // 60, minute=self.to_time % 60)

    @from_time_display.setter
    def from_time_display(self, value):
        self.from_time = value.hour * 60 + value.minute

    @to_time_display.setter
    def to_time_display(self, value):
        self.to_time = value.hour * 60 + value.minute

class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id = Column(UUID(as_uuid=True), ForeignKey("patient_profiles.id"), nullable=False)
    doctor_id = Column(UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), nullable=False)
    appointment_date = Column(DateTime, nullable=False)
    appointment_end_date = Column(DateTime, nullable=True)
    from_time = Column(Integer, nullable=False)
    to_time = Column(Integer, nullable=False)
    duration = Column(Integer, nullable=False, default=15)
    amount = Column(Integer, nullable=True)
    consultation_fee = Column(Integer, nullable=True)
    platform_fee = Column(Integer, nullable=True)
    booking_fee = Column(Integer, nullable=True)
    gst_amount = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    status = Column(Enum(*APPOINTMENT_STATUS, name="appointment_status"), nullable=False, default="pending")
    payment_status = Column(Enum(*PAYMENT_STATUS, name="appointment_payment_status"), nullable=False, default="pending")
    cancel_reason = Column(Text, nullable=True)
    dispute_reason = Column(Text, nullable=True)
    admin_note = Column(Text, nullable=True)
    cancelled_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    cancel_by_doctor = Column(Boolean, default=False)

    # this attribute is only to stop sending multiple notifications in case of refund
    refund_completed = Column(Boolean, nullable=True)
    # Relationships
    patient = relationship("PatientProfile", back_populates="appointments")
    doctor = relationship("DoctorProfile", back_populates="appointments")
    reviews = relationship("DoctorReview", back_populates="appointment", cascade="all, delete-orphan")
    wallet_transactions = relationship("WalletTransaction", back_populates="appointment")
    notifications = relationship("Notification", back_populates="appointment")

    # One-to-many relationship
    payments = relationship("Payment", back_populates="appointment", cascade="all, delete-orphan")

    @property
    def from_time_display(self):
        return time(hour=self.from_time // 60, minute=self.from_time % 60)

    @property
    def to_time_display(self):
        return time(hour=self.to_time // 60, minute=self.to_time % 60)

    @from_time_display.setter
    def from_time_display(self, value):
        self.from_time = value.hour * 60 + value.minute

    @to_time_display.setter
    def to_time_display(self, value):
        self.to_time = value.hour * 60 + value.minute

class Payment(Base):
    __tablename__ = "payments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    appointment_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id"), nullable=True)
    subscription_id = Column(UUID(as_uuid=True), ForeignKey("subscriptions.id"), nullable=True)
    amount = Column(Integer, nullable=False)
    payment_date = Column(DateTime, default=datetime.utcnow)
    payment_method = Column(String, nullable=False)
    payment_status = Column(Enum("pending", "completed", "failed", "cancelled", "expired", "refund_completed","refund_initiated",
                                 name="payment_status"), nullable=False, default="pending")

    razorpay_order_id = Column(String, nullable=True)
    razorpay_payment_id = Column(String, nullable=True)

    # Relationships
    appointment = relationship("Appointment", back_populates="payments")
    wallet_transaction = relationship("WalletTransaction", back_populates="payment", uselist=False)
    subscription = relationship("Subscription", back_populates="payment")


class Prescription(Base):
    __tablename__ = "prescriptions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    appointment_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id"), nullable=False)  # Correct ForeignKey
    doctor_notes = Column(String, nullable=True)
    medicines = Column(String, nullable=True)
    diagnostic_tests = Column(String, nullable=True)


class Thread(Base):
    __tablename__ = "threads"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    room_name = Column(String, nullable=True)
    support_chat = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    support_chat_completed = Column(Boolean, nullable=True)

    messages = relationship("ThreadMessages", back_populates="thread")


class ThreadMessages(Base):
    __tablename__ = "thread_messages"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    thread_id = Column(UUID(as_uuid=True), ForeignKey("threads.id"))
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    target_user_id = Column(UUID(as_uuid=True), nullable=True)
    message = Column(String, nullable=True)
    message_sent = Column(Boolean, nullable=True)
    call_logs = relationship("CallLogs", back_populates="chat", cascade="all, delete-orphan")
    thread = relationship("Thread", back_populates="messages")

    file     = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class CallLogs(Base):
    __tablename__ = "call_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id = Column(UUID(as_uuid=True), ForeignKey("thread_messages.id"))
    from_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    to_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    call_start_time = Column(DateTime, default=datetime.utcnow)
    call_end_time = Column(DateTime, default=datetime.utcnow)
    call_status = Column(String, nullable=False)
    call_duration = Column(Integer, nullable=True)
    chat = relationship("ThreadMessages", back_populates="call_logs")

class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    plan_id = Column(String, nullable=False)

    status = Column(String, nullable=False)
    start_date = Column(DateTime, nullable=True)
    next_billing_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    subscription_id = Column(String, nullable=True)
    amount = Column(Numeric(15, 2), nullable=True)
    currency = Column(String, nullable=True)
    is_downgrade_scheduled = Column(Boolean, default=False)
    downgrade_plan_id = Column(String, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Each subscription is linked to a single user.
    user = relationship("User", back_populates="subscriptions")
    payment = relationship("Payment", back_populates="subscription")


class Notification(Base):
    __tablename__ = 'notifications'

    id = Column(Integer, primary_key=True, index=True)
    appointment_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id"), nullable=True)
    from_user_id = Column(UUID(as_uuid=True), nullable=True)
    target_id = Column(UUID(as_uuid=True), nullable=True)
    target_type = Column(String, nullable=True)
    title = Column(String, nullable=False)
    message = Column(String, nullable=False)
    status = Column(String, nullable=True)
    sent_to_admin = Column(Boolean, nullable=True)
    admin_notification = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    appointment = relationship("Appointment", back_populates="notifications")

    def __repr__(self):
        return f"<Notification(id={self.id}, title={self.title}, status={self.status})>"


class SupportChatRequest(Base):
    __tablename__ = "support_chat_requests"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(UUID(as_uuid=True))
    support_id = Column(UUID(as_uuid=True), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    accepted = Column(Boolean, default=False)
    chat_completed = Column(Boolean, default=False)


class DoctorPayout(Base):
    __tablename__ = "doctor_payouts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    doctor_id = Column(UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    amount = Column(Integer, nullable=False)
    payout_date = Column(DateTime, default=datetime.utcnow)

    # Relationships
    doctor = relationship("DoctorProfile", back_populates="payouts")