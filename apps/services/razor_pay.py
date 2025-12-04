import logging

import razorpay
from sqlalchemy.orm import Session

from apps.config import settings

logger = logging.getLogger(__name__)

class RazorPayService:

    def __init__(self):
        self.client = razorpay.Client(auth=(settings.razorpay_key_id, settings.razorpay_key_secret))

    def refund_payment(self, payment_id: str, refund_amount: int):
        try:
            refund = self.client.payment.refund(payment_id, {"amount": refund_amount})
            logger.info(f"Refund initiated for {payment_id}: {refund_amount}")
            return refund
        except Exception as e:
            logger.error(f"Error refunding payment: {e}")
            return None

    def verify_webhook_signature(self, payload: bytes, received_signature: str):
        webhook_secret = settings.razorpay_webhooks_secret
        self.client.utility.verify_webhook_signature(payload.decode("utf-8"), received_signature, webhook_secret)
        return True

    def create_subscription(self, plan_id: str, notes: dict):
            subscription = self.client.subscription.create({
                "plan_id": plan_id,
                "customer_notify": 1,
                "total_count": 12,
                "quantity": "1",
                "notes": notes
            })
            return subscription

    def retrieve_subscription(self, subscription_id: str):
        subscription = self.client.subscription.fetch(subscription_id)
        return subscription

    def cancel_subscription(self, razorpay_subscription_id: str):
        subscription = self.client.subscription.cancel(razorpay_subscription_id,
                                                              {"cancel_at_cycle_end": 0})
        return subscription

    def handle_subscription_webhook(self, payload: dict):
        try:
            event = self.client.webhook.parse(payload, self.client.utility.webhook_secret)
            if event["event"]["payload"]["payment"]["entity"]["status"] == "cancelled":
                subscription_id = event["event"]["payload"]["subscription"]["entity"]["id"]
                subscription = self.cancel_subscription(subscription_id)
                if subscription:
                    logger.info(f"Subscription {subscription_id} cancelled")
                else:
                    logger.error(f"Error cancelling subscription {subscription_id}")
        except Exception as e:
            logger.error(f"Error handling subscription webhook: {e}")
            return False
        return True

    def create_order(self, amount: int, receipt_id: str, notes: dict):
        try:
            order = self.client.order.create(
                {
                    "amount": amount,
                    "currency": "INR",
                    "receipt": receipt_id,
                    "notes": notes
                }
            )
            return order
        except Exception as e:
            logger.error(f"Error creating order: {e}")
            return None

    def retrieve_order(self, order_id: str):
        try:
            order = self.client.order.fetch(order_id)
            return order
        except Exception as e:
            logger.error(f"Error retrieving order: {e}")
            return None

    def get_all_plans(self):
        try:
            plans = self.client.plan.all()
            return plans
        except Exception as e:
            logger.error(f"Error fetching plans: {e}")
            return {}

    def get_invoices(self, options:dict):
        try:
            invoices = self.client.invoice.all(options)
            return invoices
        except Exception as e:
            logger.error(f"Error fetching invoices: {e}")
            return None

    def retrieve_invoice(self, invoice_id: str):
        try:
            invoice = self.client.invoice.fetch(invoice_id)
            return invoice
        except Exception as e:
            logger.error(f"Error fetching invoice: {e}")
            return None

    def retrieve_plan(self, plan_id: str):
        try:
            plan = self.client.plan.fetch(plan_id)
            return plan
        except Exception as e:
            logger.error(f"Error fetching plan: {e}")
            return None

    def update_subscription(self, subscription_id, options={}):
        try:
            subscription = self.client.subscription.edit(subscription_id, options)
            return subscription, None
        except Exception as e:
            logger.error(f"Error updating subscription: {e}")
            return None, e

razorpay_service = RazorPayService()