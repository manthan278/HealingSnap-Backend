from sqlalchemy import (Column, String, Integer, Boolean, Enum, DateTime, ForeignKey, Time, Text, UniqueConstraint,
                        Date, Numeric)
from sqlalchemy.dialects.postgresql import UUID
import uuid
from sqlalchemy.orm import relationship
from datetime import datetime
from apps.base import Base


class Banner(Base):
    __tablename__ = "banners"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, unique=True, index=True)
    file = Column(String, nullable=False)
    order = Column(Integer, nullable=False)
    location = Column(Enum("header", "footer", name="banner_location"), nullable=False)
    banner_tab = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    external_link = Column(String, nullable=True)
    internal_link = Column(UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), nullable=True)  # Corrected ForeignKey
    # relationship
    doctor_profile = relationship("DoctorProfile", back_populates="banners")

    
