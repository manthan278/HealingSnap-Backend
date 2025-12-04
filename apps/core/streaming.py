import asyncio
import json

from sqlalchemy.orm import Session
from fastapi import Request

from apps.models import User, Notification

shutdown_event = asyncio.Event()


async def dispute_event_stream(db: Session, request: Request, current_user):
    """ Generator function to stream dispute notifications """
    while True:
        try:
            if await request.is_disconnected():
                break
            await asyncio.sleep(3)

            # Fetch the latest dispute notifications for the super admin
            admin_user = db.query(User).filter(User.id == current_user.id).first()
            if not admin_user:
                continue

            notifications_count = db.query(Notification).filter(
                Notification.target_id == admin_user.id, Notification.status == 'sent').count()

            new_disputes = db.query(Notification).filter(
                Notification.target_id == admin_user.id,
                Notification.target_type == "dispute_appointment",
                Notification.status == 'sent',
                Notification.sent_to_admin == False

            ).order_by(Notification.id.asc()).all()

            if new_disputes:
                for dispute in new_disputes:
                    dispute.sent_to_admin = True
                    db.add(dispute)

                    yield f"{json.dumps({'patient_name': dispute.appointment.patient.user.full_name, 'notification_count': notifications_count})}\n\n"
                db.commit()
            else:
                yield f"{json.dumps({'notification_count': notifications_count})}\n\n"
        except asyncio.CancelledError:
            print("Stream cancelled")
            break
