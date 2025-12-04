from datetime import datetime, time

from sqlalchemy.orm import joinedload
from sqlalchemy import func, or_

from apps.constants import PATIENT_COLUMNS, DEFAULT_COLUMNS
from apps.core.utils.base_utils import update_payment_status, get_credit
from apps.core.utils.datetime_utils import minutes_to_hhmm, convert_to_indian_timezone
from apps.core.wallet_models import Wallet
from apps.models import WalletTransaction, Appointment, PatientProfile, DoctorProfile, Payment, DoctorPayout, User, \
    Subscription
from apps.services.razor_pay import razorpay_service


def get_transactions_query(db, doctor_ids, patient_ids, start_date, end_date, search, status):
    query = db.query(WalletTransaction)

    if doctor_ids and not patient_ids:

        doctor_profiles = db.query(DoctorProfile).filter(DoctorProfile.id.in_(doctor_ids)).all()
        doctor_user_ids = [profile.user_id for profile in doctor_profiles]

        doctor_wallets = db.query(Wallet).filter(Wallet.user_id.in_(doctor_user_ids)).all()
        if doctor_wallets:
            query = query.filter(WalletTransaction.wallet_id.in_([wallet.id for wallet in doctor_wallets]))

    elif patient_ids and not doctor_ids:

        patient_profiles = db.query(PatientProfile).filter(PatientProfile.id.in_(patient_ids)).all()
        patient_user_ids = [profile.user_id for profile in patient_profiles]

        patient_wallet = db.query(Wallet).filter(Wallet.user_id.in_(patient_user_ids)).all()
        if patient_wallet:
            query = query.filter(WalletTransaction.wallet_id.in_(wallet.id for wallet in patient_wallet))

    #If both doctor and patient are present, use Appointment-based join ()
    elif doctor_ids and patient_ids:

        doctor_profiles = db.query(DoctorProfile).filter(DoctorProfile.id.in_(doctor_ids)).all()
        doctor_user_ids = [profile.user_id for profile in doctor_profiles]
        patient_profiles = db.query(PatientProfile).filter(PatientProfile.id.in_(patient_ids)).all()
        doctor_wallets = db.query(Wallet).filter(Wallet.user_id.in_(doctor_user_ids)).all()
        if doctor_wallets:
            query = query.join(
                Appointment, WalletTransaction.appointment_id == Appointment.id, isouter=True
            ).join(
                PatientProfile, Appointment.patient_id == PatientProfile.id, isouter=True
            ).join(
                DoctorProfile, Appointment.doctor_id == DoctorProfile.id, isouter=True
            ).options(
                joinedload(WalletTransaction.appointment).joinedload(Appointment.patient),
                joinedload(WalletTransaction.appointment).joinedload(Appointment.doctor)
            ).filter(
                Appointment.doctor_id.in_(doctor_ids),
                Appointment.patient_id.in_(patient_ids),
                WalletTransaction.wallet_id.in_(wallet.id for wallet in doctor_wallets)
            )

    else:
        query = query.join(
            Appointment, WalletTransaction.appointment_id == Appointment.id, isouter=True
        ).join(
            PatientProfile, Appointment.patient_id == PatientProfile.id, isouter=True
        ).join(
            DoctorProfile, Appointment.doctor_id == DoctorProfile.id, isouter=True
        ).options(
            joinedload(WalletTransaction.appointment).joinedload(Appointment.patient),
            joinedload(WalletTransaction.appointment).joinedload(Appointment.doctor)
        )

    if status == 'pending':
        query = query.filter(
            WalletTransaction.is_paid == False, WalletTransaction.transaction_type == 'Credit')
    elif status == 'paid':
        debit_subquery = (
            db.query(WalletTransaction.appointment_id)
            .filter(WalletTransaction.transaction_type == 'Credit', WalletTransaction.is_paid == None)
            .distinct().scalar_subquery()
        )

        query = query.filter(~WalletTransaction.appointment_id.in_(debit_subquery))
        query = query.filter(WalletTransaction.is_paid == True, WalletTransaction.transaction_type == 'Credit')

    if start_date and end_date:
        query = query.filter(
            func.date(WalletTransaction.transaction_timestamp) >= start_date,
            func.date(WalletTransaction.transaction_timestamp) <= end_date
        )
    if search:
        query = query.join(
            Appointment, WalletTransaction.appointment_id == Appointment.id, isouter=True
        ).join(
            PatientProfile, Appointment.patient_id == PatientProfile.id, isouter=True
        ).join(
            DoctorProfile, Appointment.doctor_id == DoctorProfile.id, isouter=True
        ).filter(
            or_(
                DoctorProfile.user.has(User.full_name.ilike(f"%{search}%")),
                PatientProfile.user.has(User.full_name.ilike(f"%{search}%"))
            )
        )

    if query:
        query = query.order_by(WalletTransaction.transaction_timestamp.desc())

    return query



