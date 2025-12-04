import razorpay
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone

from apps.core.utils.datetime_utils import minutes_to_hhmm
from ..database import SessionLocal
from .. import models
import logging
from ..config import settings

logger = logging.getLogger(__name__)

razorpay_client = razorpay.Client(auth=(settings.razorpay_key_id, settings.razorpay_key_secret))

def expire_pending_appointments():
    """
    Expires appointments that have been pending for more than the allowed timeframe.
    Uses timezone-aware UTC datetimes.
    """
    db: Session = SessionLocal()
    try:
        # Define the expiration threshold (5 minutes)
        expiration_threshold = timedelta(minutes=5)
        current_time = datetime.utcnow().replace(tzinfo=timezone.utc)

        expiration_time = current_time + expiration_threshold
        logger.debug(f"Checking for appointments created before {expiration_time} to expire.")

        # Fetch appointments that are pending and created before the expiration_time
        expired_appointments = db.query(models.Appointment).filter(
            models.Appointment.status.in_(["draft"]),

        ).all()
        logger.debug(f"Found {len(expired_appointments)} appointments to expire.")

        for appointment in expired_appointments:

            draft_time = appointment.created_at + expiration_threshold
            if draft_time.tzinfo is None:
                draft_time = draft_time.replace(tzinfo=timezone.utc)
            if current_time >= draft_time:
                logger.debug(f"Expiring (deleting) appointment ID: {appointment.id}")
                db.delete(appointment)  # This will cascade delete related payments

        if expired_appointments:
            db.commit()
            logger.info(f"Expired (deleted) {len(expired_appointments)} pending appointments.")
        else:
            logger.info("No pending appointments to expire.")

    except Exception as e:
        db.rollback()
        logger.error(f"Error expiring appointments: {str(e)}")
    finally:
        db.close()



def initialize_scheduler():
    """
    Initializes the BackgroundScheduler and adds the expiration and refund jobs.
    """
    scheduler = BackgroundScheduler(job_defaults={'max_instances': 1})
    scheduler.add_job(expire_pending_appointments, 'interval', minutes=2, id='expire_appointments_job')
    scheduler.start()
    logger.info("Background Scheduler started with expire and refund jobs.")
    return scheduler

def shutdown_scheduler(scheduler):
    """
    Shuts down the BackgroundScheduler gracefully.
    """
    scheduler.shutdown()
    logger.info("Background Scheduler shut down.")

# Initialize the scheduler when the module is imported
scheduler = initialize_scheduler()
