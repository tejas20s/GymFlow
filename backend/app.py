import os
import csv
import io
import secrets
import socket
import httpx
import hmac
import hashlib
import base64
import smtplib
from email.message import EmailMessage
from html import escape
from urllib.parse import urlencode
from datetime import date, datetime, timedelta
from typing import Literal, Optional

from fastapi import FastAPI, Depends, HTTPException, Header, Query
from fastapi.middleware.cors import CORSMiddleware as CORS
from fastapi.responses import StreamingResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, Integer, String, Float, Date, DateTime, Boolean, Text, ForeignKey, select, func, and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from jose import jwt, JWTError
from passlib.context import CryptContext
import qrcode
from dotenv import load_dotenv
from sqlalchemy import inspect

load_dotenv(".env")
load_dotenv("../.env")

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./gymflow.db")
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()
pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
JWT_SECRET = os.getenv("JWT_SECRET", "").strip()
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
SUPER_ADMIN_EMAIL = os.getenv("SUPER_ADMIN_EMAIL", "").strip().lower()
SUPER_ADMIN_PASSWORD = os.getenv("SUPER_ADMIN_PASSWORD", "")
DEMO_OWNER_EMAIL = os.getenv("DEMO_OWNER_EMAIL", "").strip().lower()
DEMO_OWNER_PASSWORD = os.getenv("DEMO_OWNER_PASSWORD", "")
DEMO_RECEPTIONIST_EMAIL = os.getenv("DEMO_RECEPTIONIST_EMAIL", "").strip().lower()
DEMO_RECEPTIONIST_PASSWORD = os.getenv("DEMO_RECEPTIONIST_PASSWORD", "")
ENABLE_DEMO_DATA = os.getenv("ENABLE_DEMO_DATA", "false").lower() == "true"
CORS_ORIGINS = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173").split(",") if origin.strip()]
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "").strip()
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "").strip()
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "GymFlow").strip()
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
SMTP_USE_SSL = os.getenv("SMTP_USE_SSL", "false").lower() == "true"
WHATSAPP_RECEIPT_TEMPLATE_NAME = os.getenv("WHATSAPP_RECEIPT_TEMPLATE_NAME", "").strip()
WHATSAPP_RECEIPT_TEMPLATE_LANGUAGE = os.getenv("WHATSAPP_RECEIPT_TEMPLATE_LANGUAGE", "en").strip()
WHATSAPP_RECEIPT_TEMPLATE_PARAMETERS = os.getenv("WHATSAPP_RECEIPT_TEMPLATE_PARAMETERS", "name,amount,receipt").split(",")
WHATSAPP_RECEIPT_TEMPLATE_PARAMETERS = [parameter.strip() for parameter in WHATSAPP_RECEIPT_TEMPLATE_PARAMETERS if parameter.strip()]


class Gym(Base):
    __tablename__ = "gyms"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    address = Column(String, default="")
    phone = Column(String, default="")
    logo = Column(String, default="")
    registration_token = Column(String, unique=True, default=lambda: secrets.token_urlsafe(10))
    demo = Column(Boolean, default=False)
    whatsapp_mode = Column(String, default="simulation")
    upi_id = Column(String, default="")
    account_status = Column(String, default="active", nullable=False)
    subscription_plan = Column(String, default="starter", nullable=False)
    subscription_status = Column(String, default="trial", nullable=False)
    subscription_end_date = Column(Date, nullable=True)


class Staff(Base):
    __tablename__ = "staff"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=False)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, default="receptionist")
    active = Column(Boolean, default=True)
    must_change_password = Column(Boolean, default=False, nullable=False)
    token_version = Column(Integer, default=0, nullable=False)


class Plan(Base):
    __tablename__ = "plans"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=False)
    name = Column(String, nullable=False)
    duration_days = Column(Integer, nullable=False)
    price = Column(Float, nullable=False)
    description = Column(Text, default="")
    active = Column(Boolean, default=True)


class Member(Base):
    __tablename__ = "members"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=False)
    name = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    email = Column(String, default="")
    consent_whatsapp = Column(Boolean, default=False)
    status = Column(String, default="pending")
    archived = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    password_hash = Column(String, nullable=True)
    must_change_password = Column(Boolean, default=False, nullable=False)
    token_version = Column(Integer, default=0, nullable=False)


class PTPlan(Base):
    __tablename__ = "pt_plans"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=False)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False)
    trainer_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    name = Column(String, nullable=False)
    total_sessions = Column(Integer, nullable=False)
    completed_sessions = Column(Integer, default=0, nullable=False)
    start_date = Column(Date, nullable=False)
    expiry_date = Column(Date, nullable=False)
    amount = Column(Float, nullable=False)
    status = Column(String, default="active", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class PTSession(Base):
    __tablename__ = "pt_sessions"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=False)
    pt_plan_id = Column(Integer, ForeignKey("pt_plans.id"), nullable=False)
    trainer_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    session_date = Column(Date, nullable=False)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class Membership(Base):
    __tablename__ = "memberships"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=False)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False)
    plan_id = Column(Integer, ForeignKey("plans.id"), nullable=False)
    start_date = Column(Date, nullable=False)
    expiry_date = Column(Date, nullable=False)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=False)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False)
    membership_id = Column(Integer, ForeignKey("memberships.id"), nullable=True)
    total_amount = Column(Float, nullable=False)
    amount_received = Column(Float, nullable=False)
    payment_date = Column(Date, nullable=False)
    method = Column(String, nullable=False)
    reference = Column(String, default="")
    status = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class Reminder(Base):
    __tablename__ = "reminders"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=False)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False)
    template_name = Column(String, nullable=False)
    channel = Column(String, default="whatsapp")
    mode = Column(String, default="simulation")
    status = Column(String, nullable=False)
    sent_at = Column(DateTime, default=datetime.utcnow)


class OTPChallenge(Base):
    __tablename__ = "otp_challenges"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=False)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False)
    purpose = Column(String, nullable=False)
    code_hash = Column(String, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    attempt_count = Column(Integer, default=0, nullable=False)
    used = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class StaffOTPChallenge(Base):
    __tablename__ = "staff_otp_challenges"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=False)
    staff_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    purpose = Column(String, nullable=False)
    code_hash = Column(String, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    attempt_count = Column(Integer, default=0, nullable=False)
    used = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    gym_id = Column(Integer, ForeignKey("gyms.id"), nullable=True)
    actor_type = Column(String, nullable=False)
    actor_id = Column(String, nullable=False)
    action = Column(String, nullable=False)
    target_type = Column(String, nullable=False)
    target_id = Column(String, nullable=False)
    details = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id = Column(Integer, primary_key=True)
    key = Column(String, nullable=False)
    successful = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


Base.metadata.create_all(engine)


def ensure_gym_columns():
    inspector = inspect(engine)
    if "gyms" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("gyms")}
    additions = {
        "upi_id": "VARCHAR DEFAULT ''",
        "account_status": "VARCHAR DEFAULT 'active' NOT NULL",
        "subscription_plan": "VARCHAR DEFAULT 'starter' NOT NULL",
        "subscription_status": "VARCHAR DEFAULT 'trial' NOT NULL",
        "subscription_end_date": "DATE",
    }
    with engine.begin() as connection:
        for name, definition in additions.items():
            if name not in columns:
                connection.exec_driver_sql(f"ALTER TABLE gyms ADD COLUMN {name} {definition}")


ensure_gym_columns()


def ensure_staff_columns():
    inspector = inspect(engine)
    if "staff" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("staff")}
    if "must_change_password" not in columns:
        with engine.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE staff ADD COLUMN must_change_password BOOLEAN DEFAULT FALSE NOT NULL")


ensure_staff_columns()


def ensure_security_columns():
    inspector = inspect(engine)
    additions = {
        "staff": {"token_version": "INTEGER DEFAULT 0 NOT NULL"},
        "members": {"token_version": "INTEGER DEFAULT 0 NOT NULL"},
    }
    with engine.begin() as connection:
        for table, columns_to_add in additions.items():
            if table not in inspector.get_table_names():
                continue
            existing = {column["name"] for column in inspector.get_columns(table)}
            for name, definition in columns_to_add.items():
                if name not in existing:
                    connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


ensure_security_columns()


def ensure_member_columns():
    inspector = inspect(engine)
    if "members" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("members")}
    additions = {
        "password_hash": "VARCHAR",
        "must_change_password": "BOOLEAN DEFAULT FALSE NOT NULL",
    }
    with engine.begin() as connection:
        for name, definition in additions.items():
            if name not in columns:
                connection.exec_driver_sql(f"ALTER TABLE members ADD COLUMN {name} {definition}")


ensure_member_columns()


def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def hash_password(value: str):
    return pwd_context.hash(value)


def record_audit(session: Session, gym_id: Optional[int], actor_type: str, actor_id: str, action: str, target_type: str, target_id: str, details: str = ""):
    session.add(AuditLog(
        gym_id=gym_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    ))


def check_login_rate_limit(session: Session, key: str, limit: int = 10):
    cutoff = datetime.utcnow() - timedelta(minutes=15)
    attempts = session.execute(
        select(func.count(LoginAttempt.id)).where(
            LoginAttempt.key == key,
            LoginAttempt.created_at >= cutoff,
            LoginAttempt.successful == False,
        )
    ).scalar_one()
    if attempts >= limit:
        raise HTTPException(429, "Too many login attempts. Try again later.")


def check_otp_request_rate_limit(session: Session, key: str, limit: int = 3):
    cutoff = datetime.utcnow() - timedelta(minutes=15)
    attempts = session.execute(
        select(func.count(LoginAttempt.id)).where(
            LoginAttempt.key == key,
            LoginAttempt.created_at >= cutoff,
        )
    ).scalar_one()
    if attempts >= limit:
        raise HTTPException(429, "Too many verification requests. Try again later.")
    session.add(LoginAttempt(key=key, successful=False))
    session.commit()


def otp_request_key(purpose: str, *values: str):
    normalized = ":".join(value.strip().lower() for value in values)
    digest = hashlib.sha256(normalized.encode()).hexdigest()
    return f"otp:{purpose}:{digest}"


def otp_code_hash(code: str):
    return hashlib.sha256(code.encode()).hexdigest()


def send_otp_email(owner_name: str, email: str, code: str, purpose: str):
    if not smtp_configured():
        return False
    message = EmailMessage()
    message["Subject"] = f"GymFlow verification code - {purpose}"
    message["From"] = f"{SMTP_FROM_NAME} <{SMTP_FROM_EMAIL}>"
    message["To"] = email
    message.set_content(
        f"""Hello {owner_name},

Your GymFlow verification code is: {code}

This code expires in 10 minutes and can only be used once.

Do not share this code.
"""
    )
    try:
        server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20) if SMTP_USE_SSL else smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20)
        with server:
            if SMTP_USE_TLS and not SMTP_USE_SSL:
                server.starttls()
            if SMTP_USERNAME:
                server.login(SMTP_USERNAME, SMTP_PASSWORD)
            server.send_message(message)
        return True
    except (smtplib.SMTPException, OSError):
        return False


