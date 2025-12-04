import hmac
import hashlib
from typing import List, Optional

import pytz
import razorpay
import uuid

import logging
from fastapi import APIRouter, Depends, HTTPException, status, Query

from sqlalchemy.orm import Session, joinedload
from fastapi import Request, Response
from datetime import timedelta, datetime, timezone
from zoneinfo import ZoneInfo
import time

from apps.core.utils.datetime_utils import convert_time_string_to_time, convert_time_to_minutes
from .schemas import SubscriptionCancelRequest, SuccessSubscriptionBody, PaymentHistoryResponse
from ..core.response import ApiResponse
from ..core.utils.wallet_utils import create_wallet_transaction
from ..core.utils.base_utils import calculate_remaining_amount, get_active_subscription_info, update_payment_status, \
    get_credit
from ..auth.dependencies import role_required, get_current_user
from ..constants import PLANS_DICTIONARY
from ..database import get_db
from .. import models
from . import schemas as payment_schemas
from ..config import settings
from ..models import Payment, Appointment, Subscription, PatientProfile
from ..services.razor_pay import razorpay_service

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/verify-payment", response_model=payment_schemas.PaymentVerificationResponse)
async def verify_payment(
    payment_verification: payment_schemas.PaymentVerificationRequest,
    current_user: models.User = Depends(role_required("patient")),
    db: Session = Depends(get_db)
):
    """
    Verify the payment signature sent by Razorpay and update payment records.
    Handle both successful and failed payment scenarios.
    """
    verify_status = payment_verification.status
    appointment_id = payment_verification.appointment_id
    if not all([verify_status, appointment_id]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing payment details."
        )

    if verify_status == "failed":
        # Handle failed payment
        return handle_failed_payment(payment_verification, db)
    elif verify_status == "success":
        # Handle successful payment
        return handle_successful_payment(payment_verification, db, current_user.id)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid payment status."
        )

def handle_failed_payment(payment_verification: payment_schemas.PaymentVerificationRequest, db: Session):
    razorpay_order_id = payment_verification.razorpay_order_id

    if razorpay_order_id:
        # Retrieve appointment ID from notes
        order_details = razorpay_service.retrieve_order(razorpay_order_id)
        if not order_details:
            logger.error("Error fetching order details from Razorpay.")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Error fetching order details from Razorpay.",
            )
        notes = order_details.get("notes", {})
        appointment_id = notes.get("appointment_id")

        if not appointment_id:
            logger.error("Appointment ID missing in notes.")
            raise HTTPException(status_code=400, detail="Missing appointment ID in notes.")
    else:
        appointment_id = payment_verification.appointment_id

    # Start a database transaction
    try:
        with db.begin_nested():
            appointment = db.query(models.Appointment).filter(
                models.Appointment.id == appointment_id
            ).with_for_update().first()

            if not appointment:
                logger.error(f"Appointment ID {appointment_id} not found.")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Appointment ID {appointment_id} not found."
                )

            if appointment.status == "draft":
                # Fetch associated payment
                payment = db.query(models.Payment).filter(
                    models.Payment.appointment_id == appointment_id
                ).first()

                if payment:
                    # Delete payment record
                    db.delete(payment)

                # Delete appointment record
                db.delete(appointment)
                logger.info(
                    f"Deleted Appointment ID {appointment_id} and associated Payment ID {payment.id if payment else 'N/A'} due to failed payment."
                )
            else:
                logger.warning(f"Appointment ID {appointment_id} is not in draft state. No deletion performed.")
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Appointment is already confirmed or cancelled."
                )

        db.commit()
    except HTTPException as he:
        db.rollback()
        raise he
    except Exception as e:
        db.rollback()
        logger.error(f"Error processing failed payment verification: {str(e)}")
        raise HTTPException(status_code=500, detail="Error processing failed payment verification.")

    return payment_schemas.PaymentVerificationResponse(
        message="Payment was not completed and the appointment has been deleted.",
        success=False
    )

