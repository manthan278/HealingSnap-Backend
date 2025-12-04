from pydantic import BaseModel, UUID4
from typing import Optional

class LanguageBase(BaseModel):
    code: str
    name: str

class LanguageCreate(LanguageBase):
    pass

class LanguageRead(LanguageBase):
    id: UUID4

    class Config:
        from_attributes = True

class QualificationBase(BaseModel):
    category: str
    degree: str

class QualificationRead(QualificationBase):
    id: UUID4

    class Config:
        from_attributes = True

class SpecialtyBase(BaseModel):
    name: str

class SpecialtyCreate(SpecialtyBase):
    pass

class SpecialtyRead(SpecialtyBase):
    id: int

    class Config:
        from_attributes = True
