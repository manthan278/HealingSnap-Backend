
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from fastapi import Request, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from typing import List

from starlette.responses import Response, RedirectResponse

from . import models
from .database import get_db, SessionLocal
from .models import LoginSession, User
from .auth.token import decode_access_token
from uuid import UUID

class DeviceIPMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, excluded_routes: List[str]):
        super().__init__(app)
        self.excluded_routes = excluded_routes

    async def dispatch(self, request: Request, call_next):
        # Check if the current route is in the excluded list
        if any(request.url.path.startswith(route) for route in self.excluded_routes):
            # Skip validation for excluded routes
            return await call_next(request)

        # Extract Authorization header
        authorization: str = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"detail": "Missing or invalid Authorization header"}
            )

        # Extract device_id from headers
        device_id: str = request.headers.get("device-id", "")
        if device_id:
            device_id = device_id.strip()
        else:
            # set device id to test if the requests are coming from postman or swagger
            device_id = "development-mode"
        if not device_id:
            return JSONResponse(
                status_code=400,
                content={"detail": "Device ID header is required"}
            )

        # Extract IP address
        ip_address: str = request.client.host

        # Extract and decode token
        try:
            token = authorization.split(" ")[1]
            payload = decode_access_token(token)
        except Exception as exc:
            return JSONResponse(
                status_code=401,
                content={"detail": f"Invalid token: {str(exc)}"}
            )

        if not payload:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid token payload"}
            )

        user_id: str = payload.get("sub")
        role: str = payload.get("role")
        if not user_id or not role:
            return JSONResponse(
                status_code=401,
                content={"detail": "Token missing required claims"}
            )

        # Validate UUID format
        try:
            user_uuid = UUID(user_id)
        except ValueError:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid user ID in token"}
            )

        # Session validation section
        try:
            # Obtain a new database session
            db: Session = next(get_db())

            # Query LoginSession with user_id, role, and device_id
            session = db.query(LoginSession).filter(
                LoginSession.user_id == user_uuid,
                LoginSession.role == role,
                LoginSession.device_id == device_id,
                LoginSession.is_active == True
            ).first()
        except SQLAlchemyError as exc:
            print("Error in DB", exc)
            return JSONResponse(
                status_code=500,
                content={"detail": f"Database error: {str(exc)}"}
            )

        if not session:
            # Notify user about a new device login attempt
            try:
                user = db.query(User).filter(User.id == user_uuid).first()
                if user:
                    pass
                    # if user.email:
                    #     device_info = f"Device ID: {device_id}, IP Address: {ip_address}"
                    #     await send_notification_to_user(
                    #         to_email=user.email,
                    #         ip_address=ip_address,
                    #         device_info=device_info,
                    #         device_id=device_id,
                    #         role=role
                    #     )
            except Exception as exc:
                return JSONResponse(
                    status_code=500,
                    content={"detail": f"Error sending notification: {str(exc)}"}
                )

            return JSONResponse(
                status_code=403,
                content={"detail": "Unauthorized device or IP address. Notification sent."}
            )

        # Check IP address mismatch
        # if session.ip_address != ip_address:
        #     return JSONResponse(
        #         status_code=403,
        #         content={"detail": "IP address mismatch. Please re-login."}
        #     )

        # Proceed to the endpoint
        response = await call_next(request)
        return response

class SuperAdminAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Extract Authorization header
        super_admin_excluded_routes = ["/admin/login", "/admin/logout", "/admin/forgot-password", "/admin/reset-password", "/admin/banners", "/admin/get_chat_messages"]

        if (
                not request.url.path.startswith("/admin")
                or any(request.url.path.startswith(route) for route in super_admin_excluded_routes)
        ):
            response = await call_next(request)
            return response
        token = request.cookies.get("user_token")
        if not token:
            return RedirectResponse(url="/admin/login")

        payload = decode_access_token(token)
        if not payload:
            response = RedirectResponse(url="/admin/login")
            response.delete_cookie("user_token")
            return response

        if payload and payload.get("role") not in ["super_admin", "support_admin", "emp_admin"]:
            return RedirectResponse(url="/admin/login")
        user_id = payload.get("sub")
        role = payload.get("role")
        db: Session = SessionLocal()

        current_user = db.query(models.User).filter(
            models.User.id == user_id,
            models.User.role == role,
            models.User.active_token == token
        ).first()
        if not current_user:
            return await self._handle_unauth(request)

        response = await call_next(request)
        return response

    async def _handle_unauth(self, request: Request):
        is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        if is_ajax:
            return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
        else:
            response = RedirectResponse(url="/admin/login")
            response.delete_cookie("user_token")
            return response