def get_payments_transactions_query(db, patient_ids, start_date, end_date, search):
    patient_profiles = db.query(PatientProfile).filter(PatientProfile.id.in_(patient_ids)).all()
    patient_user_ids = [profile.user_id for profile in patient_profiles]
    patient_profile_ids = [profile.id for profile in patient_profiles]

    query = db.query(Payment).filter(
        ((Payment.appointment.has(Appointment.patient_id.in_(patient_profile_ids))) |
        (Payment.subscription.has(Subscription.user_id.in_(patient_user_ids))))
    )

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

    )

    if start_date and end_date:
        payments = payments.filter(
            func.date(Payment.payment_date) >= start_date,
            func.date(Payment.payment_date) <= end_date
        )

    if search:
        payments = payments.filter(
            or_(
                DoctorProfile.user.has(User.full_name.ilike(f"%{search}%")),
                PatientProfile.user.has(User.full_name.ilike(f"%{search}%"))
            )
        )
    return payments

def fetch_transaction_data(transactions, patient_columns):
    transaction_data = []
    if not patient_columns:
        for transaction in transactions:
            if transaction.appointment:
                from_time_hhmm = minutes_to_hhmm(transaction.appointment.from_time)
                appointment_start_time = datetime.combine(transaction.appointment.appointment_date,
                                                          time(*map(int, from_time_hhmm.split(":"))))
            else:
                appointment_start_time = None
            if transaction.appointment:

                appointment_start_time = convert_to_indian_timezone(appointment_start_time, transaction.appointment.doctor.user.timezone)
            payment_date = convert_to_indian_timezone(transaction.transaction_timestamp)

            transaction_data.append({
                "id": transaction.id,
                "wallet_id": transaction.wallet_id,
                "consultation_fee": transaction.appointment.consultation_fee if transaction.appointment else "N/A",
                "amount": transaction.amount if not transaction.appointment else transaction.appointment.amount,
                "transaction_type": transaction.transaction_type,
                "transaction_timestamp": payment_date,
                "appointment_date": appointment_start_time if appointment_start_time else None,
                "patient_name": transaction.appointment.patient.user.full_name.capitalize() if transaction.appointment and transaction.appointment.patient else None,
                "doctor_name": transaction.appointment.doctor.user.full_name.capitalize() if transaction.appointment and transaction.appointment.doctor else None,
                "paid_to_doctor": transaction.is_paid,
                "status": transaction.transaction_type
            })
    else:
        for transaction in transactions:
            appointment = transaction.appointment
            subscription = transaction.subscription
            wallet_transc = transaction.wallet_transaction
            if wallet_transc:
                wallet = {'transaction_id': wallet_transc.id, 'transaction_type': wallet_transc.transaction_type,
                          'amount': wallet_transc.amount}
            else:
                wallet = {}

            if transaction.appointment:
                from_time_hhmm = minutes_to_hhmm(transaction.appointment.from_time)
                appointment_start_time = datetime.combine(transaction.appointment.appointment_date,
                                                          time(*map(int, from_time_hhmm.split(":"))))
            else:
                appointment_start_time = None
            if transaction.appointment:
                appointment_start_time = convert_to_indian_timezone(appointment_start_time, transaction.appointment.patient.user.timezone)
            payment_date = convert_to_indian_timezone(transaction.payment_date)
            transaction_data.append({
                "amount": transaction.amount if transaction.amount > 0 else wallet.get('amount') or 0,
                "payment_date": payment_date,
                "payment_method": transaction.payment_method.capitalize(),
                "payment_status": transaction.payment_status.capitalize(),
                "appointment_date": appointment_start_time if appointment_start_time else None,
                "patient_name": appointment.patient.user.full_name.capitalize() if appointment and appointment.patient else subscription.user.full_name.capitalize(),
                "doctor_name": appointment.doctor.user.full_name.capitalize() if appointment and appointment.doctor else None,
                "subscription_plan": razorpay_service.retrieve_plan(subscription.plan_id) if subscription else None,
                "wallet": wallet,
                "is_credit": get_credit(transaction.payment_status)
            })

    return transaction_data


