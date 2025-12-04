import logging
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional

from fixtures.schemas import LanguageRead, QualificationRead, SpecialtyRead
from fixtures.models import Language, Qualification, Specialty
from apps.database import get_db

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

router = APIRouter()

@router.get("/languages", response_model=List[LanguageRead])
def get_all_languages(db: Session = Depends(get_db)):
    """
    Retrieve all languages from the database.
    """
    languages = db.query(Language).all()
    return languages

@router.get("/qualifications", response_model=List[QualificationRead])
def get_all_qualifications(
    db: Session = Depends(get_db)
):
    """
    Retrieve all qualifications from the database.
    """
    qualifications = db.query(Qualification).all()
    return qualifications

@router.get("/specialties", response_model=List[SpecialtyRead])
def get_all_specialties(
    db: Session = Depends(get_db)
):
    """
    Retrieve all specialties from the database.
    """
    try:
        specialties = db.query(Specialty).all()
        return specialties
    except Exception as e:
        logger = logging.getLogger("routes.specialty")
        logger.error(f"Error fetching specialties: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")

# @router.post("/create-specialties", response_model=SpecialtyRead, status_code=status.HTTP_201_CREATED)
# def create_specialty(
#     specialty: SpecialtyCreate,
#     db: Session = Depends(get_db)
# ):
#     """
#     Create a new specialty.
#     """
#     try:
#         existing_specialty = db.query(Specialty).filter(Specialty.name == specialty.name).first()
#
#         if existing_specialty:
#             raise HTTPException(status_code=400, detail="Specialty already exists.")
#
#         new_specialty = Specialty(
#             name=specialty.name
#         )
#         db.add(new_specialty)
#         db.commit()
#         db.refresh(new_specialty)
#         return new_specialty
#     except Exception as e:
#         logger = logging.getLogger("routes.specialty")
#         logger.error(f"Error creating specialty: {e}")
#         raise HTTPException(status_code=500, detail="Internal Server Error")