def smtp_configured():
    return bool(SMTP_HOST and SMTP_USERNAME and SMTP_PASSWORD and SMTP_FROM_EMAIL)


def send_gym_owner_welcome_email(owner_name: str, owner_email: str, gym_name: str, temporary_password: str):
    if not smtp_configured():
        return {"sent": False, "reason": "smtp_not_configured"}
    login_url = os.getenv("PUBLIC_FRONTEND_URL", "http://127.0.0.1:5173").rstrip("/") + "/login"
    safe_name = escape(owner_name)
    safe_gym = escape(gym_name)
    safe_email = escape(owner_email)
    safe_login_url = escape(login_url)
    message = EmailMessage()
    message["Subject"] = f"Welcome to GymFlow - {gym_name}"
    message["From"] = f"{SMTP_FROM_NAME} <{SMTP_FROM_EMAIL}>"
    message["To"] = owner_email
    message.set_content(
        f"""Hello {owner_name},

Your GymFlow account for {gym_name} has been created.

Login email: {owner_email}
Temporary password: {temporary_password}
Login: {login_url}

For security, sign in and change this temporary password immediately.

Regards,
GymFlow
"""
    )
    message.add_alternative(
        f"""<!doctype html>
<html><body>
<p>Hello {safe_name},</p>
<p>Your GymFlow account for <strong>{safe_gym}</strong> has been created.</p>
<p><strong>Login email:</strong> {safe_email}<br>
<strong>Temporary password:</strong> {escape(temporary_password)}<br>
<strong>Login:</strong> <a href="{safe_login_url}">{safe_login_url}</a></p>
<p>For security, sign in and change this temporary password immediately.</p>
<p>Regards,<br>GymFlow</p>
</body></html>
""",
        subtype="html",
    )
    try:
        if SMTP_USE_SSL:
            server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20)
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20)
        with server:
            if SMTP_USE_TLS and not SMTP_USE_SSL:
                server.starttls()
            if SMTP_USERNAME:
                server.login(SMTP_USERNAME, SMTP_PASSWORD)
            server.send_message(message)
        return {"sent": True}
    except (smtplib.SMTPException, OSError) as exc:
        return {"sent": False, "reason": f"email_delivery_failed: {type(exc).__name__}"}


def send_payment_receipt_email(session: Session, gym_id: int, member: Member, payment: Payment):
    if not member.email or not member.email.strip():
        return {"sent": False, "reason": "member_email_missing"}
    if not smtp_configured():
        return {"sent": False, "reason": "smtp_not_configured"}
    gym = session.execute(select(Gym).where(Gym.id == gym_id)).scalar_one_or_none()
    gym_name = gym.name if gym else "GymFlow"
    receipt_number = f"#RC-{payment.id:06d}"
    login_url = os.getenv("PUBLIC_FRONTEND_URL", "http://127.0.0.1:5173").rstrip("/")
    safe_name = escape(member.name)
    safe_gym = escape(gym_name)
    safe_receipt = escape(receipt_number)
    safe_email = escape(member.email)
    safe_login_url = escape(login_url)
    subject = f"{receipt_number} - Payment receipt from {gym_name}"
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"{SMTP_FROM_NAME} <{SMTP_FROM_EMAIL}>"
    message["To"] = member.email
    message.set_content(
        f"""Hello {member.name},

We received your payment.

Receipt: {receipt_number}
Gym: {gym_name}
Payment date: {payment.payment_date.isoformat()}
Amount paid: INR {payment.amount_received:g}
Payment method: {payment.method}
Reference: {payment.reference or "-"}
Balance remaining: INR {max(0, payment.total_amount - payment.amount_received):g}

Thank you,
{gym_name}

GymFlow login: {login_url}
"""
    )
    message.add_alternative(
        f"""<!doctype html>
<html><body style="font-family:Arial,sans-serif;color:#242124">
<div style="max-width:600px;margin:auto;padding:24px;border:1px solid #e9e4df;border-radius:12px">
<h1 style="color:#711D35;margin:0 0 8px">{safe_gym}</h1>
<p>Payment receipt</p>
<table style="width:100%;border-collapse:collapse">
<tr><td style="padding:8px;border-bottom:1px solid #eee">Receipt</td><td style="padding:8px;border-bottom:1px solid #eee"><strong>{safe_receipt}</strong></td></tr>
<tr><td style="padding:8px;border-bottom:1px solid #eee">Member</td><td style="padding:8px;border-bottom:1px solid #eee">{safe_name}</td></tr>
<tr><td style="padding:8px;border-bottom:1px solid #eee">Member email</td><td style="padding:8px;border-bottom:1px solid #eee">{safe_email}</td></tr>
<tr><td style="padding:8px;border-bottom:1px solid #eee">Date</td><td style="padding:8px;border-bottom:1px solid #eee">{payment.payment_date.isoformat()}</td></tr>
<tr><td style="padding:8px;border-bottom:1px solid #eee">Amount paid</td><td style="padding:8px;border-bottom:1px solid #eee"><strong>INR {payment.amount_received:g}</strong></td></tr>
<tr><td style="padding:8px;border-bottom:1px solid #eee">Payment method</td><td style="padding:8px;border-bottom:1px solid #eee">{escape(payment.method)}</td></tr>
<tr><td style="padding:8px;border-bottom:1px solid #eee">Reference</td><td style="padding:8px;border-bottom:1px solid #eee">{escape(payment.reference or "-")}</td></tr>
<tr><td style="padding:8px">Balance remaining</td><td style="padding:8px"><strong>INR {max(0, payment.total_amount - payment.amount_received):g}</strong></td></tr>
</table>
<p style="margin-top:20px">Thank you for your payment.</p>
<p><a href="{safe_login_url}">Open GymFlow</a></p>
</div></body></html>
""",
        subtype="html",
    )
    try:
        if SMTP_USE_SSL:
            server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20)
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20)
        with server:
            if SMTP_USE_TLS and not SMTP_USE_SSL:
                server.starttls()
            if SMTP_USERNAME:
                server.login(SMTP_USERNAME, SMTP_PASSWORD)
            server.send_message(message)
        return {"sent": True}
    except (smtplib.SMTPException, OSError) as exc:
        return {"sent": False, "reason": f"email_delivery_failed: {type(exc).__name__}"}


def create_token(staff_id: int, gym_id: int, role: str, token_version: int = 0):
    return jwt.encode({"sub": str(staff_id), "gym_id": gym_id, "role": role, "scope": "gym", "token_version": token_version, "exp": datetime.utcnow() + timedelta(days=7)}, JWT_SECRET, algorithm="HS256")


def authenticated_user(authorization: Optional[str] = Header(default=None), session: Session = Depends(db)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Authentication required")
    try:
        payload = jwt.decode(authorization.split(" ", 1)[1], JWT_SECRET, algorithms=["HS256"])
        if payload.get("scope", "gym") != "gym":
            raise HTTPException(401, "Invalid or expired session")
        staff = session.get(Staff, int(payload["sub"]))
        if not staff or not staff.active:
            raise HTTPException(401, "Invalid account")
        if payload.get("token_version", 0) != staff.token_version:
            raise HTTPException(401, "Invalid or expired session")
        if payload.get("gym_id") != staff.gym_id:
            raise HTTPException(401, "Invalid account")
        gym = session.get(Gym, staff.gym_id)
        if not gym or gym.account_status != "active":
            raise HTTPException(403, "This gym account is suspended")
        if gym.demo and not ENABLE_DEMO_DATA:
            raise HTTPException(403, "Demo accounts are disabled")
        return {"staff": staff, "gym": gym, "gym_id": staff.gym_id, "role": staff.role}
    except JWTError:
        raise HTTPException(401, "Invalid or expired session")


def current_user(user=Depends(authenticated_user)):
    if user["staff"].must_change_password:
        raise HTTPException(403, "Change your temporary password before continuing")
    return user


def require_super_admin(authorization: Optional[str] = Header(default=None)):
    if not SUPER_ADMIN_EMAIL or not SUPER_ADMIN_PASSWORD:
        raise HTTPException(503, "Platform admin access is not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Authentication required")
    try:
        payload = jwt.decode(authorization.split(" ", 1)[1], JWT_SECRET, algorithms=["HS256"])
        if payload.get("scope") != "platform_admin" or payload.get("sub") != SUPER_ADMIN_EMAIL:
            raise HTTPException(403, "Platform admin access required")
        return {"email": SUPER_ADMIN_EMAIL}
    except JWTError:
        raise HTTPException(401, "Invalid or expired session")


def require_owner(user=Depends(current_user)):
    if user["role"] != "owner":
        raise HTTPException(403, "Owner access required")
    return user


def require_trainer(user=Depends(current_user)):
    if user["role"] != "trainer":
        raise HTTPException(403, "Trainer access required")
    return user


app = FastAPI(title="GymFlow API", version="1.0.0")
app.add_middleware(CORS, allow_origins=CORS_ORIGINS, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if APP_ENV == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


class Login(BaseModel):
    email: str
    password: str


class MemberLoginIn(Login):
    registration_token: str = Field(min_length=1, max_length=128)


class TrainerCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)


class MemberActivationRequestIn(BaseModel):
    registration_token: str = Field(min_length=1, max_length=128)
    phone: str = Field(min_length=7, max_length=32)
    email: str = Field(min_length=3, max_length=254)


class MemberActivationVerifyIn(MemberActivationRequestIn):
    code: str = Field(min_length=6, max_length=6)
    password: str = Field(min_length=12, max_length=128)


class PTPlanCreateIn(BaseModel):
    member_id: int
    trainer_id: int
    name: str = Field(min_length=2)
    total_sessions: int = Field(gt=0)
    start_date: date = Field(default_factory=date.today)
    amount: float = Field(gt=0)


class PTSessionIn(BaseModel):
    session_date: date = Field(default_factory=date.today)
    notes: str = ""


class OTPRequestIn(BaseModel):
    phone: str = Field(min_length=7)
    email: str = Field(min_length=3)


class OTPVerifyIn(BaseModel):
    phone: str = Field(min_length=7)
    email: str = Field(min_length=3)
    code: str = Field(min_length=6, max_length=6)


class PasswordResetRequestIn(BaseModel):
    email: str = Field(min_length=3)


class PasswordResetVerifyIn(BaseModel):
    email: str = Field(min_length=3)
    code: str = Field(min_length=6, max_length=6)
    new_password: str = Field(min_length=12, max_length=128)


class RenewalTokenIn(BaseModel):
    renewal_token: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=128)


