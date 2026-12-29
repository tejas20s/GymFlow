import os
import csv
import io
import secrets
import socket
import httpx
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
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]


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


def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def hash_password(value: str):
    return pwd_context.hash(value)


def create_token(staff_id: int, gym_id: int, role: str):
    return jwt.encode({"sub": str(staff_id), "gym_id": gym_id, "role": role, "scope": "gym", "exp": datetime.utcnow() + timedelta(days=7)}, JWT_SECRET, algorithm="HS256")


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


app = FastAPI(title="GymFlow API", version="1.0.0")
app.add_middleware(CORS, allow_origins=CORS_ORIGINS, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


class Login(BaseModel):
    email: str
    password: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=128)


class MemberIn(BaseModel):
    name: str = Field(min_length=2)
    phone: str = Field(min_length=7)
    email: str = ""
    plan_id: Optional[int] = None
    start_date: date = Field(default_factory=date.today)
    consent_whatsapp: bool = False


class PlanIn(BaseModel):
    name: str
    duration_days: int = Field(gt=0)
    price: float = Field(ge=0)
    description: str = ""
    active: bool = True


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
    staff = session.execute(select(Staff).where(Staff.email == payload.email.strip().lower())).scalar_one_or_none()
    if not staff or not pwd_context.verify(payload.password, staff.password_hash):
        raise HTTPException(401, "Invalid email or password")
    gym = session.get(Gym, staff.gym_id)
    if not gym or gym.account_status != "active":
        raise HTTPException(403, "This gym account is suspended")
    if gym.demo and not ENABLE_DEMO_DATA:
        raise HTTPException(403, "Demo accounts are disabled")
    return {"token": create_token(staff.id, staff.gym_id, staff.role), "user": {"name": staff.name, "role": staff.role, "gym": gym.name, "gym_id": gym.id, "demo": gym.demo, "must_change_password": staff.must_change_password}}


@app.get("/api/auth/me")
def gym_user(user=Depends(authenticated_user)):
    staff = user["staff"]
    gym = user["gym"]
    return {
        "name": staff.name,
        "role": staff.role,
        "gym": gym.name,
        "gym_id": gym.id,
        "demo": gym.demo,
        "must_change_password": staff.must_change_password,
    }


