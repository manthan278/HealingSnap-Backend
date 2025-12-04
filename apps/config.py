from pydantic_settings import SettingsConfigDict
from fastapi_mail import ConnectionConfig
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Media Settings
    media_base_url: str = "https://api.healingsnap.com/"

    # Email Settings
    # mail_username: str
    # mail_password: str
    # mail_from: str
    # mail_port: int
    # mail_server: str
    # mail_starttls: bool
    # mail_ssl_tls: bool

    # Google OAuth Settings
    google_client_id: str = "your-google-client-id"
    google_client_secret: str = "your-google-client-secret"
    google_redirect_uri: str = "http://127.0.0.1:8000/auth/google/callback"
    google_authorization_url: str = "https://accounts.google.com/o/oauth2/auth"
    google_token_url: str = "https://oauth2.googleapis.com/token"
    google_userinfo_url: str = "https://www.googleapis.com/oauth2/v1/userinfo"

    # Pydantic v2 configuration using SettingsConfigDict
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    # Initialize Razorpay client
    razorpay_key_id: str = "rzp_test_INFKvgTELAiRQY"
    razorpay_key_secret: str = "qPxwQAkcYeM74HB6cRnGcMCp"
    razorpay_webhooks_secret: str = "N3_z8AWY8x-rJUSayOiF88d_SS7jedrBYqD2e0tCQpI"
    expo_access_token:str = "v7iLUuoJcPQ5dsD_0y9lCUFFXYA4aLCD-BmMryDc"

settings = Settings()


# Configure email using settings
# conf = ConnectionConfig(
#     MAIL_USERNAME=settings.mail_username,
#     MAIL_PASSWORD=settings.mail_password,
#     MAIL_FROM=settings.mail_from,
#     MAIL_PORT=settings.mail_port,
#     MAIL_SERVER=settings.mail_server,
#     MAIL_STARTTLS=settings.mail_starttls,
#     MAIL_SSL_TLS=settings.mail_ssl_tls,
#     USE_CREDENTIALS=True,
#     VALIDATE_CERTS=True
# )


