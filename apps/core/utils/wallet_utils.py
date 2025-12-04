import uuid
from decimal import Decimal

from marshmallow.fields import Boolean
from sqlalchemy.orm import Session

from apps.core.wallet_models import Wallet, WalletTransaction


def calculate_payable_amount(consultation_fee_total: float, wallet: Wallet):
    consultation_fee_total = float(consultation_fee_total)
    wallet_balance = wallet.balance

    if wallet_balance > consultation_fee_total:
        wallet_balance -= consultation_fee_total
        payable_amount = Decimal('0.0')
    else:
        payable_amount = consultation_fee_total - wallet_balance
        wallet_balance = Decimal('0.0')

    return payable_amount, wallet_balance


def create_wallet_transaction(db: Session, wallet: Wallet, amount: float, transaction_type: str, appointment_id: uuid.UUID = None, payment_id: uuid.UUID = None, is_paid: Boolean = None):
    transaction = WalletTransaction(
        wallet_id=wallet.id,
        payment_id=payment_id,
        appointment_id=appointment_id,
        amount=amount,
        transaction_type=transaction_type,
        is_paid=is_paid
    )

    if is_paid:
        if transaction_type == "Credit":
            wallet.balance += amount
        else:
            wallet.balance -= amount
            if wallet.balance < 0:
                wallet.balance = 0
        db.add(wallet)

    db.add(transaction)

    return transaction