@app.post("/api/auth/change-password")
def change_password(payload: ChangePasswordIn, user=Depends(authenticated_user), session: Session = Depends(db)):
    staff = user["staff"]
    if not pwd_context.verify(payload.current_password, staff.password_hash):
        raise HTTPException(401, "Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(422, "Choose a new password different from the current password")
    staff.password_hash = hash_password(payload.new_password)
    staff.must_change_password = False
    session.commit()
    return {"ok": True}


@app.post("/api/platform/auth/login")
def platform_login(payload: Login):
    if not SUPER_ADMIN_EMAIL or not SUPER_ADMIN_PASSWORD:
        raise HTTPException(503, "Platform admin access is not configured")
    email_matches = secrets.compare_digest(payload.email.strip().lower(), SUPER_ADMIN_EMAIL)
    password_matches = secrets.compare_digest(payload.password, SUPER_ADMIN_PASSWORD)
    if not email_matches or not password_matches:
        raise HTTPException(401, "Invalid email or password")
    token = jwt.encode(
        {
            "sub": SUPER_ADMIN_EMAIL,
            "scope": "platform_admin",
            "exp": datetime.utcnow() + timedelta(hours=12),
        },
        JWT_SECRET,
        algorithm="HS256",
    )
    return {"token": token, "user": {"email": SUPER_ADMIN_EMAIL}}


@app.get("/api/platform/auth/me")
def platform_user(user=Depends(require_super_admin)):
    return user


def platform_gym_json(gym: Gym, session: Session):
    owner = session.execute(
        select(Staff).where(Staff.gym_id == gym.id, Staff.role == "owner").order_by(Staff.id)
    ).scalars().first()
    member_count = session.execute(
        select(func.count(Member.id)).where(Member.gym_id == gym.id)
    ).scalar_one()
    return {
        "id": gym.id,
        "name": gym.name,
        "account_status": gym.account_status,
        "subscription_plan": gym.subscription_plan,
        "subscription_status": gym.subscription_status,
        "subscription_end_date": gym.subscription_end_date.isoformat() if gym.subscription_end_date else None,
        "registration_token": gym.registration_token,
        "owner_name": owner.name if owner else "",
        "owner_email": owner.email if owner else "",
        "member_count": member_count,
    }


@app.get("/api/platform/gyms")
def platform_gyms(user=Depends(require_super_admin), session: Session = Depends(db)):
    gyms = session.execute(select(Gym).order_by(Gym.id.desc())).scalars().all()
    return [platform_gym_json(gym, session) for gym in gyms]


@app.post("/api/platform/gyms", status_code=201)
def platform_create_gym(payload: PlatformGymCreateIn, user=Depends(require_super_admin), session: Session = Depends(db)):
    gym_name = payload.gym_name.strip()
    owner_name = payload.owner_name.strip()
    owner_email = payload.owner_email.strip().lower()
    if not gym_name or not owner_name or "@" not in owner_email or any(ch.isspace() for ch in owner_email):
        raise HTTPException(422, "Enter a valid gym name, owner name, and email address")
    if session.execute(select(Staff.id).where(Staff.email == owner_email)).scalar_one_or_none():
        raise HTTPException(409, "An account already uses this email address")

    gym = Gym(
        name=gym_name,
        demo=False,
        registration_token=secrets.token_urlsafe(18),
        account_status="active",
        subscription_plan=payload.subscription_plan.strip(),
        subscription_status=payload.subscription_status,
        subscription_end_date=payload.subscription_end_date,
    )
    session.add(gym)
    session.flush()
    session.add(
        Staff(
            gym_id=gym.id,
            name=owner_name,
            email=owner_email,
            password_hash=hash_password(payload.owner_password),
            role="owner",
            must_change_password=True,
        )
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "An account already uses this email address")
    session.refresh(gym)
    return platform_gym_json(gym, session)


@app.put("/api/platform/gyms/{gym_id}")
def platform_update_gym(gym_id: int, payload: PlatformGymUpdateIn, user=Depends(require_super_admin), session: Session = Depends(db)):
    gym = session.get(Gym, gym_id)
    if not gym:
        raise HTTPException(404, "Gym not found")
    gym.account_status = payload.account_status
    gym.subscription_plan = payload.subscription_plan.strip()
    gym.subscription_status = payload.subscription_status
    gym.subscription_end_date = payload.subscription_end_date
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
    ms = session.execute(select(Membership).where(Membership.member_id == member.id).order_by(Membership.start_date.desc())).scalars().first()
    plan = session.get(Plan, ms.plan_id) if ms else None
    today = date.today()
    status = "pending"
    if ms:
        status = "expired" if ms.expiry_date < today else ("expiring" if ms.expiry_date <= today + timedelta(days=3) else "active")
    pays = session.execute(select(Payment).where(Payment.member_id == member.id)).scalars().all()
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
        plan = session.get(Plan, payload.plan_id)
        if not plan or plan.gym_id != user["gym_id"]:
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
    memberships = session.execute(select(Membership).where(Membership.member_id == member_id).order_by(Membership.start_date.desc())).scalars().all()
    payments = session.execute(select(Payment).where(Payment.member_id == member_id).order_by(Payment.payment_date.desc())).scalars().all()
    reminders = session.execute(select(Reminder).where(Reminder.member_id == member_id).order_by(Reminder.sent_at.desc())).scalars().all()
    history = [{"plan": session.get(Plan, m.plan_id).name if session.get(Plan, m.plan_id) else "-", "start": m.start_date.isoformat(), "expiry": m.expiry_date.isoformat()} for m in memberships]
    return {"member": member_json(member, session), "memberships": history, "payments": [payment_json(p, session) for p in payments], "reminders": [{"template": r.template_name, "status": r.status, "mode": r.mode, "sent_at": r.sent_at.isoformat()} for r in reminders]}


@app.delete("/api/members/{member_id}")
def archive_member(member_id: int, user=Depends(current_user), session: Session = Depends(db)):
    member = session.get(Member, member_id)
    if not member or member.gym_id != user["gym_id"]:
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
    member = session.get(Member, p.member_id)
    remaining = max(0, p.total_amount - p.amount_received)
    return {"id": p.id, "member": member.name if member else "-", "member_id": p.member_id, "total": p.total_amount, "received": p.amount_received, "remaining": remaining, "date": p.payment_date.isoformat(), "method": p.method, "reference": p.reference, "status": p.status}


@app.post("/api/payments")
def add_payment(payload: PaymentIn, user=Depends(current_user), session: Session = Depends(db)):
    member = session.get(Member, payload.member_id)
    if not member or member.gym_id != user["gym_id"]:
        raise HTTPException(404, "Member not found")
    if payload.amount_received > payload.total_amount:
        raise HTTPException(422, "Amount received cannot exceed total amount")
    status = "paid" if payload.amount_received >= payload.total_amount else ("partial" if payload.amount_received > 0 else "pending")
    payment_data = payload.model_dump()
    payment_data.update(gym_id=user["gym_id"], status=status)
    payment = Payment(**payment_data)
    session.add(payment)
    if status in ("paid", "partial") and not member.status == "active":
        member.status = "active"
    session.commit()
    session.refresh(payment)
    return payment_json(payment, session)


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
    gym = session.get(Gym, user["gym_id"])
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
        ms = session.execute(select(Membership).where(Membership.member_id == m.id).order_by(Membership.start_date.desc())).scalars().first()
        if ms:
            days = (ms.expiry_date - today).days
            category = "expired" if days < 0 else ("today" if days == 0 else ("tomorrow" if days == 1 else ("soon" if days <= 3 else "renewed")))
            result.append({"id": m.id, "name": m.name, "phone": m.phone, "expiry": ms.expiry_date.isoformat(), "days": days, "category": category})
    return result


@app.post("/api/members/{member_id}/remind")
def remind_member(member_id: int, user=Depends(current_user), session: Session = Depends(db)):
    member = session.get(Member, member_id)
    if not member or member.gym_id != user["gym_id"]:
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


def send_whatsapp_reminder(session: Session, gym_id: int, member: Member):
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
        .where(Membership.member_id == member.id)
        .order_by(Membership.start_date.desc())
    ).scalars().first()
    expiry_date = ms.expiry_date.isoformat() if ms else ""

    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    duplicate = session.execute(
        select(Reminder).where(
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
    payload = {
        "messaging_product": "whatsapp",
        "to": destination,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": language},
            "components": [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": member.name},
                        {"type": "text", "text": expiry_date},
                    ],
                }
            ],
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
            .where(Membership.member_id == member.id)
            .order_by(Membership.start_date.desc())
        ).scalars().first()
        if not membership or membership.expiry_date != today + timedelta(days=3):
            continue
        try:
            result = send_whatsapp_reminder(session, user["gym_id"], member)
            processed.append({"member_id": member.id, **result})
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