def excel_transaction_data(transactions, patient_columns):
    transaction_data = []
    if not patient_columns:
        for transaction in transactions:
            if transaction.appointment:
                from_time_hhmm = minutes_to_hhmm(transaction.appointment.from_time)
                appointment_start_time = datetime.combine(transaction.appointment.appointment_date,
                                                          time(*map(int, from_time_hhmm.split(":"))))
            else:
                appointment_start_time = None

            if transaction.transaction_type == 'Credit':
                paid_to_doctor = "Paid" if transaction.is_paid else "Refunded" if transaction.is_paid == None else "Pending"
            else:
                paid_to_doctor = "N/A"
            if transaction.appointment:

                appointment_start_time = convert_to_indian_timezone(appointment_start_time, transaction.appointment.doctor.user.timezone)
            payment_date = convert_to_indian_timezone(transaction.transaction_timestamp)
            transaction_data.append({
                "Payment Date": payment_date if payment_date else None,
                "Appointment Date": appointment_start_time if appointment_start_time else None,
                "Doctor Name": transaction.appointment.doctor.user.full_name.capitalize() if transaction.appointment and transaction.appointment.doctor else None,
                "Patient Name": transaction.appointment.patient.user.full_name.capitalize() if transaction.appointment and transaction.appointment.patient else None,
                "Consultation Fee": transaction.appointment.consultation_fee if transaction.appointment else "N/A",
                "Total Amount": transaction.amount if not transaction.appointment else transaction.appointment.amount,
                "Paid To Doctor": paid_to_doctor

            })
    else:
        for transaction in transactions:
            appointment = transaction.appointment
            subscription = transaction.subscription
            wallet_transc = transaction.wallet_transaction
            if wallet_transc:
                wallet = {'transaction_id': wallet_transc.id, 'transaction_type': wallet_transc.transaction_type,
                          'amount': wallet_transc.amount}
            else:
                wallet = {}

            if transaction.appointment:
                from_time_hhmm = minutes_to_hhmm(transaction.appointment.from_time)
                appointment_start_time = datetime.combine(transaction.appointment.appointment_date,
                                                          time(*map(int, from_time_hhmm.split(":"))))
            else:
                appointment_start_time = None
            if transaction.appointment:
                appointment_start_time = convert_to_indian_timezone(appointment_start_time, transaction.appointment.patient.user.timezone)
            payment_date = convert_to_indian_timezone(transaction.payment_date)
            subscription = razorpay_service.retrieve_plan(subscription.plan_id) if subscription else None
            transaction_data.append({
                "Payment Date": payment_date if payment_date else "N/A",
                "Appointment Date": appointment_start_time if appointment_start_time else "N/A",
                "Doctor Name": appointment.doctor.user.full_name.capitalize() if appointment and appointment.doctor else "N/A",
                "Patient Name": appointment.patient.user.full_name.capitalize() if appointment and appointment.patient else transaction.subscription.user.full_name.capitalize() if transaction.subscription else "N/A",
                "Plan Name": subscription.get('item', {}).get('name', "N/A") if subscription else "N/A",
                "Amount": transaction.amount if transaction.amount > 0 else wallet.get('amount') or 0,
                "Payment Method": transaction.payment_method.capitalize(),
                "Wallet Amount": wallet.get('amount') if wallet else 0,
                "Status": "Debit" if get_credit(transaction.payment_status) else "Refunded"
            })

    return transaction_data