def handle_successful_payment(payment_verification: payment_schemas.PaymentVerificationRequest, db: Session, current_user_id):
    razorpay_payment_id = payment_verification.razorpay_payment_id
    razorpay_order_id = payment_verification.razorpay_order_id
    razorpay_signature = payment_verification.razorpay_signature
    appointment_id = payment_verification.appointment_id
    if razorpay_signature:
        # Generate signature using HMAC SHA256
        generated_signature = hmac.new(
            key=settings.razorpay_key_secret.encode(),
            msg=f"{razorpay_order_id}|{razorpay_payment_id}".encode(),
            digestmod=hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(generated_signature, razorpay_signature):
            logger.warning("Invalid payment signature.")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid payment signature."
            )
    try:
        # Fetch the payment record
        payment = db.query(models.Payment).filter(
            models.Payment.id == payment_verification.payment_id
        ).first()
        if razorpay_payment_id:
            payment.razorpay_payment_id = razorpay_payment_id
        if not payment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Payment record not found."
            )

        appointment = db.query(models.Appointment).filter(
            models.Appointment.id == appointment_id
        ).first()
        #
        if not appointment:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Appointment ID {appointment_id} not found."
            )

        if appointment.status == "draft":

            # Confirm the appointment
            appointment.status = "pending"
            appointment.payment_status = "completed"
            db.add(appointment)

        if payment_verification.use_wallet:
            patient_wallet = db.query(models.Wallet).filter(models.Wallet.id == appointment.patient.user.wallet.id).first()
            if patient_wallet:
                if payment_verification.wallet_amount != 0:
                    create_wallet_transaction(
                        db, patient_wallet, payment_verification.wallet_amount, "Debit", appointment.id, payment.id, True
                    )

        doctor_wallet = db.query(models.Wallet).filter(
            models.Wallet.id == appointment.doctor.user.wallet.id).with_for_update().first()
        if doctor_wallet:
            create_wallet_transaction(
                db, doctor_wallet, payment_verification.consultation_fee, "Credit", appointment.id, None, False
            )
        if payment and payment.payment_status != 'completed':
            payment.payment_status = 'completed'
        payment.payment_method = payment_verification.payment_method
        db.add(payment)
        db.commit()
        logger.info(f"Payment updated successfully")  # Debugging after commit

        return payment_schemas.PaymentVerificationResponse(
            message="Payment already verified.",
            success=True
        )
    except HTTPException as he:
        db.rollback()
        raise he
    except Exception as e:
        db.rollback()
        logger.error(f"Error processing payment verification: {str(e)}")
        raise HTTPException(status_code=500, detail="Error processing payment verification.")