@app.post("/api/registration/{token}")
def submit_registration(token: str, payload: MemberIn, session: Session = Depends(db)):
    gym = session.execute(select(Gym).where(Gym.registration_token == token)).scalar_one_or_none()
    if not gym or gym.account_status != "active" or (gym.demo and not ENABLE_DEMO_DATA):
        raise HTTPException(404, "Registration link not found")
    duplicate = session.execute(select(Member).where(Member.gym_id == gym.id, Member.phone == payload.phone, Member.archived == False)).scalar_one_or_none()
    if duplicate:
        raise HTTPException(409, "A member with this mobile number is already registered")
    member = Member(gym_id=gym.id, name=payload.name.strip(), phone=payload.phone.strip(), email=payload.email.strip(), consent_whatsapp=payload.consent_whatsapp, status="pending")
    session.add(member)
    session.flush()
    if payload.plan_id:
        plan = session.get(Plan, payload.plan_id)
        if not plan or plan.gym_id != gym.id:
            raise HTTPException(404, "Plan not found")
        ms = Membership(gym_id=gym.id, member_id=member.id, plan_id=plan.id, start_date=payload.start_date, expiry_date=payload.start_date + timedelta(days=plan.duration_days - 1))
        session.add(ms)
    session.commit()
    return {"ok": True, "message": "Registration submitted successfully. Reception staff will verify membership and payment."}


