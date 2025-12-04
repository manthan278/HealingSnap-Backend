from typing import Union
from pydantic import BaseModel

class ApiResponse(BaseModel):
    success: bool
    status: int = 200
    message: Union[str, None] = None
    data: Union[dict, None] = None
    error: Union[str, None] = None
    is_login: Union[bool, None] = None
    hit_logout: Union[bool, None] = None
    appointment_dates: Union[list, None] = None