def calculate_doctor_totals(db, doctor_ids, patient_ids, start_date=None, end_date=None, search=None, status=None):
    doctor_profiles = db.query(DoctorProfile).filter(DoctorProfile.id.in_(doctor_ids)).all()
    doctor_user_ids = [profile.user_id for profile in doctor_profiles]
    doctor_profile_ids = [profile.id for profile in doctor_profiles]

    doctor_wallets = db.query(Wallet).filter(Wallet.user_id.in_(doctor_user_ids)).all()
    total_payments = 0
    total_paid = 0
    total_earnings = 0
    total_consultation_fee = 0
    if doctor_wallets:
        doctor_wallet_ids = [wallet.id for wallet in doctor_wallets]

        # Doctor transactions with Debit status
        debited_appointments_query = (
            db.query(WalletTransaction.appointment_id)
            .filter(
                WalletTransaction.wallet_id.in_(wallet.id for wallet in doctor_wallets),
                WalletTransaction.transaction_type == "Debit"
            )
        )
        status_appointments_query = None
        if status:
            status_appointments_query = (
                db.query(WalletTransaction.appointment_id)
                .filter(
                    WalletTransaction.wallet_id.in_(doctor_wallet_ids),
                    WalletTransaction.transaction_type == "Credit",
                    WalletTransaction.is_paid == (False if status == 'pending' else True)
                )
            )

        total_payments_query = (
            db.query(func.sum(Payment.amount))
            .filter(
                Payment.payment_status.in_(["pending", "completed"]),
                ~Payment.appointment_id.in_(debited_appointments_query)
            )
        )

        if status_appointments_query is not None:
            total_payments_query = total_payments_query.filter(
                Payment.appointment_id.in_(status_appointments_query)
            )


        # query to fetch the appointment ids and then retireve the consultation fee total
        payments = (
            db.query(Payment)
            .filter(
                Payment.payment_status.in_(["pending", "completed"]),
                ~Payment.appointment_id.in_(debited_appointments_query)
            )
        ).all()

        if status == 'paid':
            total_consultation_fee = 0
        else:
            appointment_ids = [p.appointment_id for p in payments if p.appointment_id]
            if appointment_ids:

                credit_tx_appointments = (
                    db.query(WalletTransaction.appointment_id)
                    .filter(
                        WalletTransaction.transaction_type == "Credit",
                        WalletTransaction.is_paid == False,
                        ~WalletTransaction.is_paid == None,
                        WalletTransaction.wallet_id.in_(wallet.id for wallet in doctor_wallets),
                        WalletTransaction.appointment_id.in_(appointment_ids)
                    )
                    .all()
                )
                credit_appointment_ids = [tx.appointment_id for tx in credit_tx_appointments]
                if doctor_ids and not patient_ids:
                    consultation_fee_sum = db.query(func.sum(Appointment.consultation_fee)).filter(
                        Appointment.id.in_(credit_appointment_ids), Appointment.doctor_id.in_(doctor_profile_ids)
                    ).scalar() or 0
                else:
                    consultation_fee_sum = db.query(func.sum(Appointment.consultation_fee)).filter(
                        Appointment.id.in_(credit_appointment_ids), Appointment.doctor_id.in_(doctor_profile_ids), Appointment.patient_id.in_(patient_ids)
                    ).scalar() or 0
                total_consultation_fee += consultation_fee_sum

        if doctor_ids and not patient_ids:
            total_payments_query = total_payments_query.filter(
                Payment.appointment.has(Appointment.doctor_id.in_(doctor_profile_ids))
            )
        else:
            total_payments_query = total_payments_query.filter(
                Payment.appointment.has(Appointment.doctor_id.in_(doctor_profile_ids)),
                Payment.appointment.has(Appointment.patient_id.in_(patient_ids))

            )

        if start_date and end_date:
            total_payments_query = total_payments_query.filter(
                func.date(Payment.payment_date) >= start_date,
                func.date(Payment.payment_date) <= end_date
            )

        if search:
            total_payments_query = total_payments_query.filter(
                or_(
                    DoctorProfile.user.has(User.full_name.ilike(f"%{search}%")),
                    PatientProfile.user.has(User.full_name.ilike(f"%{search}%"))
                )
            )

        total_payments = total_payments_query.scalar() or 0

        if doctor_ids and patient_ids:
            total_paid_query = db.query(func.sum(WalletTransaction.amount)).join(Appointment).filter(
                WalletTransaction.wallet_id.in_(doctor_wallet_ids),
                WalletTransaction.transaction_type == 'Credit',
                WalletTransaction.is_paid == True,
                Appointment.id == WalletTransaction.appointment_id,
                Appointment.patient_id.in_(patient_ids),
                Appointment.doctor_id.in_(doctor_profile_ids)
            )

            if start_date and end_date:
                total_paid_query = total_paid_query.filter(
                    func.date(WalletTransaction.transaction_timestamp) >= start_date,
                    func.date(WalletTransaction.transaction_timestamp) <= end_date
                )

            total_paid = total_paid_query.scalar() or 0
        else:
            total_paid_query = db.query(func.sum(DoctorPayout.amount)).filter(
                DoctorPayout.doctor_id.in_(doctor_profile_ids)
            )

            if start_date and end_date:
                total_paid_query = total_paid_query.filter(
                    func.date(DoctorPayout.payout_date) >= start_date,
                    func.date(DoctorPayout.payout_date) <= end_date
                )

            total_paid = total_paid_query.scalar() or 0

        total_earnings = total_payments - total_paid

    return {
        "total_payments": total_payments,
        "total_paid": total_paid,
        "total_earnings": total_earnings,
        "total_consultation_fee": total_consultation_fee
    }


