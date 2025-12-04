from sqlalchemy.orm import Session

from datetime import datetime

from apps.models import Notification


class NotificationService:
    @staticmethod
    def create_notification(db: Session, from_user_id, target_id, target_type, title, message, status="sent", appointment_id=None, admin_notification=None):
        notification = Notification(
            from_user_id=from_user_id,
            target_id=target_id,
            target_type=target_type,
            title=title,
            message=message,
            status=status,
            created_at=datetime.utcnow(),
            appointment_id=appointment_id,
            sent_to_admin=False,
            admin_notification=admin_notification
        )
        db.add(notification)
        db.commit()
        db.refresh(notification)
        return notification

    @staticmethod
    def get_notifications(db: Session, target_id=None, from_user_id=None, status=None, limit=10, offset=0):
        query = db.query(Notification)
        if target_id:
            query = query.filter(Notification.target_id == target_id)
        if from_user_id:
            query = query.filter(Notification.from_user_id == from_user_id)
        if status:
            query = query.filter(Notification.status == status)
        return query.order_by(Notification.created_at.desc()).limit(limit).offset(offset).all()

    @staticmethod
    def update_notification_status(db: Session, notification_id, status):
        notification = db.query(Notification).filter(Notification.id == notification_id).first()
        if notification:
            notification.status = status
            db.commit()
            return notification
        return None

    @staticmethod
    def delete_notification(db: Session, notification_id):
        notification = db.query(Notification).filter(Notification.id == notification_id).first()
        if notification:
            db.delete(notification)
            db.commit()
            return True
        return False