class RazorpayVerificationIn(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str
    member_id: int


class MemberIn(BaseModel):
    name: str = Field(min_length=2)
    phone: str = Field(min_length=7)
    email: str = ""
    plan_id: Optional[int] = None
    start_date: date = Field(default_factory=date.today)
    consent_whatsapp: bool = False


class PublicRegistrationIn(MemberIn):
    payment_method: Literal["cash", "online"] = "cash"
    renew_existing: bool = False
    renewal_token: str = ""


class PlanIn(BaseModel):
    name: str
    duration_days: int = Field(gt=0)
    price: float = Field(ge=0)
    description: str = ""
    active: bool = True


class RenewalIn(BaseModel):
    plan_id: int
    renewal_date: date = Field(default_factory=date.today)
    amount_received: float = Field(ge=0)
    payment_method: str = Field(min_length=1)
    reference: str = ""


class PaymentIn(BaseModel):
    member_id: int
    membership_id: Optional[int] = None
    total_amount: float = Field(gt=0)
    amount_received: float = Field(ge=0)
    payment_date: date = Field(default_factory=date.today)
    method: str
    reference: str = ""


class GymSettingsIn(BaseModel):
    name: str = Field(min_length=2)
    address: str = ""
    phone: str = ""
    upi_id: str = ""


class PlatformGymCreateIn(BaseModel):
    gym_name: str = Field(min_length=2, max_length=120)
    owner_name: str = Field(min_length=2, max_length=120)
    owner_email: str = Field(min_length=3, max_length=254)
    owner_password: str = Field(min_length=12, max_length=128)
    subscription_plan: str = Field(min_length=1, max_length=80)
    subscription_status: Literal["trial", "active", "past_due", "cancelled"] = "trial"
    subscription_end_date: Optional[date] = None


class PlatformGymUpdateIn(BaseModel):
    account_status: Literal["active", "suspended"]
    subscription_plan: str = Field(min_length=1, max_length=80)
    subscription_status: Literal["trial", "active", "past_due", "cancelled"]
    subscription_end_date: Optional[date] = None


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/network-url")
def network_url():
    ip = "127.0.0.1"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
    except OSError:
        pass
    return {"ip": ip, "frontend_port": int(os.getenv("PUBLIC_FRONTEND_PORT", "5173"))}


@app.post("/api/auth/login")
def login(payload: Login, session: Session = Depends(db)):
    key = f"staff:{payload.email.strip().lower()}"
    check_login_rate_limit(session, key)
    staff = session.execute(select(Staff).where(Staff.email == payload.email.strip().lower())).scalar_one_or_none()
    if not staff or not pwd_context.verify(payload.password, staff.password_hash):
        session.add(LoginAttempt(key=key, successful=False))
        session.commit()
        raise HTTPException(401, "Invalid email or password")
    gym = session.get(Gym, staff.gym_id)
    if not gym or gym.account_status != "active":
        raise HTTPException(403, "This gym account is suspended")
    if gym.demo and not ENABLE_DEMO_DATA:
        raise HTTPException(403, "Demo accounts are disabled")
    session.add(LoginAttempt(key=key, successful=True))
    session.commit()
    return {"token": create_token(staff.id, staff.gym_id, staff.role, staff.token_version), "user": {"name": staff.name, "role": staff.role, "gym": gym.name, "gym_id": gym.id, "demo": gym.demo, "must_change_password": staff.must_change_password}}


@app.get("/api/auth/me")
def gym_user(user=Depends(authenticated_user)):
    staff = user["staff"]
    gym = user["gym"]
    return {"name": staff.name, "role": staff.role, "gym": gym.name, "gym_id": gym.id, "demo": gym.demo, "must_change_password": staff.must_change_password}


@app.post("/api/auth/logout")
def logout(user=Depends(authenticated_user), session: Session = Depends(db)):
    staff = user["staff"]
    staff.token_version += 1
    session.commit()
    record_audit(session, staff.gym_id, "staff", str(staff.id), "logout", "staff", str(staff.id))
    session.commit()
    return {"ok": True}


def create_member_token(member_id: int, gym_id: int, token_version: int = 0):
    return jwt.encode(
        {
            "sub": str(member_id),
            "gym_id": gym_id,
            "scope": "member",
            "token_version": token_version,
            "exp": datetime.utcnow() + timedelta(days=7),
        },
        JWT_SECRET,
        algorithm="HS256",
    )


def member_auth(authorization: Optional[str] = Header(default=None), session: Session = Depends(db)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Authentication required")
    try:
        payload = jwt.decode(authorization.split(" ", 1)[1], JWT_SECRET, algorithms=["HS256"])
        if payload.get("scope") != "member":
            raise HTTPException(401, "Invalid or expired session")
        member = session.get(Member, int(payload["sub"]))
        gym = session.get(Gym, int(payload["gym_id"])) if member else None
        if not member or not gym or member.gym_id != gym.id or gym.account_status != "active":
            raise HTTPException(401, "Invalid account")
        if payload.get("token_version", 0) != member.token_version:
            raise HTTPException(401, "Invalid or expired session")
        if member.archived:
            raise HTTPException(403, "This member account is inactive")
        return {"member": member, "gym": gym}
    except JWTError:
        raise HTTPException(401, "Invalid or expired session")


@app.post("/api/member/auth/login")
def member_login(payload: MemberLoginIn, session: Session = Depends(db)):
    key = otp_request_key("member_login", payload.email, payload.registration_token)
    check_login_rate_limit(session, key)
    gym = session.execute(
        select(Gym).where(Gym.registration_token == payload.registration_token)
    ).scalar_one_or_none()
    member = session.execute(
        select(Member).where(
            Member.gym_id == gym.id if gym else False,
            func.lower(Member.email) == payload.email.strip().lower(),
            Member.archived == False,
        )
    ).scalar_one_or_none() if gym else None
    if not member or not member.password_hash or not pwd_context.verify(payload.password, member.password_hash):
        session.add(LoginAttempt(key=key, successful=False))
        session.commit()
        raise HTTPException(401, "Invalid email or password")
    if not gym or gym.account_status != "active":
        raise HTTPException(403, "This gym account is suspended")
    session.add(LoginAttempt(key=key, successful=True))
    session.commit()
    return {
        "token": create_member_token(member.id, gym.id, member.token_version),
        "user": {
            "name": member.name,
            "email": member.email,
            "gym": gym.name,
            "must_change_password": member.must_change_password,
        },
    }


@app.post("/api/member/auth/change-password")
def member_change_password(payload: ChangePasswordIn, user=Depends(member_auth), session: Session = Depends(db)):
    member = user["member"]
    if not member.password_hash or not pwd_context.verify(payload.current_password, member.password_hash):
        raise HTTPException(401, "Current password is incorrect")
    member.password_hash = hash_password(payload.new_password)
    member.must_change_password = False
    member.token_version += 1
    session.commit()
    return {"ok": True}


@app.post("/api/member/auth/setup/request")
def request_member_account_setup(payload: MemberActivationRequestIn, session: Session = Depends(db)):
    rate_key = otp_request_key("member_activation", payload.email, payload.phone, payload.registration_token)
    check_otp_request_rate_limit(session, rate_key)
    gym = session.execute(
        select(Gym).where(Gym.registration_token == payload.registration_token)
    ).scalar_one_or_none()
    if not gym or gym.account_status != "active" or (gym.demo and not ENABLE_DEMO_DATA):
        return {"ok": True, "message": "If an eligible account exists, a verification code was sent"}
    member = session.execute(
        select(Member).where(
            Member.gym_id == gym.id,
            Member.phone == payload.phone.strip(),
            func.lower(Member.email) == payload.email.strip().lower(),
            Member.archived == False,
            Member.password_hash.is_(None),
        )
    ).scalar_one_or_none()
    if not member:
        return {"ok": True, "message": "If an eligible account exists, a verification code was sent"}
    session.execute(
        OTPChallenge.__table__.update()
        .where(
            OTPChallenge.gym_id == gym.id,
            OTPChallenge.member_id == member.id,
            OTPChallenge.purpose == "member_activation",
            OTPChallenge.used == False,
        )
        .values(used=True)
    )
    code = f"{secrets.randbelow(900000) + 100000}"
    challenge = OTPChallenge(
        gym_id=gym.id,
        member_id=member.id,
        purpose="member_activation",
        code_hash=otp_code_hash(code),
        expires_at=datetime.utcnow() + timedelta(minutes=10),
    )
    session.add(challenge)
    session.commit()
    if not send_otp_email(member.name, member.email, code, "member account activation"):
        challenge.used = True
        session.commit()
        raise HTTPException(503, "Verification email could not be sent")
    return {"ok": True, "message": "If an eligible account exists, a verification code was sent"}


@app.post("/api/member/auth/setup/verify")
def verify_member_account_setup(payload: MemberActivationVerifyIn, session: Session = Depends(db)):
    gym = session.execute(
        select(Gym).where(Gym.registration_token == payload.registration_token)
    ).scalar_one_or_none()
    if not gym or gym.account_status != "active" or (gym.demo and not ENABLE_DEMO_DATA):
        raise HTTPException(400, "Invalid verification request")
    member = session.execute(
        select(Member).where(
            Member.gym_id == gym.id,
            Member.phone == payload.phone.strip(),
            func.lower(Member.email) == payload.email.strip().lower(),
            Member.archived == False,
            Member.password_hash.is_(None),
        )
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(400, "Invalid verification request")
    challenge = session.execute(
        select(OTPChallenge).where(
            OTPChallenge.gym_id == gym.id,
            OTPChallenge.member_id == member.id,
            OTPChallenge.purpose == "member_activation",
            OTPChallenge.used == False,
        ).order_by(OTPChallenge.created_at.desc())
    ).scalars().first()
    if not challenge or challenge.expires_at < datetime.utcnow():
        raise HTTPException(400, "The verification code expired")
    if challenge.attempt_count >= 5:
        challenge.used = True
        session.commit()
        raise HTTPException(429, "Too many verification attempts")
    challenge.attempt_count += 1
    if not hmac.compare_digest(challenge.code_hash, otp_code_hash(payload.code)):
        session.commit()
        raise HTTPException(400, "Invalid verification code")
    challenge.used = True
    member.password_hash = hash_password(payload.password)
    member.must_change_password = False
    member.token_version += 1
    record_audit(session, gym.id, "member", str(member.id), "account_activated", "member", str(member.id))
    session.commit()
    return {"ok": True}


@app.post("/api/auth/change-password")
def change_password(payload: ChangePasswordIn, user=Depends(authenticated_user), session: Session = Depends(db)):
    staff = user["staff"]
    if not pwd_context.verify(payload.current_password, staff.password_hash):
        raise HTTPException(401, "Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(422, "Choose a new password different from the current password")
    staff.password_hash = hash_password(payload.new_password)
    staff.must_change_password = False
    staff.token_version += 1
    session.commit()
    return {
        "ok": True,
        "token": create_token(staff.id, staff.gym_id, staff.role, staff.token_version),
    }


@app.post("/api/auth/password-reset/request")
def request_password_reset(payload: PasswordResetRequestIn, session: Session = Depends(db)):
    check_otp_request_rate_limit(session, otp_request_key("staff_password_reset", payload.email))
    staff = session.execute(select(Staff).where(Staff.email == payload.email.strip().lower())).scalar_one_or_none()
    if not staff:
        return {"ok": True, "message": "If an account exists, a reset code was sent"}
    session.execute(
        StaffOTPChallenge.__table__.update()
        .where(StaffOTPChallenge.staff_id == staff.id, StaffOTPChallenge.purpose == "staff_password_reset", StaffOTPChallenge.used == False)
        .values(used=True)
    )
    code = f"{secrets.randbelow(900000) + 100000}"
    challenge = StaffOTPChallenge(
        gym_id=staff.gym_id,
        staff_id=staff.id,
        purpose="staff_password_reset",
        code_hash=otp_code_hash(code),
        expires_at=datetime.utcnow() + timedelta(minutes=10),
    )
    session.add(challenge)
    session.commit()
    sent = send_otp_email(staff.name, staff.email, code, "password reset")
    if not sent:
        challenge.used = True
        session.commit()
        return {"ok": True, "message": "If an account exists, a reset code was sent"}
    return {"ok": True, "message": "If an account exists, a reset code was sent"}


@app.post("/api/auth/password-reset/verify")
def verify_password_reset(payload: PasswordResetVerifyIn, session: Session = Depends(db)):
    staff = session.execute(select(Staff).where(Staff.email == payload.email.strip().lower())).scalar_one_or_none()
    if not staff:
        raise HTTPException(400, "Invalid reset request")
    challenge = session.execute(
        select(StaffOTPChallenge).where(
            StaffOTPChallenge.gym_id == staff.gym_id,
            StaffOTPChallenge.staff_id == staff.id,
            StaffOTPChallenge.purpose == "staff_password_reset",
            StaffOTPChallenge.used == False,
        ).order_by(StaffOTPChallenge.created_at.desc())
    ).scalars().first()
    if not challenge or challenge.expires_at < datetime.utcnow():
        raise HTTPException(400, "Reset code expired")
    if challenge.attempt_count >= 5:
        challenge.used = True
        session.commit()
        raise HTTPException(429, "Too many reset attempts")
    challenge.attempt_count += 1
    if not hmac.compare_digest(challenge.code_hash, otp_code_hash(payload.code)):
        session.commit()
        raise HTTPException(400, "Invalid reset code")
    challenge.used = True
    staff.password_hash = hash_password(payload.new_password)
    staff.must_change_password = False
    staff.token_version += 1
    record_audit(session, staff.gym_id, "staff", str(staff.id), "password_reset", "staff", str(staff.id))
    session.commit()
    return {"ok": True}


@app.post("/api/platform/auth/login")
def platform_login(payload: Login, session: Session = Depends(db)):
    if not SUPER_ADMIN_EMAIL or not SUPER_ADMIN_PASSWORD:
        raise HTTPException(503, "Platform admin access is not configured")
    key = f"platform:{payload.email.strip().lower()}"
    check_login_rate_limit(session, key)
    if not secrets.compare_digest(payload.email.strip().lower(), SUPER_ADMIN_EMAIL) or not secrets.compare_digest(payload.password, SUPER_ADMIN_PASSWORD):
        session.add(LoginAttempt(key=key, successful=False))
        session.commit()
        raise HTTPException(401, "Invalid email or password")
    session.add(LoginAttempt(key=key, successful=True))
    session.commit()
    token = jwt.encode({"sub": SUPER_ADMIN_EMAIL, "scope": "platform_admin", "exp": datetime.utcnow() + timedelta(hours=12)}, JWT_SECRET, algorithm="HS256")
    return {"token": token, "user": {"email": SUPER_ADMIN_EMAIL}}


@app.get("/api/platform/auth/me")
def platform_user(user=Depends(require_super_admin)):
    return user


def platform_gym_json(gym: Gym, session: Session):
    owner = session.execute(select(Staff).where(Staff.gym_id == gym.id, Staff.role == "owner").order_by(Staff.id)).scalars().first()
    member_count = session.execute(select(func.count(Member.id)).where(Member.gym_id == gym.id)).scalar_one()
    return {
        "id": gym.id, "name": gym.name, "account_status": gym.account_status,
        "subscription_plan": gym.subscription_plan, "subscription_status": gym.subscription_status,
        "subscription_end_date": gym.subscription_end_date.isoformat() if gym.subscription_end_date else None,
        "registration_token": gym.registration_token, "owner_name": owner.name if owner else "",
        "owner_email": owner.email if owner else "", "member_count": member_count,
    }


@app.get("/api/platform/gyms")
def platform_gyms(user=Depends(require_super_admin), session: Session = Depends(db)):
    gyms = session.execute(select(Gym).order_by(Gym.id.desc())).scalars().all()
    return [platform_gym_json(gym, session) for gym in gyms]


@app.post("/api/platform/gyms", status_code=201)
def platform_create_gym(payload: PlatformGymCreateIn, user=Depends(require_super_admin), session: Session = Depends(db)):
    gym_name, owner_name = payload.gym_name.strip(), payload.owner_name.strip()
    owner_email = payload.owner_email.strip().lower()
    if not gym_name or not owner_name or "@" not in owner_email or any(ch.isspace() for ch in owner_email):
        raise HTTPException(422, "Enter a valid gym name, owner name, and email address")
    if session.execute(select(Staff.id).where(Staff.email == owner_email)).scalar_one_or_none():
        raise HTTPException(409, "An account already uses this email address")
    gym = Gym(name=gym_name, demo=False, registration_token=secrets.token_urlsafe(18), account_status="active",
              subscription_plan=payload.subscription_plan.strip(), subscription_status=payload.subscription_status,
              subscription_end_date=payload.subscription_end_date)
    session.add(gym)
    session.flush()
    session.add(Staff(gym_id=gym.id, name=owner_name, email=owner_email,
                    password_hash=hash_password(payload.owner_password), role="owner", must_change_password=True))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "An account already uses this email address")
    session.refresh(gym)
    record_audit(session, gym.id, "platform_admin", user["email"], "gym_created", "gym", str(gym.id), f"subscription={payload.subscription_status}")
    session.commit()
    result = platform_gym_json(gym, session)
    email_result = send_gym_owner_welcome_email(
        owner_name,
        owner_email,
        gym_name,
        payload.owner_password,
    )
    result["owner_welcome_email"] = email_result
    return result


@app.put("/api/platform/gyms/{gym_id}")
def platform_update_gym(gym_id: int, payload: PlatformGymUpdateIn, user=Depends(require_super_admin), session: Session = Depends(db)):
    gym = session.execute(select(Gym).where(Gym.id == gym_id)).scalar_one_or_none()
    if not gym:
        raise HTTPException(404, "Gym not found")
    gym.account_status = payload.account_status
    gym.subscription_plan = payload.subscription_plan.strip()
    gym.subscription_status = payload.subscription_status
    gym.subscription_end_date = payload.subscription_end_date
    record_audit(session, gym.id, "platform_admin", user["email"], "gym_updated", "gym", str(gym.id), f"status={payload.account_status};subscription={payload.subscription_status}")
    session.commit()
    session.refresh(gym)
    return platform_gym_json(gym, session)


@app.get("/api/dashboard")
def dashboard(user=Depends(current_user), session: Session = Depends(db)):
    gym_id = user["gym_id"]
    today = date.today()
    members = session.execute(select(Member).where(Member.gym_id == gym_id, Member.archived == False)).scalars().all()
    memberships = session.execute(select(Membership).where(Membership.gym_id == gym_id)).scalars().all()
    payments = session.execute(select(Payment).where(Payment.gym_id == gym_id)).scalars().all()
    active_ids = {m.member_id for m in memberships if m.start_date <= today <= m.expiry_date}
    expiring_ids = {m.member_id for m in memberships if today < m.expiry_date <= today + timedelta(days=3)}
    expired_ids = {m.member_id for m in memberships if m.expiry_date < today}
    today_payments = sum(p.amount_received for p in payments if p.payment_date == today)
    month_payments = sum(p.amount_received for p in payments if p.payment_date.year == today.year and p.payment_date.month == today.month)
    pending = sum(max(0, p.total_amount - p.amount_received) for p in payments if p.status in ("pending", "partial"))
    recent_members = [member_json(m, session) for m in sorted(members, key=lambda x: x.created_at or datetime.min, reverse=True)[:5]]
    recent_payments = [payment_json(p, session) for p in sorted(payments, key=lambda x: x.created_at or datetime.min, reverse=True)[:5]]
    return {
        "stats": {"total": len(members), "active": len(active_ids), "expired": len(expired_ids), "expiring": len(expiring_ids), "pending": round(pending, 2), "today": round(today_payments, 2), "monthly": round(month_payments, 2)},
        "recent_members": recent_members,
        "recent_payments": recent_payments,
        "expiring": [member_json(m, session) for m in members if m.id in expiring_ids][:6],
    }


def member_json(member: Member, session: Session):
    ms = session.execute(
        select(Membership).where(
            Membership.gym_id == member.gym_id,
            Membership.member_id == member.id,
        ).order_by(Membership.start_date.desc())
    ).scalars().first()
    plan = session.execute(
        select(Plan).where(Plan.gym_id == member.gym_id, Plan.id == ms.plan_id)
    ).scalar_one_or_none() if ms else None
    today = date.today()
    status = "pending"
    if ms:
        status = "expired" if ms.expiry_date < today else ("expiring" if ms.expiry_date <= today + timedelta(days=3) else "active")
    pays = session.execute(
        select(Payment).where(Payment.gym_id == member.gym_id, Payment.member_id == member.id)
    ).scalars().all()
    fee = "Pending" if not pays or any(p.status in ("pending", "partial") for p in pays) else "Paid"
    return {"id": member.id, "name": member.name, "phone": member.phone, "email": member.email, "plan": plan.name if plan else "-", "start": ms.start_date.isoformat() if ms else "", "expiry": ms.expiry_date.isoformat() if ms else "", "status": status, "fee": fee, "consent": member.consent_whatsapp}


@app.get("/api/members")
def members(search: str = "", status: str = "", user=Depends(current_user), session: Session = Depends(db)):
    query = select(Member).where(Member.gym_id == user["gym_id"], Member.archived == False)
    if search:
        query = query.where(or_(Member.name.ilike(f"%{search}%"), Member.phone.ilike(f"%{search}%")))
    rows = session.execute(query.order_by(Member.created_at.desc())).scalars().all()
    result = [member_json(m, session) for m in rows]
    if status:
        result = [m for m in result if m["status"] == status]
    return result


@app.post("/api/members")
def add_member(payload: MemberIn, user=Depends(current_user), session: Session = Depends(db)):
    duplicate = session.execute(select(Member).where(Member.gym_id == user["gym_id"], Member.phone == payload.phone, Member.archived == False)).scalar_one_or_none()
    if duplicate:
        raise HTTPException(409, "A member with this mobile number already exists")
    member = Member(gym_id=user["gym_id"], name=payload.name.strip(), phone=payload.phone.strip(), email=payload.email.strip(), consent_whatsapp=payload.consent_whatsapp, status="pending")
    session.add(member)
    session.flush()
    if payload.plan_id:
        plan = session.execute(
            select(Plan).where(Plan.gym_id == user["gym_id"], Plan.id == payload.plan_id)
        ).scalar_one_or_none()
        if not plan:
            raise HTTPException(404, "Membership plan not found")
        ms = Membership(gym_id=user["gym_id"], member_id=member.id, plan_id=plan.id, start_date=payload.start_date, expiry_date=payload.start_date + timedelta(days=plan.duration_days - 1))
        session.add(ms)
    session.commit()
    return member_json(member, session)


@app.get("/api/members/{member_id}")
def member_detail(member_id: int, user=Depends(current_user), session: Session = Depends(db)):
    member = session.get(Member, member_id)
    if not member or member.gym_id != user["gym_id"]:
        raise HTTPException(404, "Member not found")
    memberships = session.execute(select(Membership).where(Membership.gym_id == user["gym_id"], Membership.member_id == member_id).order_by(Membership.start_date.desc())).scalars().all()
    payments = session.execute(select(Payment).where(Payment.gym_id == user["gym_id"], Payment.member_id == member_id).order_by(Payment.payment_date.desc())).scalars().all()
    reminders = session.execute(select(Reminder).where(Reminder.gym_id == user["gym_id"], Reminder.member_id == member_id).order_by(Reminder.sent_at.desc())).scalars().all()
    history = []
    for membership in memberships:
        plan = session.execute(
            select(Plan).where(Plan.gym_id == user["gym_id"], Plan.id == membership.plan_id)
        ).scalar_one_or_none()
        history.append({
            "plan": plan.name if plan else "-",
            "start": membership.start_date.isoformat(),
            "expiry": membership.expiry_date.isoformat(),
        })
    return {"member": member_json(member, session), "memberships": history, "payments": [payment_json(p, session) for p in payments], "reminders": [{"template": r.template_name, "status": r.status, "mode": r.mode, "sent_at": r.sent_at.isoformat()} for r in reminders]}


@app.post("/api/members/{member_id}/renew")
def renew_member(member_id: int, payload: RenewalIn, user=Depends(current_user), session: Session = Depends(db)):
    member = session.execute(
        select(Member).where(Member.gym_id == user["gym_id"], Member.id == member_id)
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(404, "Member not found")
    plan = session.execute(
        select(Plan).where(Plan.gym_id == user["gym_id"], Plan.id == payload.plan_id)
    ).scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "Membership plan not found")
    if payload.amount_received > plan.price:
        raise HTTPException(422, "Amount received cannot exceed the plan price")
    start_date = payload.renewal_date
    expiry_date = start_date + timedelta(days=plan.duration_days - 1)
    membership = Membership(
        gym_id=user["gym_id"],
        member_id=member.id,
        plan_id=plan.id,
        start_date=start_date,
        expiry_date=expiry_date,
        active=True,
    )
    session.add(membership)
    session.flush()
    status = "paid" if payload.amount_received >= plan.price else ("partial" if payload.amount_received > 0 else "pending")
    payment = Payment(
        gym_id=user["gym_id"],
        member_id=member.id,
        membership_id=membership.id,
        total_amount=plan.price,
        amount_received=payload.amount_received,
        payment_date=payload.renewal_date,
        method=payload.payment_method,
        reference=payload.reference,
        status=status,
    )
    session.add(payment)
    member.status = "active"
    session.commit()
    session.refresh(membership)
    session.refresh(payment)
    record_audit(session, user["gym_id"], "staff", str(user["staff"].id), "membership_renewed", "member", str(member.id), f"plan={plan.id};payment={payment.id}")
    session.commit()
    receipt = send_payment_receipt(session, user["gym_id"], member, payment) if status in ("paid", "partial") else {"status": "skipped", "reason": "payment_not_completed"}
    email_receipt = send_payment_receipt_email(session, user["gym_id"], member, payment) if status in ("paid", "partial") else {"sent": False, "reason": "payment_not_completed"}
    return {
        "membership": {
            "plan": plan.name,
            "start": membership.start_date.isoformat(),
            "expiry": membership.expiry_date.isoformat(),
        },
        "payment": payment_json(payment, session),
        "receipt": receipt,
        "email_receipt": email_receipt,
    }


@app.delete("/api/members/{member_id}")
def archive_member(member_id: int, user=Depends(current_user), session: Session = Depends(db)):
    member = session.execute(
        select(Member).where(Member.gym_id == user["gym_id"], Member.id == member_id)
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(404, "Member not found")
    member.archived = True
    session.commit()
    return {"ok": True}


@app.get("/api/plans")
def plans(user=Depends(current_user), session: Session = Depends(db)):
    rows = session.execute(select(Plan).where(Plan.gym_id == user["gym_id"]).order_by(Plan.id)).scalars().all()
    return [{"id": p.id, "name": p.name, "duration_days": p.duration_days, "price": p.price, "description": p.description, "active": p.active} for p in rows]


@app.post("/api/plans")
def add_plan(payload: PlanIn, user=Depends(require_owner), session: Session = Depends(db)):
    plan = Plan(gym_id=user["gym_id"], **payload.model_dump())
    session.add(plan)
    session.commit()
    session.refresh(plan)
    return {"id": plan.id, "name": plan.name, "duration_days": plan.duration_days, "price": plan.price, "description": plan.description, "active": plan.active}


@app.get("/api/payments")
def payments(user=Depends(current_user), session: Session = Depends(db)):
    rows = session.execute(select(Payment).where(Payment.gym_id == user["gym_id"]).order_by(Payment.payment_date.desc(), Payment.id.desc())).scalars().all()
    return [payment_json(p, session) for p in rows]


def payment_json(p: Payment, session: Session):
    member = session.execute(
        select(Member).where(Member.gym_id == p.gym_id, Member.id == p.member_id)
    ).scalar_one_or_none()
    remaining = max(0, p.total_amount - p.amount_received)
    return {"id": p.id, "member": member.name if member else "-", "member_id": p.member_id, "total": p.total_amount, "received": p.amount_received, "remaining": remaining, "date": p.payment_date.isoformat(), "method": p.method, "reference": p.reference, "status": p.status}


@app.post("/api/payments")
def add_payment(payload: PaymentIn, user=Depends(current_user), session: Session = Depends(db)):
    member = session.execute(
        select(Member).where(Member.gym_id == user["gym_id"], Member.id == payload.member_id)
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(404, "Member not found")
    if payload.amount_received > payload.total_amount:
        raise HTTPException(422, "Amount received cannot exceed total amount")
    status = "paid" if payload.amount_received >= payload.total_amount else ("partial" if payload.amount_received > 0 else "pending")
    payment_data = payload.model_dump()
    payment_data.update(gym_id=user["gym_id"], status=status)
    if payload.membership_id:
        membership = session.execute(
            select(Membership).where(
                Membership.gym_id == user["gym_id"],
                Membership.id == payload.membership_id,
                Membership.member_id == member.id,
            )
        ).scalar_one_or_none()
        if not membership:
            raise HTTPException(404, "Membership not found")
    payment = Payment(**payment_data)
    session.add(payment)
    if status in ("paid", "partial") and not member.status == "active":
        member.status = "active"
    if status in ("paid", "partial") and payment.membership_id:
        membership = session.execute(
            select(Membership).where(
                Membership.gym_id == user["gym_id"],
                Membership.id == payment.membership_id,
                Membership.member_id == member.id,
            )
        ).scalar_one_or_none()
        if membership:
            membership.active = True
    session.commit()
    session.refresh(payment)
    whatsapp_receipt = send_payment_receipt(session, user["gym_id"], member, payment) if status in ("paid", "partial") else {"status": "skipped", "reason": "payment_not_completed"}
    email_receipt = send_payment_receipt_email(session, user["gym_id"], member, payment) if status in ("paid", "partial") else {"sent": False, "reason": "payment_not_completed"}
    return {**payment_json(payment, session), "receipt": whatsapp_receipt, "email_receipt": email_receipt}


@app.get("/api/settings")
def gym_settings(user=Depends(require_owner), session: Session = Depends(db)):
    gym = session.get(Gym, user["gym_id"])
    if not gym:
        raise HTTPException(404, "Gym not found")
    return {"name": gym.name, "address": gym.address, "phone": gym.phone, "upi_id": gym.upi_id or "", "registration_token": gym.registration_token}


@app.put("/api/settings")
def update_gym_settings(payload: GymSettingsIn, user=Depends(require_owner), session: Session = Depends(db)):
    gym = session.get(Gym, user["gym_id"])
    if not gym:
        raise HTTPException(404, "Gym not found")
    gym.name = payload.name.strip()
    gym.address = payload.address.strip()
    gym.phone = payload.phone.strip()
    gym.upi_id = payload.upi_id.strip()
    session.commit()
    session.refresh(gym)
    return {"name": gym.name, "address": gym.address, "phone": gym.phone, "upi_id": gym.upi_id or "", "registration_token": gym.registration_token}


@app.get("/api/payment/upi-qr.png")
def gym_upi_qr(amount: Optional[float] = Query(default=None, ge=1), user=Depends(current_user), session: Session = Depends(db)):
    gym = session.execute(select(Gym).where(Gym.id == user["gym_id"])).scalar_one_or_none()
    upi_id = (gym.upi_id or "").strip() if gym else ""
    if not upi_id or "@" not in upi_id:
        raise HTTPException(422, "Configure a valid gym UPI ID in Settings first")
    params = {"pa": upi_id, "pn": gym.name, "cu": "INR"}
    if amount is not None:
        params["am"] = str(amount)
    target = "upi://pay?" + urlencode(params)
    image = qrcode.make(target)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return Response(content=output.getvalue(), media_type="image/png")


@app.get("/api/expiry")
def expiry(user=Depends(current_user), session: Session = Depends(db)):
    today = date.today()
    members = session.execute(select(Member).where(Member.gym_id == user["gym_id"], Member.archived == False)).scalars().all()
    result = []
    for m in members:
        ms = session.execute(select(Membership).where(Membership.gym_id == user["gym_id"], Membership.member_id == m.id).order_by(Membership.start_date.desc())).scalars().first()
        if ms:
            days = (ms.expiry_date - today).days
            category = "expired" if days < 0 else ("today" if days == 0 else ("tomorrow" if days == 1 else ("soon" if days <= 3 else "renewed")))
            result.append({"id": m.id, "name": m.name, "phone": m.phone, "expiry": ms.expiry_date.isoformat(), "days": days, "category": category})
    return result


@app.post("/api/members/{member_id}/remind")
def remind_member(member_id: int, user=Depends(current_user), session: Session = Depends(db)):
    member = session.execute(
        select(Member).where(Member.gym_id == user["gym_id"], Member.id == member_id)
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(404, "Member not found")
    if not member.consent_whatsapp:
        raise HTTPException(422, "Member has not consented to WhatsApp reminders")
    return send_whatsapp_reminder(session, user["gym_id"], member)


def normalize_whatsapp_number(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    country_code = os.getenv("WHATSAPP_DEFAULT_COUNTRY_CODE", "").strip()
    if country_code and len(digits) <= 10:
        digits = country_code + digits
    return digits


def send_payment_receipt(session: Session, gym_id: int, member: Member, payment: Payment):
    if not member.consent_whatsapp:
        return {"status": "skipped", "reason": "member_consent_missing"}
    access_token = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    template_name = WHATSAPP_RECEIPT_TEMPLATE_NAME
    if not access_token or not phone_number_id or not template_name:
        return {"status": "skipped", "reason": "whatsapp_receipt_not_configured"}

    gym = session.get(Gym, gym_id)
    values = {
        "name": member.name,
        "amount": f"{payment.amount_received:g}",
        "receipt": f"#RC-{payment.id:06d}",
        "gym": gym.name if gym else "GymFlow",
        "payment_id": payment.reference or str(payment.id),
    }
    parameters = []
    for parameter in WHATSAPP_RECEIPT_TEMPLATE_PARAMETERS:
        parameters.append({"type": "text", "text": values.get(parameter, "")})
    components = [{"type": "body", "parameters": parameters}] if parameters else []
    payload = {
        "messaging_product": "whatsapp",
        "to": normalize_whatsapp_number(member.phone),
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": WHATSAPP_RECEIPT_TEMPLATE_LANGUAGE},
            **({"components": components} if components else {}),
        },
    }
    response = httpx.post(
        f"https://graph.facebook.com/{os.getenv('WHATSAPP_API_VERSION', 'v22.0').strip()}/{phone_number_id}/messages",
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
        json=payload,
        timeout=20,
    )
    if response.status_code >= 400:
        return {"status": "failed", "reason": response.text}
    return {"status": "sent", "provider_status": response.json().get("messages", [{}])[0].get("message_status", "queued")}


def send_whatsapp_reminder(session: Session, gym_id: int, member: Member, days_until_expiry: Optional[int] = None):
    if not member.consent_whatsapp:
        raise HTTPException(422, "Member has not consented to WhatsApp reminders")

    template_name = os.getenv("WHATSAPP_TEMPLATE_NAME", "membership_expiry").strip()
    language = os.getenv("WHATSAPP_TEMPLATE_LANGUAGE", "en").strip()
    access_token = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    api_version = os.getenv("WHATSAPP_API_VERSION", "v22.0").strip()
    live_mode = os.getenv("WHATSAPP_MODE", "simulation").strip().lower() == "live"

    ms = session.execute(
        select(Membership)
        .where(Membership.gym_id == gym_id, Membership.member_id == member.id)
        .order_by(Membership.start_date.desc())
    ).scalars().first()
    expiry_date = ms.expiry_date.isoformat() if ms else ""

    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    duplicate = session.execute(
        select(Reminder).where(
            Reminder.gym_id == gym_id,
            Reminder.member_id == member.id,
            Reminder.gym_id == gym_id,
            Reminder.member_id == member.id,
            Reminder.template_name == template_name,
            Reminder.sent_at >= today_start,
            Reminder.status.in_(["simulated", "sent", "queued"]),
        )
    ).scalars().first()
    if duplicate:
        raise HTTPException(409, "A reminder was already sent or simulated for this member today")

    mode = "live" if live_mode and access_token and phone_number_id else "simulation"
    status = "simulated"
    delivered_at = datetime.utcnow()

    if mode == "simulation":
        reminder = Reminder(
            gym_id=gym_id,
            member_id=member.id,
            template_name=template_name,
            mode="simulation",
            status="simulated",
            sent_at=delivered_at,
        )
        session.add(reminder)
        session.commit()
        return {"ok": True, "mode": "simulation", "status": "simulated", "phone": normalize_whatsapp_number(member.phone)}

    destination = normalize_whatsapp_number(member.phone)
    if len(destination) < 8:
        raise HTTPException(422, "A valid WhatsApp phone number is required")

    url = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
    template_parameters = [
        parameter.strip()
        for parameter in os.getenv("WHATSAPP_TEMPLATE_PARAMETERS", "name,expiry").split(",")
        if parameter.strip()
    ]
    parameter_values = {
        "name": member.name,
        "expiry": expiry_date,
        "days": "" if days_until_expiry is None else str(days_until_expiry),
    }
    components = [
        {
            "type": "body",
            "parameters": [
                {"type": "text", "text": parameter_values.get(parameter, "")}
                for parameter in template_parameters
            ],
        }
    ] if template_parameters else []
    payload = {
        "messaging_product": "whatsapp",
        "to": destination,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": language},
            **({"components": components} if components else {}),
        },
    }
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

    try:
        response = httpx.post(url, json=payload, headers=headers, timeout=20)
        if response.status_code >= 400:
            detail = response.json() if response.headers.get("content-type", "").startswith("application/json") else {"error": response.text}
            reminder = Reminder(gym_id=gym_id, member_id=member.id, template_name=template_name, mode="live", status="failed", sent_at=delivered_at)
            session.add(reminder)
            session.commit()
            raise HTTPException(502, f"WhatsApp API rejected the message: {detail}")
        status = "sent"
    except httpx.RequestError as exc:
        reminder = Reminder(gym_id=gym_id, member_id=member.id, template_name=template_name, mode="live", status="failed", sent_at=delivered_at)
        session.add(reminder)
        session.commit()
        raise HTTPException(502, f"Could not reach WhatsApp API: {exc}")

    reminder = Reminder(gym_id=gym_id, member_id=member.id, template_name=template_name, mode="live", status=status, sent_at=delivered_at)
    session.add(reminder)
    session.commit()
    return {"ok": True, "mode": "live", "status": "sent", "phone": destination}


@app.get("/api/whatsapp/status")
def whatsapp_status(user=Depends(current_user)):
    access_token = bool(os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip())
    phone_number_id = bool(os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip())
    live_requested = os.getenv("WHATSAPP_MODE", "simulation").strip().lower() == "live"
    return {
        "mode": "live" if live_requested and access_token and phone_number_id else "simulation",
        "configured": access_token and phone_number_id,
        "template": os.getenv("WHATSAPP_TEMPLATE_NAME", "membership_expiry"),
        "language": os.getenv("WHATSAPP_TEMPLATE_LANGUAGE", "en"),
    }


@app.post("/api/webhooks/n8n/daily-reminders")
def n8n_daily_reminders(user=Depends(current_user), session: Session = Depends(db)):
    today = date.today()
    members = session.execute(
        select(Member).where(Member.gym_id == user["gym_id"], Member.archived == False)
    ).scalars().all()
    processed = []
    skipped = []

    for member in members:
        if not member.consent_whatsapp:
            skipped.append({"member_id": member.id, "reason": "no_consent"})
            continue
        membership = session.execute(
            select(Membership)
            .where(Membership.gym_id == user["gym_id"], Membership.member_id == member.id)
            .order_by(Membership.start_date.desc())
        ).scalars().first()
        if not membership or (membership.expiry_date - today).days not in (5, 2, 0):
            continue
        try:
            result = send_whatsapp_reminder(
                session,
                user["gym_id"],
                member,
                (membership.expiry_date - today).days,
            )
            processed.append({"member_id": member.id, "days_until_expiry": (membership.expiry_date - today).days, **result})
        except HTTPException as exc:
            skipped.append({"member_id": member.id, "reason": str(exc.detail)})

    return {"date": today.isoformat(), "processed": processed, "skipped": skipped}


@app.get("/api/registration/{token}")
def public_registration(token: str, session: Session = Depends(db)):
    gym = session.execute(select(Gym).where(Gym.registration_token == token)).scalar_one_or_none()
    if not gym or gym.account_status != "active" or (gym.demo and not ENABLE_DEMO_DATA):
        raise HTTPException(404, "Registration link not found")
    plans = session.execute(select(Plan).where(Plan.gym_id == gym.id, Plan.active == True)).scalars().all()
    return {"gym": {"name": gym.name, "logo": gym.logo}, "plans": [{"id": p.id, "name": p.name, "price": p.price} for p in plans]}


@app.get("/api/registration/{token}/qr.png")
def registration_qr(token: str, url: Optional[str] = Query(default=None), session: Session = Depends(db)):
    gym = session.execute(select(Gym).where(Gym.registration_token == token)).scalar_one_or_none()
    if not gym or gym.account_status != "active" or (gym.demo and not ENABLE_DEMO_DATA):
        raise HTTPException(404, "Registration link not found")
    target = url or os.getenv("PUBLIC_FRONTEND_URL", "http://127.0.0.1:5173") + "/register/" + token
    image = qrcode.make(target)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return Response(content=output.getvalue(), media_type="image/png")


@app.post("/api/registration/{token}/renewal/otp")
def request_renewal_otp(token: str, payload: OTPRequestIn, session: Session = Depends(db)):
    check_otp_request_rate_limit(
        session,
        otp_request_key("renewal", token, payload.email, payload.phone),
    )
    gym = session.execute(select(Gym).where(Gym.registration_token == token)).scalar_one_or_none()
    if not gym or gym.account_status != "active" or (gym.demo and not ENABLE_DEMO_DATA):
        raise HTTPException(404, "Registration link not found")
    member = session.execute(
        select(Member).where(
            Member.gym_id == gym.id,
            Member.phone == payload.phone.strip(),
            Member.email == payload.email.strip().lower(),
            Member.archived == False,
        )
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(404, "No member was found with that phone and email")
    session.execute(
        OTPChallenge.__table__.update()
        .where(
            OTPChallenge.gym_id == gym.id,
            OTPChallenge.member_id == member.id,
            OTPChallenge.purpose == "renewal",
            OTPChallenge.used == False,
        )
        .values(used=True)
    )
    code = f"{secrets.randbelow(900000) + 100000}"
    challenge = OTPChallenge(
        gym_id=gym.id,
        member_id=member.id,
        purpose="renewal",
        code_hash=otp_code_hash(code),
        expires_at=datetime.utcnow() + timedelta(minutes=10),
    )
    session.add(challenge)
    session.commit()
    if not send_otp_email(member.name, member.email, code, "membership renewal"):
        raise HTTPException(503, "Verification email could not be sent")
    return {"ok": True, "message": "A verification code was sent to the registered email"}


@app.post("/api/registration/{token}/renewal/verify")
def verify_renewal_otp(token: str, payload: OTPVerifyIn, session: Session = Depends(db)):
    gym = session.execute(select(Gym).where(Gym.registration_token == token)).scalar_one_or_none()
    if not gym or gym.account_status != "active":
        raise HTTPException(404, "Registration link not found")
    member = session.execute(
        select(Member).where(
            Member.gym_id == gym.id,
            Member.phone == payload.phone.strip(),
            Member.email == payload.email.strip().lower(),
            Member.archived == False,
        )
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(404, "Member not found")
    challenge = session.execute(
        select(OTPChallenge).where(
            OTPChallenge.gym_id == gym.id,
            OTPChallenge.member_id == member.id,
            OTPChallenge.purpose == "renewal",
            OTPChallenge.used == False,
        ).order_by(OTPChallenge.created_at.desc())
    ).scalars().first()
    if not challenge or challenge.expires_at < datetime.utcnow():
        raise HTTPException(400, "The verification code expired")
    if challenge.attempt_count >= 5:
        challenge.used = True
        session.commit()
        raise HTTPException(429, "Too many verification attempts")
    challenge.attempt_count += 1
    if not hmac.compare_digest(challenge.code_hash, otp_code_hash(payload.code)):
        session.commit()
        raise HTTPException(400, "Invalid verification code")
    challenge.used = True
    session.commit()
    renewal_token = jwt.encode(
        {
            "sub": str(member.id),
            "gym_id": gym.id,
            "scope": "renewal",
            "exp": datetime.utcnow() + timedelta(minutes=15),
        },
        JWT_SECRET,
        algorithm="HS256",
    )
    record_audit(session, gym.id, "member", str(member.id), "renewal_otp_verified", "member", str(member.id))
    session.commit()
    return {"ok": True, "renewal_token": renewal_token}


@app.post("/api/registration/{token}")
def submit_registration(token: str, payload: PublicRegistrationIn, session: Session = Depends(db)):
    gym = session.execute(select(Gym).where(Gym.registration_token == token)).scalar_one_or_none()
    if not gym or gym.account_status != "active" or (gym.demo and not ENABLE_DEMO_DATA):
        raise HTTPException(404, "Registration link not found")
    duplicate = session.execute(select(Member).where(Member.gym_id == gym.id, Member.phone == payload.phone.strip(), Member.archived == False)).scalar_one_or_none()
    if duplicate and not payload.renew_existing:
        raise HTTPException(409, "A member with this mobile number is already registered")
    if payload.renew_existing and not duplicate:
        raise HTTPException(404, "No active member record was found for this mobile number")
    if payload.renew_existing:
        try:
            renewal_payload = jwt.decode(payload.renewal_token, JWT_SECRET, algorithms=["HS256"])
            if (
                renewal_payload.get("scope") != "renewal"
                or renewal_payload.get("gym_id") != gym.id
                or int(renewal_payload.get("sub", "0")) != duplicate.id
            ):
                raise HTTPException(401, "Renewal verification is required")
        except JWTError:
            raise HTTPException(401, "Renewal verification is required")

    member = duplicate
    if not member:
        member = Member(gym_id=gym.id, name=payload.name.strip(), phone=payload.phone.strip(), email=payload.email.strip(), consent_whatsapp=payload.consent_whatsapp, status="pending")
        session.add(member)
        session.flush()
    else:
        member.name = payload.name.strip() or member.name
        member.email = payload.email.strip() or member.email
        member.consent_whatsapp = payload.consent_whatsapp
    if not payload.plan_id:
        raise HTTPException(422, "Select a membership plan")
    plan = session.execute(
        select(Plan).where(Plan.gym_id == gym.id, Plan.id == payload.plan_id)
    ).scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "Plan not found")
    start_date = payload.start_date
    if payload.renew_existing:
        start_date = date.today()
    ms = Membership(
        gym_id=gym.id,
        member_id=member.id,
        plan_id=plan.id,
        start_date=start_date,
        expiry_date=start_date + timedelta(days=plan.duration_days - 1),
        active=not payload.renew_existing,
    )
    session.add(ms)
    session.flush()

    payment = Payment(
        gym_id=gym.id,
        member_id=member.id,
        membership_id=ms.id,
        total_amount=plan.price,
        amount_received=0,
        payment_date=payload.start_date,
        method="Pending",
        reference="",
        status="pending",
    )
    session.add(payment)
    session.flush()

    if payload.payment_method == "cash":
        session.commit()
        return {
            "ok": True,
            "payment_method": "cash",
            "member_id": member.id,
            "message": "Renewal submitted. Pay cash at the gym and ask reception to verify your payment." if payload.renew_existing else "Registration submitted. Pay cash at the gym and ask reception to verify your payment.",
            "receipt": {"status": "skipped", "reason": "payment_not_completed"},
        }

    if not RAZORPAY_KEY_ID or not RAZORPAY_KEY_SECRET:
        session.rollback()
        raise HTTPException(503, "Online payment is not configured")
    try:
        response = httpx.post(
            "https://api.razorpay.com/v1/orders",
            auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET),
            json={
                "amount": int(round(plan.price * 100)),
                "currency": "INR",
                "receipt": f"gf-{gym.id}-{member.id}-{payment.id}",
                "notes": {"gym_id": str(gym.id), "member_id": str(member.id), "payment_id": str(payment.id)},
            },
            timeout=20,
        )
    except httpx.RequestError as exc:
        session.rollback()
        raise HTTPException(502, f"Could not create an online payment: {exc}")
    if response.status_code >= 400:
        session.rollback()
        raise HTTPException(502, "Could not create an online payment")
    order = response.json()
    payment.reference = order["id"]
    session.commit()
    return {
        "ok": True,
        "payment_method": "online",
        "member_id": member.id,
        "payment_id": payment.id,
        "order": order,
        "key_id": RAZORPAY_KEY_ID,
        "gym_name": gym.name,
        "member_name": member.name,
        "amount": plan.price,
    }


@app.post("/api/registration/{token}/payment/verify")
def verify_registration_payment(token: str, payload: RazorpayVerificationIn, session: Session = Depends(db)):
    gym = session.execute(select(Gym).where(Gym.registration_token == token)).scalar_one_or_none()
    if not gym or gym.account_status != "active" or (gym.demo and not ENABLE_DEMO_DATA):
        raise HTTPException(404, "Registration link not found")
    member = session.execute(
        select(Member).where(Member.gym_id == gym.id, Member.id == payload.member_id)
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(404, "Member not found")
    payment = session.execute(
        select(Payment).where(
            Payment.gym_id == gym.id,
            Payment.member_id == member.id,
            Payment.reference == payload.razorpay_order_id,
            Payment.status == "pending",
        )
    ).scalar_one_or_none()
    if not payment:
        raise HTTPException(404, "Pending payment not found")
    if not RAZORPAY_KEY_ID or not RAZORPAY_KEY_SECRET:
        raise HTTPException(503, "Online payment is not configured")
    signed = f"{payload.razorpay_order_id}|{payload.razorpay_payment_id}".encode()
    expected = hmac.new(RAZORPAY_KEY_SECRET.encode(), signed, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, payload.razorpay_signature):
        raise HTTPException(400, "Payment verification failed")

    try:
        provider_response = httpx.get(
            f"https://api.razorpay.com/v1/payments/{payload.razorpay_payment_id}",
            auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET),
            timeout=20,
        )
    except httpx.RequestError as exc:
        raise HTTPException(502, f"Could not confirm payment with Razorpay: {exc}")
    if provider_response.status_code >= 400:
        raise HTTPException(502, "Could not confirm payment with Razorpay")
    provider_payment = provider_response.json()
    if (
        provider_payment.get("status") != "captured"
        or provider_payment.get("order_id") != payload.razorpay_order_id
        or provider_payment.get("amount") != int(round(payment.total_amount * 100))
        or provider_payment.get("currency") != "INR"
    ):
        raise HTTPException(400, "Payment has not been captured")

    payment.amount_received = payment.total_amount
    payment.method = "Online"
    payment.reference = payload.razorpay_payment_id
    payment.status = "paid"
    member.status = "active"
    if payment.membership_id:
        membership = session.get(Membership, payment.membership_id)
        if membership and membership.gym_id == gym.id and membership.member_id == member.id:
            membership.active = True
    session.commit()
    session.refresh(payment)
    receipt = send_payment_receipt(session, gym.id, member, payment)
    email_receipt = send_payment_receipt_email(session, gym.id, member, payment)
    return {"ok": True, "payment": payment_json(payment, session), "receipt": receipt, "email_receipt": email_receipt}


@app.get("/api/staff")
def staff(user=Depends(require_owner), session: Session = Depends(db)):
    rows = session.execute(select(Staff).where(Staff.gym_id == user["gym_id"])).scalars().all()
    return [{"id": s.id, "name": s.name, "email": s.email, "role": s.role, "active": s.active} for s in rows]


@app.post("/api/staff")
def create_staff(payload: TrainerCreateIn, user=Depends(require_owner), session: Session = Depends(db)):
    email = payload.email.strip().lower()
    if "@" not in email or any(ch.isspace() for ch in email):
        raise HTTPException(422, "Enter a valid trainer email")
    duplicate = session.execute(select(Staff).where(Staff.email == email)).scalar_one_or_none()
    if duplicate:
        raise HTTPException(409, "An account already uses this email")
    trainer = Staff(
        gym_id=user["gym_id"],
        name=payload.name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role="trainer",
        must_change_password=True,
    )
    session.add(trainer)
    session.commit()
    session.refresh(trainer)
    return {"id": trainer.id, "name": trainer.name, "email": trainer.email, "role": trainer.role, "active": trainer.active}


@app.post("/api/pt-plans")
def create_pt_plan(payload: PTPlanCreateIn, user=Depends(require_owner), session: Session = Depends(db)):
    member = session.execute(
        select(Member).where(Member.gym_id == user["gym_id"], Member.id == payload.member_id)
    ).scalar_one_or_none()
    trainer = session.execute(
        select(Staff).where(Staff.gym_id == user["gym_id"], Staff.id == payload.trainer_id)
    ).scalar_one_or_none()
    if not member:
        raise HTTPException(404, "Member not found")
    if not trainer or trainer.role != "trainer":
        raise HTTPException(404, "Trainer not found")
    plan = PTPlan(
        gym_id=user["gym_id"],
        member_id=member.id,
        trainer_id=trainer.id,
        name=payload.name.strip(),
        total_sessions=payload.total_sessions,
        start_date=payload.start_date,
        expiry_date=payload.start_date + timedelta(days=90),
        amount=payload.amount,
    )
    session.add(plan)
    session.commit()
    session.refresh(plan)
    return pt_plan_json(plan, session)


@app.get("/api/pt-plans")
def pt_plans(user=Depends(current_user), session: Session = Depends(db)):
    rows = session.execute(select(PTPlan).where(PTPlan.gym_id == user["gym_id"]).order_by(PTPlan.created_at.desc())).scalars().all()
    return [pt_plan_json(plan, session) for plan in rows]


def pt_plan_json(plan: PTPlan, session: Session):
    member = session.execute(
        select(Member).where(Member.gym_id == plan.gym_id, Member.id == plan.member_id)
    ).scalar_one_or_none()
    trainer = session.execute(
        select(Staff).where(Staff.gym_id == plan.gym_id, Staff.id == plan.trainer_id)
    ).scalar_one_or_none()
    return {
        "id": plan.id,
        "name": plan.name,
        "member_id": plan.member_id,
        "member": member.name if member else "",
        "trainer_id": plan.trainer_id,
        "trainer": trainer.name if trainer else "",
        "total_sessions": plan.total_sessions,
        "completed_sessions": plan.completed_sessions,
        "remaining_sessions": max(0, plan.total_sessions - plan.completed_sessions),
        "start_date": plan.start_date.isoformat(),
        "expiry_date": plan.expiry_date.isoformat(),
        "amount": plan.amount,
        "status": plan.status,
    }


@app.post("/api/pt-plans/{plan_id}/sessions")
def add_pt_session(plan_id: int, payload: PTSessionIn, user=Depends(require_trainer), session: Session = Depends(db)):
    plan = session.execute(
        select(PTPlan).where(
            PTPlan.gym_id == user["gym_id"],
            PTPlan.id == plan_id,
            PTPlan.trainer_id == user["staff"].id,
        )
    ).scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "PT plan not found")
    if plan.completed_sessions >= plan.total_sessions:
        raise HTTPException(409, "All sessions are already completed")
    pt_session = PTSession(
        gym_id=user["gym_id"],
        pt_plan_id=plan.id,
        trainer_id=user["staff"].id,
        session_date=payload.session_date,
        notes=payload.notes.strip(),
    )
    session.add(pt_session)
    plan.completed_sessions += 1
    if plan.completed_sessions >= plan.total_sessions:
        plan.status = "completed"
    session.commit()
    session.refresh(pt_session)
    return {"id": pt_session.id, "session_date": pt_session.session_date.isoformat(), "notes": pt_session.notes}


@app.get("/api/trainer/pt-plans")
def trainer_pt_plans(user=Depends(require_trainer), session: Session = Depends(db)):
    rows = session.execute(
        select(PTPlan).where(PTPlan.gym_id == user["gym_id"], PTPlan.trainer_id == user["staff"].id).order_by(PTPlan.created_at.desc())
    ).scalars().all()
    return [pt_plan_json(plan, session) for plan in rows]


@app.get("/api/member/dashboard")
def member_dashboard(user=Depends(member_auth), session: Session = Depends(db)):
    member = user["member"]
    memberships = session.execute(
        select(Membership).where(Membership.gym_id == member.gym_id, Membership.member_id == member.id).order_by(Membership.start_date.desc())
    ).scalars().all()
    payments = session.execute(
        select(Payment).where(Payment.gym_id == member.gym_id, Payment.member_id == member.id).order_by(Payment.payment_date.desc())
    ).scalars().all()
    pt_plans = session.execute(
        select(PTPlan).where(PTPlan.gym_id == member.gym_id, PTPlan.member_id == member.id).order_by(PTPlan.created_at.desc())
    ).scalars().all()
    membership_history = []
    for item in memberships:
        plan = session.execute(
            select(Plan).where(Plan.gym_id == member.gym_id, Plan.id == item.plan_id)
        ).scalar_one_or_none()
        membership_history.append({
            "plan": plan.name if plan else "",
            "start": item.start_date.isoformat(),
            "expiry": item.expiry_date.isoformat(),
            "active": item.active,
        })
    return {
        "member": {"name": member.name, "email": member.email, "phone": member.phone},
        "gym": {"name": user["gym"].name},
        "memberships": membership_history,
        "payments": [payment_json(payment, session) for payment in payments],
        "pt_plans": [pt_plan_json(plan, session) for plan in pt_plans],
    }


@app.get("/api/reports/csv")
def reports_csv(user=Depends(current_user), session: Session = Depends(db)):
    payments = session.execute(select(Payment).where(Payment.gym_id == user["gym_id"]).order_by(Payment.payment_date)).scalars().all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Payment ID", "Member", "Date", "Total", "Received", "Remaining", "Method", "Status"])
    for p in payments:
        member = session.execute(
            select(Member).where(Member.gym_id == user["gym_id"], Member.id == p.member_id)
        ).scalar_one_or_none()
        writer.writerow([p.id, member.name if member else "", p.payment_date, p.total_amount, p.amount_received, max(0, p.total_amount-p.amount_received), p.method, p.status])
    return StreamingResponse(io.BytesIO(output.getvalue().encode("utf-8")), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=gymflow-report.csv"})


@app.post("/api/demo/reset")
def reset_demo(user=Depends(require_owner), session: Session = Depends(db)):
    gym = session.execute(select(Gym).where(Gym.id == user["gym_id"])).scalar_one_or_none()
    if not gym.demo:
        raise HTTPException(403, "Demo reset is only available in demo mode")
    for model in (PTSession, PTPlan, Reminder, Payment, Membership, Member, Plan, Staff):
        session.execute(model.__table__.delete().where(model.gym_id == gym.id))
    session.commit()
    seed_demo_fresh(session, gym)
    return {"ok": True}


def seed_demo(session: Session):
    credentials = demo_staff_credentials()
    gym = session.execute(select(Gym).where(Gym.name == "FitZone Fitness Studio")).scalar_one_or_none()
    if gym:
        if gym.demo:
            seed_demo_staff(session, gym, credentials)
            session.commit()
        return
    else:
        gym = Gym(name="FitZone Fitness Studio", address="12 Wellness Avenue, Mumbai", phone="+91 98765 43210", demo=True, registration_token="fitzone-demo")
        session.add(gym)
        session.flush()
        seed_demo_staff(session, gym, credentials)
        demo_plans = [
            ("Monthly", 30, 999, "Monthly access"),
            ("Quarterly", 90, 2499, "Three-month membership"),
            ("Half-Yearly", 180, 4499, "Six-month membership"),
            ("Yearly", 365, 7999, "Full-year membership"),
        ]
        plans = []
        for name, days, price, desc in demo_plans:
            plan = Plan(gym_id=gym.id, name=name, duration_days=days, price=price, description=desc, active=True)
            session.add(plan)
            plans.append(plan)
        session.flush()
        first_names = ["Aarav","Vivaan","Aditya","Vihaan","Arjun","Sai","Krishna","Ishaan","Kabir","Reyansh","Ananya","Aadhya","Diya","Ira","Saanvi","Myra","Pari","Navya","Riya","Sara"]
        last_names = ["Sharma","Patel","Singh","Kumar","Mehta","Shah","Joshi","Reddy","Nair","Gupta"]
        today = date.today()
        for i in range(50):
            name = f"{first_names[i % len(first_names)]} {last_names[i % len(last_names)]}"
            member = Member(gym_id=gym.id, name=name, phone=f"98765{10000+i}", email=f"member{i+1}@example.com", consent_whatsapp=i % 4 != 0, status="active")
            session.add(member)
            session.flush()
            plan = plans[i % len(plans)]
            start_offset = [-210,-150,-120,-90,-60,-30,-15,0,0,0][i % 10]
            expiry_offset = [-20,-8,-3,-2,-1,0,2,7,15,30,45,90][i % 12]
            start = today + timedelta(days=start_offset)
            expiry = today + timedelta(days=expiry_offset)
            ms = Membership(gym_id=gym.id, member_id=member.id, plan_id=plan.id, start_date=start, expiry_date=expiry, active=expiry >= today)
            session.add(ms)
            session.flush()
            if i % 6 == 0:
                received, status = 0, "pending"
            elif i % 5 == 0:
                received, status = plan.price / 2, "partial"
            else:
                received, status = plan.price, "paid"
            payment = Payment(gym_id=gym.id, member_id=member.id, membership_id=ms.id, total_amount=plan.price, amount_received=received, payment_date=today-timedelta(days=i%28), method=["Cash","UPI","Card","Bank Transfer"][i%4], status=status)
            session.add(payment)
            if i % 8 == 0:
                session.add(Reminder(gym_id=gym.id, member_id=member.id, template_name="membership_expiry", mode="simulation", status="simulated"))
        session.commit()


def demo_staff_credentials():
    values = {
        "owner_email": DEMO_OWNER_EMAIL,
        "owner_password": DEMO_OWNER_PASSWORD,
        "receptionist_email": DEMO_RECEPTIONIST_EMAIL,
        "receptionist_password": DEMO_RECEPTIONIST_PASSWORD,
    }
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise RuntimeError("ENABLE_DEMO_DATA requires demo owner and receptionist credentials")
    if len(values["owner_password"]) < 12 or len(values["receptionist_password"]) < 12:
        raise RuntimeError("Demo account passwords must be at least 12 characters")
    if values["owner_email"] == values["receptionist_email"] or "@" not in values["owner_email"] or "@" not in values["receptionist_email"]:
        raise RuntimeError("Demo owner and receptionist emails must be valid and different")
    return values


def seed_demo_staff(session: Session, gym: Gym, credentials: dict[str, str]):
    accounts = (
        ("owner", "Rahul Mehta", credentials["owner_email"], credentials["owner_password"]),
        ("receptionist", "Priya Sharma", credentials["receptionist_email"], credentials["receptionist_password"]),
    )
    for role, name, email, password in accounts:
        staff = session.execute(select(Staff).where(Staff.gym_id == gym.id, Staff.role == role).order_by(Staff.id)).scalars().first()
        if staff:
            staff.email = email
            staff.password_hash = hash_password(password)
            staff.active = True
            staff.must_change_password = False
        else:
            session.add(Staff(gym_id=gym.id, name=name, email=email, password_hash=hash_password(password), role=role))


def seed_demo_fresh(session: Session, gym: Gym):
    seed_demo_staff(session, gym, demo_staff_credentials())
    demo_plans = [("Monthly",30,999,"Monthly access"),("Quarterly",90,2499,"Three-month membership"),("Half-Yearly",180,4499,"Six-month membership"),("Yearly",365,7999,"Full-year membership")]
    plans=[]
    for name,days,price,desc in demo_plans:
        p=Plan(gym_id=gym.id,name=name,duration_days=days,price=price,description=desc,active=True); session.add(p); plans.append(p)
    session.flush()
    first_names=["Aarav","Vivaan","Aditya","Vihaan","Arjun","Sai","Krishna","Ishaan","Kabir","Reyansh","Ananya","Aadhya","Diya","Ira","Saanvi","Myra","Pari","Navya","Riya","Sara"]
    last_names=["Sharma","Patel","Singh","Kumar","Mehta","Shah","Joshi","Reddy","Nair","Gupta"]
    today=date.today()
    for i in range(50):
        m=Member(gym_id=gym.id,name=f"{first_names[i%20]} {last_names[i%10]}",phone=f"98765{10000+i}",email=f"member{i+1}@example.com",consent_whatsapp=i%4!=0,status="active"); session.add(m); session.flush()
        p=plans[i%4]; start=today-timedelta(days=[210,150,120,90,60,30,15,0,0,0][i%10]); expiry=today+timedelta(days=[-20,-8,-3,-2,-1,0,2,7,15,30,45,90][i%12])
        ms=Membership(gym_id=gym.id,member_id=m.id,plan_id=p.id,start_date=start,expiry_date=expiry,active=expiry>=today); session.add(ms); session.flush()
        received,status=(0,"pending") if i%6==0 else ((p.price/2,"partial") if i%5==0 else (p.price,"paid"))
        session.add(Payment(gym_id=gym.id,member_id=m.id,membership_id=ms.id,total_amount=p.price,amount_received=received,payment_date=today-timedelta(days=i%28),method=["Cash","UPI","Card","Bank Transfer"][i%4],status=status))
        if i%8==0: session.add(Reminder(gym_id=gym.id,member_id=m.id,template_name="membership_expiry",mode="simulation",status="simulated"))
    session.commit()


@app.on_event("startup")
def startup():
    if len(JWT_SECRET) < 32:
        raise RuntimeError("Set JWT_SECRET to a random value of at least 32 characters")
    if APP_ENV == "production":
        if not SUPER_ADMIN_EMAIL or len(SUPER_ADMIN_PASSWORD) < 12:
            raise RuntimeError("Set SUPER_ADMIN_EMAIL and a SUPER_ADMIN_PASSWORD of at least 12 characters in production")
    with SessionLocal() as session:
        if ENABLE_DEMO_DATA:
            seed_demo(session)
