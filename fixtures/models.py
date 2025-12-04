from sqlalchemy import Column, String, UUID, UniqueConstraint, Integer
from sqlalchemy.orm import relationship
import uuid
from apps.base import Base


class Language(Base):
    __tablename__ = "languages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, unique=True, index=True)
    code = Column(String(10), unique=True, nullable=False)
    name = Column(String(100), nullable=False)

    __table_args__ = (
        UniqueConstraint('code', name='_code_uc'),
    )


class Qualification(Base):
    __tablename__ = "qualifications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, unique=True, index=True)
    category = Column(String(255), nullable=False, index=True)
    degree = Column(String(500), nullable=False)

    __table_args__ = (
        UniqueConstraint('category', 'degree', name='_category_degree_uc'),
    )


class Specialty(Base):
    __tablename__ = "specialties"

    id = Column(Integer, primary_key=True, index=True)  # Using integer IDs as per JSON
    name = Column(String(255), nullable=False, unique=True, index=True)

    __table_args__ = (
        UniqueConstraint('name', name='_name_uc'),
    )