def calculate_overall_totals(db, start_date=None, end_date=None, search=None, status=None):
    doctors = db.query(DoctorProfile).join(DoctorProfile.user).filter(DoctorProfile.is_verified == True, User.is_active == True).all()

    total_payments = 0
    total_paid = 0
    total_earnings = 0
    total_consultation_fee = 0
    for doctor_profile in doctors:
        doctor_wallet = db.query(Wallet).filter(Wallet.user_id == doctor_profile.user_id).first()

        if doctor_wallet:
            debited_appointments_query = (
                db.query(WalletTransaction.appointment_id)
                .filter(
                    WalletTransaction.wallet_id == doctor_wallet.id,
                    WalletTransaction.transaction_type == "Debit"
                )
            )


            total_payments_query = (
                db.query(func.sum(Payment.amount))
                .filter(
                    Payment.payment_status.in_(["pending", "completed"]),
                    ~Payment.appointment_id.in_(debited_appointments_query)
                )
            )



            payments = (
                db.query(Payment)
                .filter(
                    Payment.payment_status == "completed",
                    ~Payment.appointment_id.in_(debited_appointments_query)
                )
            ).all()

            if doctor_profile.id:
                total_payments_query = total_payments_query.filter(
                    Payment.appointment.has(Appointment.doctor_id == doctor_profile.id)
                )

            if start_date and end_date:
                total_payments_query = total_payments_query.filter(
                    func.date(Payment.payment_date) >= start_date,
                    func.date(Payment.payment_date) <= end_date
                )

            if search:
                total_payments_query = total_payments_query.filter(
                    or_(
                        doctor_profile.user.has(User.full_name.ilike(f"%{search}%")),
                        PatientProfile.user.has(User.full_name.ilike(f"%{search}%"))
                    )
                )

            total_payments += total_payments_query.scalar() or 0
            if status == 'paid':
                total_consultation_fee = 0
            else:
                appointment_ids = [p.appointment_id for p in payments if p.appointment_id]
                if appointment_ids:
                    credit_tx_appointments = (
                        db.query(WalletTransaction.appointment_id)
                        .filter(
                            WalletTransaction.transaction_type == "Credit",
                            WalletTransaction.is_paid == False,
                            WalletTransaction.wallet_id == doctor_wallet.id,
                        )
                        .all()
                    )
                    credit_appointment_ids = [tx.appointment_id for tx in credit_tx_appointments]
                    consultation_fee_sum = db.query(func.sum(Appointment.consultation_fee)).filter(
                        Appointment.id.in_(credit_appointment_ids), Appointment.doctor_id == doctor_profile.id
                    ).scalar() or 0
                    total_consultation_fee += consultation_fee_sum

            total_paid_query = db.query(func.sum(DoctorPayout.amount)).filter(
                DoctorPayout.doctor_id == doctor_profile.id)

            if start_date and end_date:
                total_paid_query = total_paid_query.filter(
                    func.date(DoctorPayout.payout_date) >= start_date,
                    func.date(DoctorPayout.payout_date) <= end_date
                )

            total_paid += total_paid_query.scalar() or 0



            total_earnings = total_payments - total_paid

    return {
        "total_payments": total_payments,
        "total_paid": total_paid,
        "total_earnings": total_earnings,
        "total_consultation_fee": total_consultation_fee
    }

