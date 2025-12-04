import os
import requests
from fastapi import HTTPException


class SMSService:
    def __init__(self, api_key: str, sender: str):
        """
        Initialize the SMSService with API key and sender ID.
        """
        self.api_key = api_key
        self.sender = sender
        self.api_url = "https://api.textlocal.in/send/"

    def send_sms(self, mobile_number: str, message: str) -> bool:
        """
        Send an SMS to the specified mobile number with the provided message.
        """
        payload = {
            'apikey': self.api_key,
            'numbers': mobile_number,
            'message': message,
            'sender': self.sender,
            'test': '0'  # Set to '1' for testing without actual SMS
        }

        try:
            response = requests.post(self.api_url, data=payload)
            response.raise_for_status()
            response_data = response.json()

            if response_data.get('status') == 'success':
                return True
            else:
                # Extract error messages from the response
                errors = response_data.get('errors', [])
                error_messages = "; ".join([error.get('message', '') for error in errors])
                raise HTTPException(status_code=400, detail=f"SMS sending failed: {error_messages}")

        except requests.exceptions.RequestException as e:
            raise HTTPException(status_code=500, detail=f"Failed to send SMS: {str(e)}")


# Configuration for SMSService (ensure these are set in your environment variables)
TEXTLOCAL_API_KEY = os.getenv("TEXTLOCAL_API_KEY")
TEXTLOCAL_SENDER = os.getenv("TEXTLOCAL_SENDER")

print("TEXTLOCAL_API_KEY::: ", TEXTLOCAL_API_KEY)
print("TEXTLOCAL_SENDER:::: ", TEXTLOCAL_SENDER)

if not TEXTLOCAL_API_KEY or not TEXTLOCAL_SENDER:
    raise ValueError("TEXTLOCAL_API_KEY and TEXTLOCAL_SENDER must be set as environment variables.")

# Instantiate SMSService (singleton)
sms_service_instance = SMSService(api_key=TEXTLOCAL_API_KEY, sender=TEXTLOCAL_SENDER)

# Dependency to provide the singleton SMSService instance
def get_sms_service() -> SMSService:
    return sms_service_instance
