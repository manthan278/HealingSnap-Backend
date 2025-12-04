import uuid

from sqlalchemy import Column, Float, String, ForeignKey, DateTime, Integer, Boolean
from sqlalchemy.dialects.postgresql import UUID

from sqlalchemy.orm import relationship
from datetime import datetime
from apps.base import Base

class Wallet(Base):
    __tablename__ = "wallets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, unique=True, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), unique=True, nullable=False)
    balance = Column(Float, default=0.0)

    user = relationship("User", back_populates="wallet")
    transactions = relationship("WalletTransaction", back_populates="wallet")

class WalletTransaction(Base):
    __tablename__ = "wallet_transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, unique=True, index=True)
    wallet_id = Column(UUID(as_uuid=True), ForeignKey("wallets.id"), nullable=False)
    payment_id = Column(UUID(as_uuid=True), ForeignKey("payments.id"), nullable=True)
    appointment_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id"), nullable=True)
    amount = Column(Integer, nullable=False)
    transaction_type = Column(String, nullable=True)
    transaction_timestamp = Column(DateTime, default=datetime.utcnow)
    is_paid = Column(Boolean, nullable=True)

    wallet = relationship("Wallet", back_populates="transactions")
    appointment = relationship("Appointment", back_populates="wallet_transactions")
    payment = relationship("Payment", back_populates="wallet_transaction")