def calculate_patient_totals(db, patient_ids, start_date=None, end_date=None, search=None):
    patient_profiles = db.query(PatientProfile).filter(PatientProfile.id.in_(patient_ids)).all()
    patient_user_ids = [profile.user_id for profile in patient_profiles]
    patient_profile_ids = [profile.id for profile in patient_profiles]
    patient_wallets = db.query(Wallet).filter(Wallet.user_id.in_(patient_user_ids)).all()

    total_payments_amount = 0
    total_wallet_used = 0
    if patient_wallets:
        # subquery to filter out refunded appointments
        refunded_appointment_ids = db.query(Payment.appointment_id).filter(
            Payment.appointment.has(Appointment.patient_id.in_(patient_profile_ids)),
            Payment.payment_status == "refund_completed"
        ).distinct().scalar_subquery()

        payment_query = db.query(
            Payment.id,
            func.sum(Payment.amount).label("total_payments_amount")
        ).filter(
            (
                    (Payment.appointment.has(Appointment.patient_id.in_(patient_profile_ids))) |
                    (Payment.subscription.has(Subscription.user_id.in_(patient_user_ids)))
            ) &
            Payment.payment_status.in_(["completed"]),
            or_(
                Payment.subscription_id.isnot(None),
                ~Payment.appointment_id.in_(refunded_appointment_ids)
            )
        )

        if start_date and end_date:
            payment_query = payment_query.filter(
                func.date(Payment.payment_date) >= start_date,
                func.date(Payment.payment_date) <= end_date
            )

        if search:
            payment_query = payment_query.filter(
                or_(
                    or_(
                        DoctorProfile.user.has(User.full_name.ilike(f"%{search}%")),
                        PatientProfile.user.has(User.full_name.ilike(f"%{search}%"))
                    )
                )
            )

        payments = payment_query.group_by(Payment.id).all()
        payment_ids = [p.id for p in payments]
        total_payments_amount = sum(p.total_payments_amount for p in payments) if payments else 0

        if patient_wallets:
            wallet_used_query = db.query(func.sum(WalletTransaction.amount)).filter(
                WalletTransaction.transaction_type == 'Debit',
                WalletTransaction.wallet_id.in_(wallet.id for wallet in patient_wallets),
                WalletTransaction.payment_id.in_(payment_ids)
            )

            total_wallet_used = wallet_used_query.scalar() or 0
        else:
            total_wallet_used = 0


    return {
        "total_payments_amount": total_payments_amount,
        "total_wallet_used": total_wallet_used,
    }


def check_for_unpaid_dues(db, doctor_ids):
    now = datetime.now()

    doctor_profiles = db.query(DoctorProfile).filter(DoctorProfile.id.in_(doctor_ids)).all()
    doctor_user_ids = [profile.user_id for profile in doctor_profiles]
    doctor_profile_ids = [profile.id for profile in doctor_profiles]

    doctor_wallets = db.query(Wallet).filter(Wallet.user_id.in_(doctor_user_ids)).all()
    if doctor_wallets:
        query = (
            db.query(WalletTransaction)
            .filter(
                WalletTransaction.wallet_id.in_(wallet.id for wallet in doctor_wallets),
                WalletTransaction.is_paid == False,
                WalletTransaction.transaction_type == 'Credit'
            )
            .order_by(WalletTransaction.transaction_timestamp.asc())
            .all()
        )
        for transaction in query:
            transaction_date = transaction.transaction_timestamp
            if (
                    transaction_date.year < now.year
                    or (transaction_date.year == now.year and transaction_date.month < now.month)
            ):
                return True

    return False

def get_columns(patient_id):
    if patient_id:
        return PATIENT_COLUMNS
    return DEFAULT_COLUMNS