@router.post("/webhooks", status_code=status.HTTP_200_OK)
async def razorpay_webhook(request: Request, db: Session = Depends(get_db)):
    """
    Handle Razorpay webhook events securely.
    """
    payload = await request.body()
    print("Webhook Payload", payload)
    received_signature = request.headers.get("X-Razorpay-Signature")
    # Validate the webhook signature
    try:
        razorpay_service.verify_webhook_signature(payload, received_signature)
    except Exception as e:
        logger.error(f"Signature verification failed for payload: {payload}")

    # Parse the JSON payload
    try:
        event = await request.json()
    except Exception as e:
        logger.error(f"Invalid JSON payload: {str(e)}")
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")

    event_type = event.get("event")
    payload_data = event.get("payload", {}).get("payment", {}).get("entity", {})

    if not event_type or not payload_data:
        logger.warning("Incomplete webhook payload.")
        raise HTTPException(status_code=400, detail="Incomplete webhook payload.")

    payment_id = payload_data.get("id")
    order_id = payload_data.get("order_id")
    order_details = razorpay_service.retrieve_order(order_id)
    invoice_details = razorpay_service.retrieve_invoice(payload_data.get('invoice_id'))
    status_event = event_type  # e.g., "payment.captured"
    print("Order Details before saving in db", order_details)
    logger.info(f"Received webhook event: {event_type} for Payment ID: {payment_id}, Order ID: {order_id}")

    if invoice_details and invoice_details.get("subscription_id") and 'refund' not in status_event:
        logger.info("-------------------------- Saving subscription payment record --------------------------")

        subscription_id = invoice_details.get('subscription_id')
        subscription = db.query(models.Subscription).filter(
            models.Subscription.subscription_id == subscription_id).first()
        print("Subscription exists?: ", subscription)
        if subscription:
            # create payment object for subscription payment record and update the payment status to completed
            payment = models.Payment(
                appointment_id=None,
                subscription_id=subscription.id,
                amount=int(round(order_details.get('amount') / 100, 2)),
                payment_method=payload_data.get("method"),
                payment_status="completed",
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id
            )
            db.add(payment)
            db.commit()
    elif order_details.get('notes') and order_details['notes'].get('appointment_id'):
        notes = order_details.get("notes", {})
        print("=============================================notes================================================", notes)

        appointment_id = notes.get("appointment_id")
        if status_event == "payment.captured":
            payment_obj = db.query(models.Payment).filter(
                models.Payment.appointment_id == appointment_id
            ).first()
            if payment_obj:
                payment_obj.payment_status = "completed"
            appointment_obj = db.query(models.Appointment).filter(
                models.Appointment.id == appointment_id
            ).first()
            if appointment_obj:
                appointment_obj.payment_status = "completed"
                appointment_obj.status = "pending"
                db.commit()
        elif status_event == "payment.failed":
            payment_obj = db.query(models.Payment).filter(
                models.Payment.appointment_id == appointment_id
            ).first()
            payment_obj.payment_status = "failed"
            appointment = db.query(models.Appointment).filter(
                models.Appointment.id == appointment_id
            ).first()
            appointment.payment_status = "failed"
            appointment.status = "draft"
            db.commit()
    # elif status_event == "refund.created":
    #     if invoice_details and invoice_details.get("subscription_id"):
    #         logger.info("-------------------------- Saving subcription refund process --------------------------")
    #         subscription = db.query(models.Subscription).filter(
    #             models.Subscription.subscription_id == invoice_details.get('subscription_id')).first()
    #         db.query(models.Payment).filter(
    #             models.Payment.payment_status == 'refund_initiated',
    #             models.Payment.subscription_id==subscription.id
    #         ).update({'payment_status':'refund_completed'})
    #     elif order_details.get("notes") and order_details["notes"].get("appointment_id"):
    #         logger.info("-------------------------- Saving appointment refund process --------------------------")
    #         db.query(models.Payment).filter(
    #             models.Payment.payment_status == 'refund_initiated',
    #             models.Payment.appointment_id == order_details["notes"].get("appointment_id")
    #         ).update({'payment_status': 'refund_completed'})
    #         db.commit()
    elif status_event == "refund.processed":
        if invoice_details and invoice_details.get("subscription_id"):
            logger.info("-------------------------- Saving subscription refund --------------------------")
            subscription = db.query(models.Subscription).filter(
                models.Subscription.subscription_id == invoice_details.get('subscription_id')).first()
            if subscription:
                payment = models.Payment(
                    appointment_id=None,
                    subscription_id=subscription.id,
                    amount=int(round(invoice_details.get('amount') / 100, 2)),
                    payment_method=payload_data.get("method"),
                    payment_status="refund_completed",
                    razorpay_order_id=order_id,
                    razorpay_payment_id=payment_id
                )
                db.add(payment)
                db.commit()
        elif order_details.get("notes") and order_details["notes"].get("appointment"):
            logger.info("-------------------------- Saving appointment refund --------------------------")
            payment = models.Payment(
                appointment_id=order_details["notes"].get("appointment"),
                subscription_id=None,
                amount=int(round(order_details.get('amount') / 100, 2)),
                payment_method=payload_data.get("method"),
                payment_status="refund_completed",
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id
            )
            db.add(payment)
            db.commit()

    elif status_event == "refund.failed":
        if order_details.get('subscription_id'):
            logger.info("-------------------------- Saving subscription refund failed --------------------------")
            db.query(models.Payment).filter(
                models.Payment.payment_status == 'refund_failed',
                models.Payment.subscription_id == order_details.get('subscription_id')
            ).update({'payment_status': 'refund_failed'})
            db.commit()
        elif order_details.get("notes") and order_details["notes"].get("appointment_id"):
            logger.info("-------------------------- Saving appointment refund failed --------------------------")
            db.query(models.Payment).filter(
                models.Payment.payment_status == 'refund_failed',
                models.Payment.appointment_id == order_details["notes"].get("appointment_id")
            ).update({'payment_status': 'refund_failed'})
            db.commit()


    # Fetch Payment Record
    # payment = db.query(models.Payment).filter(
    #     models.Payment.razorpay_order_id == order_id
    # ).first()
    #
    # if not payment or status_event == "refund.initiated":
    #     # Optionally, you can choose to create a payment record here
    #     order_details = razorpay_service.retrieve_invoice(payload_data.get('invoice_id'))
    #     if order_details and order_details.get('subscription_id'):
    #         subscription_id = order_details.get('subscription_id')
    #         subscription = db.query(models.Subscription).filter(models.Subscription.subscription_id == subscription_id).first()
    #         status = None
    #         if status_event == "refund.initiated":
    #             status = "refund_initiated"
    #         else:
    #             status = "completed"
    #         if subscription:
    #             # create payment object for subscription payment record and update the payment status to completed
    #             payment = models.Payment(
    #                 appointment_id=None,
    #                 subscription_id=subscription.id,
    #                 amount=int(round(order_details.get('amount') / 100,2)),
    #                 payment_method=payload_data.get("method"),
    #                 payment_status="completed",
    #                 razorpay_order_id=order_id,
    #                 razorpay_payment_id=payment_id
    #             )
    #             db.add(payment)
    #             db.commit()
    #             print("Order Details in order to save in the subscription", order_details)
    #             return {"status": "failure", "detail": "Payment record not found."}
    #     else:
    #         logger.warning(f"Payment record not found for Order ID: {order_id}")
    #         return {"status": "failure", "detail": "Payment record not found."}
    # try:
    #     if status_event == "payment.captured":
    #         if payment.payment_status == "completed":
    #             logger.info(f"Payment already completed for Payment ID: {payment.id}")
    #             return payment_schemas.PaymentVerificationResponse(
    #                 message="Payment already verified.",
    #                 success=True
    #             )
    #
    #         # Update payment status
    #         payment.payment_status = "completed"
    #
    #         # Retrieve appointment ID from notes
    #         try:
    #             # Fetch order details to retrieve notes
    #             order_details = razorpay_service.retrieve_order(order_id)
    #             if not order_details:
    #                 logger.error("Error fetching order details from Razorpay.")
    #                 raise HTTPException(
    #                     status_code=status.HTTP_400_BAD_REQUEST,
    #                     detail="Error fetching order details from Razorpay.",
    #                 )
    #             notes = order_details.get("notes", {})
    #             appointment_id = notes.get("appointment_id")
    #             patient_id = notes.get("patient_id")
    #             doctor_id = notes.get("doctor_id")
    #             appointment_date = notes.get("appointment_date")
    #             duration = notes.get("duration")
    #
    #             if not all([appointment_id, patient_id, doctor_id, appointment_date, duration]):
    #                 logger.error("Essential appointment details missing in notes.")
    #                 raise HTTPException(status_code=400, detail="Missing appointment details in notes.")
    #
    #             # Start a database transaction
    #             with db.begin_nested():
    #                 appointment = db.query(models.Appointment).filter(
    #                     models.Appointment.id == appointment_id
    #                 ).with_for_update().first()
    #
    #                 if not appointment:
    #                     logger.error(f"Appointment ID {appointment_id} not found.")
    #                     raise HTTPException(
    #                         status_code=status.HTTP_400_BAD_REQUEST,
    #                         detail=f"Appointment ID {appointment_id} not found."
    #                     )
    #
    #                 if appointment.status != "draft":
    #                     logger.warning(f"Appointment ID {appointment_id} is not in draft state.")
    #                     raise HTTPException(
    #                         status_code=status.HTTP_400_BAD_REQUEST,
    #                         detail="Appointment is already confirmed or cancelled."
    #                     )
    #
    #                 # Confirm the appointment
    #                 appointment.payment_status = "completed"
    #                 db.add(appointment)
    #
    #         except razorpay.errors.BadRequestError as e:
    #             logger.error(f"Razorpay BadRequestError: {str(e)}")
    #             raise HTTPException(
    #                 status_code=status.HTTP_400_BAD_REQUEST,
    #                 detail="Error fetching order details from Razorpay.",
    #             )
    #         except HTTPException as he:
    #             db.rollback()
    #             raise he
    #         except Exception as e:
    #             db.rollback()
    #             logger.error(f"Error confirming appointment: {str(e)}")
    #             raise HTTPException(status_code=500, detail="Error confirming appointment.")
    #
    #     elif status_event == "payment.failed":
    #         # Update payment status
    #         payment.payment_status = "failed"
    #
    #         # Retrieve appointment ID from notes
    #         try:
    #             # Fetch order details to retrieve notes
    #             order_details = razorpay_service.retrieve_order(order_id)
    #             if not order_details:
    #                 logger.error("Error fetching order details from Razorpay.")
    #                 raise HTTPException(
    #                     status_code=status.HTTP_400_BAD_REQUEST,
    #                     detail="Error fetching order details from Razorpay."
    #                 )
    #             notes = order_details.get("notes", {})
    #             appointment_id = notes.get("appointment_id")
    #
    #             if not appointment_id:
    #                 logger.error("Appointment ID missing in notes.")
    #                 raise HTTPException(status_code=400, detail="Missing appointment ID in notes.")
    #
    #             # Start a database transaction
    #             with db.begin_nested():
    #                 appointment = db.query(models.Appointment).filter(
    #                     models.Appointment.id == appointment_id
    #                 ).with_for_update().first()
    #
    #                 if not appointment:
    #                     logger.error(f"Appointment ID {appointment_id} not found.")
    #                     raise HTTPException(
    #                         status_code=status.HTTP_400_BAD_REQUEST,
    #                         detail=f"Appointment ID {appointment_id} not found."
    #                     )
    #
    #                 if appointment.status != "draft":
    #                     logger.warning(f"Appointment ID {appointment_id} is not in pending state.")
    #                     # Optionally, skip updating if already confirmed or cancelled
    #                     raise HTTPException(
    #                         status_code=status.HTTP_400_BAD_REQUEST,
    #                         detail="Appointment is already confirmed or cancelled."
    #                     )
    #
    #                 # Cancel the appointment
    #                 appointment.status = "draft"
    #                 appointment.payment_status = "failed"
    #                 db.add(appointment)
    #
    #         except razorpay.errors.BadRequestError as e:
    #             logger.error(f"Razorpay BadRequestError: {str(e)}")
    #             raise HTTPException(
    #                 status_code=status.HTTP_400_BAD_REQUEST,
    #                 detail="Error fetching order details from Razorpay.",
    #             )
    #         except HTTPException as he:
    #             db.rollback()
    #             raise he
    #         except Exception as e:
    #             db.rollback()
    #             logger.error(f"Error cancelling appointment: {str(e)}")
    #             raise HTTPException(status_code=500, detail="Error cancelling appointment.")
    #     elif status_event == "refund.created":
    #
    #     elif status_event == "refund.processed":
    #         payment.payment_status = "refund_completed"
    #     elif status_event == "refund.failed":
    #         payment.payment_status = "refund_failed"
    #     else:
    #         logger.warning(f"Unhandled event type: {event_type}")
    #         # Optionally, handle other event types
    #
    #     db.commit()
    # except HTTPException as he:
    #     db.rollback()
    #     raise he
    # except Exception as e:
    #     db.rollback()
    #     logger.error(f"Error processing webhook: {str(e)}")
    #     raise HTTPException(status_code=500, detail="Error processing webhook.")

    return {"status": "success"}

