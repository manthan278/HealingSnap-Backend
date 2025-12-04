# from apps.base import Base
# from apps.database import engine
#
# from apps.models import (
#     User,
#     LoginSession,
#     DoctorProfile,
#     PatientProfile,
#     DoctorReview,
#     DoctorAvailability,
#     Appointment,
#     Payment,
#     Prescription
# )
#
# def main():
#     print("Registered Tables:")
#     for table_name in Base.metadata.tables:
#         print(table_name)
#
# if __name__ == "__main__":
#     main()


# from dotenv import load_dotenv
# import os
# import sys
# from apps.sms_service import SMSService
#
# # Ensure the script knows the path to .env
# from pathlib import Path
# dotenv_path = Path(__file__).parent / '.env'
# load_dotenv(dotenv_path=dotenv_path)
#
# print("DATABASE_URL:", os.getenv('DATABASE_URL'))
#
# # Ensure environment variables are set for testing
# os.environ["TEXTLOCAL_API_KEY"] = "NzQzMzY5NTU1MDRhNzY2Njc2NmQ0MzQ4NzM1MjM0MzA="
# os.environ["TEXTLOCAL_SENDER"] = "600010"
#
#
# # Instantiate SMSService
# sms_service = SMSService(
#     api_key=os.getenv("TEXTLOCAL_API_KEY"),
#     sender=os.getenv("TEXTLOCAL_SENDER")
# )
#
# # Test sending an SMS
# try:
#     success = sms_service.send_sms(mobile_number="918574634885", message="Test OTP is 123456")
#     if success:
#         print("SMS sent successfully.")
# except Exception as e:
#     print(f"Error sending SMS: {e}")




# Download the helper library from https://www.twilio.com/docs/python/install
import os
from twilio.rest import Client

# Find your Account SID and Auth Token at twilio.com/console
# and set the environment variables. See http://twil.io/secure
account_sid = "ACedd3fc27c71871d7431126b58a68d669"
auth_token = "47b18fc624c8a459a5132d44e108993d"
client = Client(account_sid, auth_token)

message = client.messages.create(
    body="Your OTP is 456789",
    from_="+17343392814",
    to="+919872693588",
)

print(message.body)
