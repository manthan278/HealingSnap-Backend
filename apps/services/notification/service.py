from exponent_server_sdk import (
    PushClient,
    PushMessage,
)
import requests
from apps.config import settings
from apps.constants import EXPO_CHANNEL_ID
from apps.models import LoginSession


class ExpoPushNotificationService:

    def __init__(self):
        self.session = requests.session()
        self.session.headers.update({
            "Authorization": f"Bearer {settings.expo_access_token}",
            "accept": "application/json",
            "accept-encoding": "gzip, deflate",
            "content-type": "application/json",
        })

    def send_push_notification(self, token, message, title, extra=None):
        try:
            notification = PushClient(session=self.session).publish(
                PushMessage(to=token, body=message, sound="default", title=title, data=extra, priority='high', channel_id=EXPO_CHANNEL_ID)
            )
            print("=================================================notification-detail=============================================")
            print(notification)
            return True
        except Exception as exc:
            print("token", "===================================", token)
            print(f"Error sending push notification: {exc}")
            return False

    def get_device_token(self, user_id, db):
        login_session = db.query(LoginSession).filter(LoginSession.user_id == user_id,LoginSession.is_active == True).first()
        return login_session.device_token if login_session else None

notification_service = ExpoPushNotificationService()


# import firebase_admin
# from firebase_admin import credentials, messaging

# class NotificationService:
#     def __init__(self, service_account_path):
#         # Initialize the Firebase Admin SDK
#         self.cred = credentials.Certificate(service_account_path)
#         firebase_admin.initialize_app(self.cred)
#
#     def send_push_notification(self, token, title, body, data=None):
#         """Send a push notification to a specific device token."""
#         message = messaging.Message(
#             notification=messaging.Notification(
#                 title=title,
#                 body=body,
#             ),
#             data=data if data else {},
#             token=token,
#         )
#
#         try:
#             response = messaging.send(message)
#             print('Successfully sent message:', response)
#             return response
#         except Exception as exc:
#             print('Error sending message:', exc)
#             return None