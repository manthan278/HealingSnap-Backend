import sys
from contextlib import asynccontextmanager


from fastapi import FastAPI
from pathlib import Path

from fastapi.openapi.utils import get_openapi
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse

from .chatbot.websockets import websocket_router
from .core.views import core_router, active_clients
from .database import engine
from .base import Base
from .auth.views import router as auth_router
from .doctors.views import router as doctor_router
from .chatbot.views import chatbot_router
from .patients.views import router as patient_router
from .super_admin.views import router as super_admin_router
from fixtures.views import router as fixture_router

from .payment.views import router as payment_router
from .appointment.views import router as appointment_router
from .middlewares import DeviceIPMiddleware, SuperAdminAuthMiddleware
from fastapi.middleware.cors import CORSMiddleware

from .payment import background_tasks

import logging

# Initialize database
Base.metadata.create_all(bind=engine)

# Initialize logging
logging.basicConfig(
    level=logging.DEBUG,  # Set to DEBUG for detailed logs
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("app.log")
    ]
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Server startup: Initializing application...")
    import signal

    def receive_signal(signalNumber, frame):
        print(f"Received signal: {signalNumber}, shutting down...")
        for task in active_clients:
            task.cancel()
        active_clients.clear()
        sys.exit()

    signal.signal(signal.SIGINT, receive_signal)
    signal.signal(signal.SIGTERM, receive_signal)

    yield

    print("Server shutdown: Cleaning up active connections...")
    for task in active_clients:
        task.cancel()
    active_clients.clear()

    background_tasks.shutdown_scheduler(background_tasks.scheduler)

    print("Shutdown complete.")


# FastAPI instance
app = FastAPI(swagger_ui_parameters={"persistAuthorization": True}, lifespan=lifespan)

# Add Device and IP validation middleware, with excluded routes
excluded_routes = [
    "/",
    "/auth/send-login-otp",
    "/auth/verify-login-otp",
    "/auth/resend-otp",
    "/auth/google/callback",
    "/fixtures/languages",
    "/fixtures/qualifications",
    "/fixtures/specialties",
    "/uploads",
    "/docs",  # Exclude Swagger UI
    "/openapi.json",  # Exclude OpenAPI spec
    "/super_admin",
    "/static",
    "/login",
]

app.include_router(websocket_router, prefix="/ws", tags=["websocket"])

# Add Device and IP validation middleware
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.add_middleware(SuperAdminAuthMiddleware)
app.add_middleware(DeviceIPMiddleware, excluded_routes=excluded_routes)

# Mount static files directory
app.mount("/static", StaticFiles(directory="apps/static"), name="static")

# Mount uploads files directory
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# Include routers
app.include_router(auth_router, prefix="/auth", tags=["Auth"])

app.include_router(chatbot_router, prefix="/chatbot", tags=["Chatbot"])
# Include the doctor router
app.include_router(doctor_router, prefix="/doctors", tags=["Doctors"])
app.include_router(patient_router, prefix="/patients", tags=["Patients"])
app.include_router(payment_router, prefix="/payment", tags=["Payment"])
app.include_router(appointment_router, prefix="/appointments", tags=["Appointments"])
app.include_router(fixture_router, prefix="/fixtures", tags=["Helping APIs"])
app.include_router(super_admin_router, prefix="/admin", tags=["SuperAdmin"])
app.include_router(core_router, prefix="/core", tags=["Core"])



def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    openapi_schema = get_openapi(
        title="FastAPI HealingSnap App",
        version="1.0.0",
        description="API for the HealingSnap App",
        routes=app.routes,
    )
    openapi_schema["components"]["securitySchemes"] = {
        "Bearer": {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": "Enter your JWT token to authenticate",
        }
    }
    for path in openapi_schema["paths"].values():
        for method in path.values():
            method.setdefault("security", [{"Bearer": []}])
    return openapi_schema


# Override the default OpenAPI schema
app.openapi = custom_openapi

BASE_UPLOAD_DIR = Path("uploads")
CHEQUES_DIR = BASE_UPLOAD_DIR / "cheques"

CHEQUES_DIR.mkdir(parents=True, exist_ok=True)



# @app.on_event("startup")
# def startup_event():
#     db = next(get_db())

# def receive_signal(signalNumber, frame):
#     print('Received:', signalNumber)
#     sys.exit()
#
#
# @app.on_event("startup")
# def on_startup():
#     """
#     Actions to perform on application startup.
#     """
#     import signal
#     signal.signal(signal.SIGINT, receive_signal)
#     logger.info("Application startup: Initializing background scheduler.")
#     # Scheduler is already initialized upon import in background_tasks.py
#
# @app.on_event("shutdown")
# async def on_shutdown():
#     """
#     Actions to perform on application shutdown.
#     """
#     logger.info("Application shutdown: Shutting down background scheduler.")
#     background_tasks.shutdown_scheduler(background_tasks.scheduler)
#
#     for connection in active_clients:
#         connection.cancel()
#     active_clients.clear()
#
#
#     print("All SSE connections closed.")
#     logger.info("Application shutdown: Shutting down background scheduler.")


@app.get("/")
def read_root():
    return RedirectResponse(url="/admin/login", status_code=302)
