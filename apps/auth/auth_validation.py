import re
from email_validator import validate_email as validate_email_lib, EmailNotValidError
from fastapi import HTTPException

def validate_email(email: str) -> bool:
    try:
        validate_email_lib(email)
        return True
    except EmailNotValidError:
        return False

def validate_phone_number(phone: str) -> bool:
    # A simple regex for international phone numbers
    # pattern = re.compile(r"^\+?[1-9]\d{1,14}$")

    # Indian Number
    # pattern = re.compile(r"^\+?[1-9]\d{9,14}$")

    # National number part
    pattern = re.compile(r"^[1-9]\d{5,14}$")
    return bool(pattern.match(phone))

def validate_mobile_number(mobile: str) -> str:
    mobile = mobile.strip()
    if not mobile:
        raise HTTPException(status_code=400, detail="Mobile cannot be empty")
    if not validate_phone_number(mobile):  # Log the failure
        raise HTTPException(status_code=400, detail="Invalid mobile number format")
    return mobile

def validate_country_code(country_code: str) -> str:
    country_code = country_code.strip()
    if not country_code:
        raise HTTPException(status_code=400, detail="Country code cannot be empty")
    # pattern = re.compile(r"^\+[1-9]\d{0,4}$")  # Country codes can be up to 5 digits
    pattern = re.compile(r"^\+[1-9]\d{0,4}(-\d{1,4})?$")
    if not pattern.match(country_code):
        raise HTTPException(status_code=400, detail="Invalid country code format. Use format like +1, +91, +1-268.")
    return country_code

