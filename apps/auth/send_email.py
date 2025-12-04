import os
import logging
from dotenv import load_dotenv
from jinja2 import Template

from fastapi_mail import FastMail, MessageSchema
from pydantic import EmailStr
from ..config import conf

load_dotenv()

logging.basicConfig(level=logging.DEBUG)

async def send_notification_to_user(to_email: str, ip_address: str, device_info: str):
    # Construct the path dynamically
    template_path = os.path.join(os.path.dirname(__file__), "email_templates", "login_notification.html")    # Debug log

    # Read and render the template
    try:
        with open(template_path, "r") as file:
            template = Template(file.read())
    except FileNotFoundError:
        raise FileNotFoundError(f"Email template not found at {template_path}")

    html_content = template.render(ip_address=ip_address, device_info=device_info)

    # Create email message
    message = MessageSchema(
        subject="New Login Notification",
        recipients=[to_email],
        body=html_content,
        subtype="html"
    )

    # Send email
    fm = FastMail(conf)
    await fm.send_message(message)


async def send_email_verfication_otp(to_email: EmailStr, otp: str):
    message = MessageSchema(
        subject="Your Email Verification OTP",
        recipients=[to_email],
        body=f"Your OTP is {otp}. It will expire in 10 minutes.",
        subtype="plain"
    )
    fm = FastMail(conf)
    await fm.send_message(message)


async def send_otp_for_forgot_password(email: str, otp: str):
    message = MessageSchema(
        subject="Password Reset OTP",
        recipients=[email],
        body=f"Your OTP for password reset is: {otp}",
        subtype="plain"
    )
    fm = FastMail(conf)
    await fm.send_message(message)