# ------------------------------------------------------------------------------
# Subscription Functions
# ------------------------------------------------------------------------------

@router.get("/subscription-plans", response_model=List[payment_schemas.SubscriptionPlanResponse])
def list_subscription_plans(
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """
    Retrieve and list all active subscription plans directly from Razorpay.
    """
    try:
        active_subscription = get_active_subscription_info(db, current_user=current_user.id)

        if active_subscription.get("is_active") and active_subscription.get('current_billing_end'):
            remaining_amount = calculate_remaining_amount(active_subscription)
            can_update_subscription = active_subscription.get("can_update_subscription")
        else:
            remaining_amount = 0
            can_update_subscription = False
        # Fetch all plans from Razorpay. The API returns a dictionary with an "items" key.
        plans_response = razorpay_service.get_all_plans()
        razorpay_plans = plans_response.get("items", [])

        # Map Razorpay plan data into our response schema
        mapped_plans = []
        for plan in razorpay_plans:
            if PLANS_DICTIONARY.get(plan.get("id")):
                item = plan.get("item", {})
                amount = item.get("amount")
                mapped_plan = {
                    "name": item.get("name"),
                    "description": item.get("description"),
                    # Convert amount (in paise) to rupees if available
                    "price": float(amount) / 100 if amount is not None else 0.0,
                    "interval": plan.get("period"),
                    "interval_count": plan.get("interval"),
                    "plan_id": plan.get("id"),
                    "is_active": True,
                    "features": PLANS_DICTIONARY.get(plan.get("id")),
                }
                if plan.get("id") == active_subscription.get("plan_id"):
                    mapped_plan.update({"remaining_amount": remaining_amount, "can_update_subscription":can_update_subscription})
                mapped_plans.append(mapped_plan)

        return mapped_plans

    except Exception as e:
        logger.error(f"Error fetching subscription plans from Razorpay: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error fetching subscription plans."
        )


@router.post(
    "/create-subscription",
    status_code=status.HTTP_201_CREATED
)
def create_subscription(
    response:Response,
    subscription_request: payment_schemas.SubscriptionRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Subscribe the current user to the selected plan. This creates a subscription in Razorpay and saves the subscription record in your database.
    """

    razorpay_plan_id = subscription_request.plan_id

    if subscription_request.subscription_id and subscription_request.is_upgrade == False:
        subscription, error = razorpay_service.update_subscription(subscription_request.subscription_id, {
            "plan_id": razorpay_plan_id,
            "schedule_change_at": "cycle_end"
        })

        if error:
            response.status_code = status.HTTP_400_BAD_REQUEST
            return ApiResponse(
                success=False,
                status=400,
                error=f"{error}"
            )


        db.query(models.Subscription).filter(models.Subscription.subscription_id == subscription_request.subscription_id).update(
            {"is_downgrade_scheduled": True, "downgrade_plan_id": razorpay_plan_id}
        )
        db.commit()
        return ApiResponse(
            success=True,
            status=201,
            message="Subscription has been scheduled to update at the current billing cycle."
        )



    # Create the Razorpay subscription.
    try:
        # Prepare the parameters. The total_count can be set to 0 (infinite) or a fixed number.
        notes = {"user_id": str(current_user.id),"plan_id": str(razorpay_plan_id)}
        razorpay_subscription = razorpay_service.create_subscription(razorpay_plan_id, notes)
    except razorpay.errors.BadRequestError as e:
        logger.error(f"Error creating Razorpay subscription: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Error creating subscription in Razorpay.")


    # Create a local subscription record.
    subscription = models.Subscription(
        user_id=current_user.id,
        plan_id=razorpay_plan_id,
        status=razorpay_subscription.get("status"),  # Will be updated via webhook events.
        subscription_id=razorpay_subscription.get("id"),
        amount=subscription_request.amount,
        currency=subscription_request.currency,
    )
    db.add(subscription)
    db.commit()
    db.refresh(subscription)
    subscription_dict = subscription.__dict__
    subscription_dict.update({"key":settings.razorpay_key_id, "currency": "INR", "order_id": uuid.uuid4().hex[:32]})
    return subscription_dict


@router.get("/my-subscriptions", response_model=List[payment_schemas.SubscriptionResponse])
def list_my_subscriptions(
        current_user: models.User = Depends(get_current_user),
        db: Session = Depends(get_db)
):
    if current_user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")

    subscriptions = db.query(models.Subscription).filter(models.Subscription.user_id == current_user.id).all()

    updated_subscriptions = []
    for sub in subscriptions:
        if sub.subscription_id:
            try:
                # Fetch the latest details from Razorpay for this subscription.
                razorpay_sub = razorpay_service.retrieve_subscription(sub.subscription_id)
                # Update subscription fields as needed.
                sub.status = razorpay_sub.get("status", sub.status)
            except Exception as e:
                logger.error(f"Error fetching subscription {sub.subscription_id}: {e}")
        updated_subscriptions.append(sub)

    return updated_subscriptions


@router.post("/cancel-subscription", response_model=payment_schemas.SubscriptionResponse)
def cancel_subscription(
        subscription: SubscriptionCancelRequest,
        db: Session = Depends(get_db),
        current_user: models.User = Depends(get_current_user)
):
    """
    Cancel an active subscription. This endpoint calls Razorpay's cancel API and then updates the local
    subscription record using the API response. The end date is taken from the Razorpay API response
    (e.g. from 'ended_at' or 'end_at') instead of being provided by the user.
    """
    subscription_id = subscription.subscription_id
    try:
        subscription = db.query(models.Subscription).filter(
            models.Subscription.subscription_id == subscription_id,
            models.Subscription.user_id == current_user.id
        ).with_for_update().first()
    except Exception as e:
        raise HTTPException(status_code=404, detail="Subscription not found.")
    print(subscription.status)
    if not subscription:

        raise HTTPException(status_code=404, detail="Subscription not found.")

    if subscription.status in ["cancelled", "expired"]:

        raise HTTPException(status_code=400, detail="Subscription already cancelled or expired.")

    # Check if 24 hours passed since the subscription has been created or not
    # if subscription.created_at + timedelta(hours=24) > datetime.now():
    #     raise HTTPException(status_code=400, detail="You won't be able to update or downgrade the subscription within 24 hours.")

    try:
        # Cancel subscription on Razorpay and capture the response.
        cancel_response = razorpay_service.cancel_subscription(subscription.subscription_id)
    except razorpay.errors.BadRequestError as e:
        logger.error(f"Error cancelling Razorpay subscription: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Error cancelling subscription in Razorpay."
        )

    # Update the local subscription status using the API response.
    subscription.status = "cancelled"

    # Use the 'ended_at' field if available; otherwise fallback to 'end_at'.
    end_timestamp = cancel_response.get("ended_at") or cancel_response.get("end_at")
    if end_timestamp:
        subscription.end_date = datetime.fromtimestamp(end_timestamp)
    else:
        # If neither field is present, you may choose to set a default or leave it unchanged.
        subscription.end_date = None

    db.commit()
    db.refresh(subscription)

    return subscription


def schedule_cancellation(subscription_id: str, delay: float):
    """
    A simple background task to cancel the subscription after a given delay.
    Note: This is an in-memory scheduler; use a persistent scheduler in production.
    """
    time.sleep(delay)
    try:
        razorpay_service.cancel_subscription(subscription_id)
        logger.info(f"Subscription {subscription_id} cancelled after scheduled delay.")
    except Exception as e:
        logger.error(f"Scheduled cancellation failed for {subscription_id}: {e}")

@router.post("/subscription-webhook", status_code=status.HTTP_200_OK)
async def subscription_webhook(request: Request, db: Session = Depends(get_db)):
    """
    Handle Razorpay subscription webhook events securely.
    """
    payload = await request.body()
    received_signature = request.headers.get("X-Razorpay-Signature")

    #Validate the webhook signature
    try:
        razorpay_service.verify_webhook_signature(payload, received_signature)
    except Exception as e:
        logger.error(f"Signature verification failed for payload: {payload}")
    try:
        event = await request.json()
    except Exception as e:
        print("Invalid JSON payload")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload."
        )
    event_type = event.get("event")
    payload_data = event.get("payload", {}).get("subscription", {}).get("entity", {})
    print(payload_data, "======================================================subscription=====================================")
    if not event_type or not payload_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incomplete webhook payload."
        )
    razorpay_subscription_id = payload_data.get("id")
    logger.info(f"Received webhook event: {event_type} for Subscription ID: {razorpay_subscription_id}")
    # Retrieve the local subscription record
    subscription = db.query(models.Subscription).filter(
        models.Subscription.subscription_id == razorpay_subscription_id
    ).first()
    if not subscription:
        logger.error("Subscription record not found for the given Razorpay subscription ID.")
        return {"status": "failure", "detail": "Subscription record not found."}
    # Update the local subscription record based on the event type.
    if event_type == "subscription.charged":
        subscription.status = "active"
        subscription.plan_id = payload_data.get("plan_id")
        if payload_data.get("current_start"):
            subscription.start_date = datetime.fromtimestamp(payload_data["current_start"])
        if payload_data.get("current_end"):
            subscription.next_billing_date = datetime.fromtimestamp(payload_data["current_end"])
    elif event_type == "subscription.pending":
        subscription.status = "pending"
    elif event_type == "subscription.cancelled":
        subscription.status = "cancelled"
        #Refund the remaining amount
        end_timestamp = payload_data.get("ended_at") or payload_data.get("end_at")
        subscription.end_date = datetime.fromtimestamp(end_timestamp)
        active_subscription = get_active_subscription_info(db, razorpay_subscription_id=razorpay_subscription_id)
        refund_amount = calculate_remaining_amount(active_subscription)
        if refund_amount > 0:
            # Refund the amount via Razorpay
            invoices = razorpay_service.get_invoices({'subscription_id': subscription.subscription_id, 'status': 'paid'})
            if invoices:
                payment_id = invoices.get("items")[0].get('payment_id')
                refund_obj = razorpay_service.refund_payment(payment_id, refund_amount * 100)
                print("Refund:",refund_obj)
                db.commit()
    elif event_type == "subscription.completed":
        subscription.status = "completed"
        end_timestamp = payload_data.get("ended_at") or payload_data.get("end_at")
        if end_timestamp:
            subscription.end_date = datetime.fromtimestamp(end_timestamp)
    elif event_type == "subscription.updated":
        # Update the subscription based on updated values.
        updated_status = payload_data.get("status")
        if updated_status:
            subscription.status = updated_status
        if payload_data.get("current_start"):
            subscription.start_date = datetime.fromtimestamp(payload_data["current_start"])
        if payload_data.get("current_end"):
            subscription.next_billing_date = datetime.fromtimestamp(payload_data["current_end"])
    else:
        logger.warning(f"Unhandled subscription event type: {event_type}")
    # Commit the changes to the database.
    db.commit()
    logger.info("Subscription webhook updated successfully")
    return {"status": "success", "detail": f"Subscription updated based on event {event_type}."}


@router.post("/update-subscription", status_code=status.HTTP_200_OK)
def update_subscription(request_body: SuccessSubscriptionBody,db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """
    Handle successful subscription payment.
    """
    if request_body.status == "cancelled":
        try:
            subscription = db.query(models.Subscription).filter(
                models.Subscription.subscription_id == request_body.subscription_id,
                models.Subscription.user_id == current_user.id
            ).first()
        except Exception as e:
            raise HTTPException(status_code=404, detail="Subscription not found.")
        try:
            # Cancel subscription on Razorpay and capture the response.
            cancel_response = razorpay_service.cancel_subscription(subscription.subscription_id)
        except razorpay.errors.BadRequestError as e:
            logger.error(f"Error cancelling Razorpay subscription: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Error cancelling subscription in Razorpay."
            )
        subscription.status = cancel_response.get("status", "cancelled")
        end_timestamp = cancel_response.get("ended_at") or cancel_response.get("end_at")
        if end_timestamp:
            subscription.end_date = datetime.fromtimestamp(end_timestamp)
        else:
            # If neither field is present, you may choose to set a default or leave it unchanged.
            subscription.end_date = None

        db.commit()
        db.refresh(subscription)
    else:
        db.query(models.Subscription).filter(
            models.Subscription.subscription_id == request_body.subscription_id,
        ).update({'status':request_body.status})
        db.commit()
    return {"success": True}

@router.get("/payments", response_model=PaymentHistoryResponse)
def list_payments(
    response: Response,
    current_user: models.User = Depends(get_current_user),
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    tz: Optional[str] = None,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1, description="Page number"),
    per_page: int = Query(10, ge=1, le=1000, description="Number of payments per page")
):
    """
    API to list user payments with optional date filtering.
    """
    user_timezone = ZoneInfo(tz) if tz else ZoneInfo("UTC")

    # Fetch payments for the user
    patient_profile = db.query(PatientProfile).filter(PatientProfile.user_id == current_user.id).one_or_none()
    query = db.query(Payment).filter(
        (Payment.appointment.has(Appointment.patient_id == patient_profile.id)) |
        (Payment.subscription.has(Subscription.user_id == current_user.id))
    )

    if start_date:
        query = query.filter(Payment.payment_date >= start_date)
    if end_date:
        query = query.filter(Payment.payment_date <= end_date)

    total_count = query.count()

    payments = (
        query
        .join(Appointment, Payment.appointment_id == Appointment.id, isouter=True)
        .join(Subscription, Payment.subscription_id == Subscription.id, isouter=True)
        .options(
            joinedload(Payment.appointment).joinedload(Appointment.patient),
            joinedload(Payment.appointment).joinedload(Appointment.doctor),
            joinedload(Payment.subscription)
        )
        .order_by(Payment.payment_date.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    payment_data = []
    for payment in payments:
        appointment = payment.appointment
        subscription = payment.subscription
        transaction = payment.wallet_transaction
        if transaction:
            wallet = {'transaction_id': transaction.id, 'transaction_type': transaction.transaction_type, 'amount': transaction.amount}
        else:
            wallet = {}
        if payment.payment_date.tzinfo is None:
            utc_timezone = pytz.utc
            payment_date_utc = utc_timezone.localize(payment.payment_date)
        else:
            payment_date_utc = payment.payment_date.astimezone(timezone.utc)

        payment_date = payment_date_utc.astimezone(user_timezone)
        payment_data.append({
            "id": payment.id,
            "amount": payment.amount,
            "payment_date": payment_date.timestamp(),
            "payment_method": payment.payment_method,
            "payment_status": update_payment_status(payment.payment_status, True if subscription else False),
            "appointment_date": appointment.appointment_date.timestamp() if appointment else None,
            "patient_name": appointment.patient.user.full_name if appointment and appointment.patient else None,
            "doctor_name": appointment.doctor.user.full_name if appointment and appointment.doctor else None,
            "subscription_plan": razorpay_service.retrieve_plan(subscription.plan_id) if subscription else None,
            "wallet": wallet,
            "is_credit": get_credit(payment.payment_status)
        })

    total_pages = (total_count + per_page - 1) // per_page

    return {
        "payments": payment_data,
        "page": page,
        "per_page": per_page,
        "total": total_count,
        "total_pages": total_pages
    }