@app.get("/api/staff")
def staff(user=Depends(require_owner), session: Session = Depends(db)):
    rows = session.execute(select(Staff).where(Staff.gym_id == user["gym_id"])).scalars().all()
    return [{"id": s.id, "name": s.name, "email": s.email, "role": s.role, "active": s.active} for s in rows]


@app.get("/api/reports/csv")
def reports_csv(user=Depends(current_user), session: Session = Depends(db)):
    payments = session.execute(select(Payment).where(Payment.gym_id == user["gym_id"]).order_by(Payment.payment_date)).scalars().all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Payment ID", "Member", "Date", "Total", "Received", "Remaining", "Method", "Status"])
    for p in payments:
        member = session.get(Member, p.member_id)
        writer.writerow([p.id, member.name if member else "", p.payment_date, p.total_amount, p.amount_received, max(0, p.total_amount-p.amount_received), p.method, p.status])
    return StreamingResponse(io.BytesIO(output.getvalue().encode("utf-8")), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=gymflow-report.csv"})


@app.post("/api/demo/reset")
def reset_demo(user=Depends(require_owner), session: Session = Depends(db)):
    gym = session.get(Gym, user["gym_id"])
    if not gym.demo:
        raise HTTPException(403, "Demo reset is only available in demo mode")
    for model in (Reminder, Payment, Membership, Member, Plan, Staff):
        session.execute(model.__table__.delete().where(model.gym_id == gym.id))
    session.commit()
    seed_demo_fresh(session, gym)
    return {"ok": True}


def seed_demo(session: Session):
    credentials = demo_staff_credentials()
    gym = session.execute(
        select(Gym).where(
            or_(
                Gym.name == "FitZone Fitness Studio",
                Gym.registration_token == "fitzone-demo",
            )
        )
    ).scalar_one_or_none()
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
        raise RuntimeError(
            "ENABLE_DEMO_DATA requires DEMO_OWNER_EMAIL, DEMO_OWNER_PASSWORD, "
            "DEMO_RECEPTIONIST_EMAIL, and DEMO_RECEPTIONIST_PASSWORD"
        )
    if len(values["owner_password"]) < 12 or len(values["receptionist_password"]) < 12:
        raise RuntimeError("Demo account passwords must be at least 12 characters")
    if values["owner_email"] == values["receptionist_email"]:
        raise RuntimeError("Demo owner and receptionist emails must be different")
    if "@" not in values["owner_email"] or "@" not in values["receptionist_email"]:
        raise RuntimeError("Demo account email addresses must be valid")
    return values


def seed_demo_staff(session: Session, gym: Gym, credentials: dict[str, str]):
    accounts = (
        ("owner", "Rahul Mehta", credentials["owner_email"], credentials["owner_password"]),
        ("receptionist", "Priya Sharma", credentials["receptionist_email"], credentials["receptionist_password"]),
    )
    for role, name, email, password in accounts:
        staff = session.execute(
            select(Staff).where(Staff.gym_id == gym.id, Staff.role == role).order_by(Staff.id)
        ).scalars().first()
        if staff:
            staff.email = email
            staff.password_hash = hash_password(password)
            staff.active = True
            staff.must_change_password = False
        else:
            session.add(
                Staff(
                    gym_id=gym.id,
                    name=name,
                    email=email,
                    password_hash=hash_password(password),
                    role=role,
                )
            )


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
