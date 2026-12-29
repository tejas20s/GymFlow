import os
import secrets
import sqlite3
import unittest
import uuid

from fastapi.testclient import TestClient

DATABASE_NAME = f"gymflow_platform_{uuid.uuid4().hex}"
DATABASE_URI = f"file:{DATABASE_NAME}?mode=memory&cache=shared"
os.environ["DATABASE_URL"] = f"sqlite:///{DATABASE_URI}&uri=true"
os.environ["APP_ENV"] = "test"
os.environ["ENABLE_DEMO_DATA"] = "false"
os.environ["JWT_SECRET"] = secrets.token_hex(32)
TEST_ADMIN_EMAIL = f"platform-{uuid.uuid4().hex}@example.test"
TEST_ADMIN_PASSWORD = secrets.token_urlsafe(24)
os.environ["SUPER_ADMIN_EMAIL"] = TEST_ADMIN_EMAIL
os.environ["SUPER_ADMIN_PASSWORD"] = TEST_ADMIN_PASSWORD

import app


class PlatformSaasTests(unittest.TestCase):
    def setUp(self):
        self.client_context = TestClient(app.app)
        self.client = self.client_context.__enter__()
        response = self.client.post(
            "/api/platform/auth/login",
            json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
        )
        self.assertEqual(response.status_code, 200)
        self.admin_headers = {"Authorization": f"Bearer {response.json()['token']}"}
        self.suffix = uuid.uuid4().hex

    def tearDown(self):
        self.client_context.__exit__(None, None, None)

    def create_gym(self, name: str, email: str, password: str):
        response = self.client.post(
            "/api/platform/gyms",
            headers=self.admin_headers,
            json={
                "gym_name": name,
                "owner_name": "Gym Owner",
                "owner_email": email,
                "owner_password": password,
                "subscription_plan": "Starter",
                "subscription_status": "trial",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_gym_accounts_are_isolated_and_can_be_suspended(self):
        temporary_password = secrets.token_urlsafe(24)
        first_email = f"one-{self.suffix}@example.test"
        second_email = f"two-{self.suffix}@example.test"
        first = self.create_gym("Gym One", first_email, temporary_password)
        second = self.create_gym("Gym Two", second_email, temporary_password)
        self.assertNotEqual(first["registration_token"], second["registration_token"])

        first_login = self.client.post("/api/auth/login", json={"email": first_email, "password": temporary_password})
        second_login = self.client.post("/api/auth/login", json={"email": second_email, "password": temporary_password})
        self.assertEqual(first_login.status_code, 200)
        self.assertEqual(second_login.status_code, 200)
        first_token = first_login.json()["token"]
        second_token = second_login.json()["token"]
        first_headers = {"Authorization": f"Bearer {first_token}"}
        second_headers = {"Authorization": f"Bearer {second_token}"}

        self.assertEqual(self.client.get("/api/dashboard", headers=second_headers).status_code, 403)
        response = self.client.post(
            "/api/auth/change-password",
            headers=first_headers,
            json={"current_password": temporary_password, "new_password": secrets.token_urlsafe(24)},
        )
        self.assertEqual(response.status_code, 200)
        first_headers = {"Authorization": f"Bearer {response.json()['token']}"}
        response = self.client.post(
            "/api/auth/change-password",
            headers=second_headers,
            json={"current_password": temporary_password, "new_password": secrets.token_urlsafe(24)},
        )
        self.assertEqual(response.status_code, 200)
        second_headers = {"Authorization": f"Bearer {response.json()['token']}"}
        response = self.client.post(
            "/api/members",
            headers=first_headers,
            json={"name": "First Gym Member", "phone": "9876543210"},
        )
        self.assertEqual(response.status_code, 200)
        member_id = response.json()["id"]
        self.assertEqual(self.client.get(f"/api/members/{member_id}", headers=second_headers).status_code, 404)

        update = self.client.put(
            f"/api/platform/gyms/{first['id']}",
            headers=self.admin_headers,
            json={
                "account_status": "suspended",
                "subscription_plan": "Starter",
                "subscription_status": "past_due",
                "subscription_end_date": None,
            },
        )
        self.assertEqual(update.status_code, 200)
        self.assertEqual(self.client.get("/api/dashboard", headers=first_headers).status_code, 403)
        self.assertEqual(self.client.get("/api/dashboard", headers=second_headers).status_code, 200)

    def test_public_registration_supports_cash_payment_selection(self):
        temporary_password = secrets.token_urlsafe(24)
        owner_email = f"cash-{self.suffix}@example.test"
        gym = self.create_gym("Cash Registration Gym", owner_email, temporary_password)
        with app.SessionLocal() as session:
            plan = app.Plan(
                gym_id=gym["id"],
                name="Monthly",
                duration_days=30,
                price=499,
                active=True,
            )
            session.add(plan)
            session.commit()
            plan_id = plan.id

        response = self.client.post(
            f"/api/registration/{gym['registration_token']}",
            json={
                "name": "Cash Member",
                "phone": "9876501234",
                "email": "cash.member@example.test",
                "plan_id": plan_id,
                "start_date": "2026-12-29",
                "consent_whatsapp": False,
                "payment_method": "cash",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["payment_method"], "cash")
        self.assertEqual(payload["receipt"]["status"], "skipped")

        with app.SessionLocal() as session:
            payment = session.execute(
                app.select(app.Payment).where(app.Payment.member_id == payload["member_id"])
            ).scalar_one()
            self.assertEqual(payment.status, "pending")
            self.assertEqual(payment.method, "Pending")

    def test_public_registration_can_start_a_cash_renewal_on_payment_date(self):
        temporary_password = secrets.token_urlsafe(24)
        owner_email = f"public-renew-{self.suffix}@example.test"
        gym = self.create_gym("Public Renewal Gym", owner_email, temporary_password)
        with app.SessionLocal() as session:
            plan = app.Plan(
                gym_id=gym["id"],
                name="Monthly",
                duration_days=30,
                price=499,
                active=True,
            )
            session.add(plan)
            session.flush()
            member = app.Member(
                gym_id=gym["id"],
                name="Renewing Public Member",
                phone="9876503333",
                email="renew@example.test",
            )
            session.add(member)
            session.flush()
            old_membership = app.Membership(
                gym_id=gym["id"],
                member_id=member.id,
                plan_id=plan.id,
                start_date=app.date(2026, 11, 18),
                expiry_date=app.date(2026, 12, 18),
                active=True,
            )
            session.add(old_membership)
            session.commit()
            plan_id = plan.id
            member_id = member.id

        renewal_token = app.jwt.encode(
            {
                "sub": str(member_id),
                "gym_id": gym["id"],
                "scope": "renewal",
                "exp": app.datetime.utcnow() + app.timedelta(minutes=15),
            },
            app.JWT_SECRET,
            algorithm="HS256",
        )

        response = self.client.post(
            f"/api/registration/{gym['registration_token']}",
            json={
                "name": "Renewing Public Member",
                "phone": "9876503333",
                "email": "renew@example.test",
                "plan_id": plan_id,
                "start_date": "2026-12-18",
                "consent_whatsapp": False,
                "payment_method": "cash",
                "renew_existing": True,
                "renewal_token": renewal_token,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertGreater(payload["member_id"], 0)
        with app.SessionLocal() as session:
            memberships = session.execute(
                app.select(app.Membership).where(app.Membership.gym_id == gym["id"])
            ).scalars().all()
            self.assertEqual(len(memberships), 2)
            new_membership = max(memberships, key=lambda item: item.id)
            self.assertEqual(new_membership.start_date, app.date.today())
            self.assertEqual(new_membership.expiry_date, app.date.today() + app.timedelta(days=29))
            self.assertFalse(new_membership.active)

    def test_public_renewal_otp_requires_email_verification_and_one_time_token(self):
        temporary_password = secrets.token_urlsafe(24)
        owner_email = f"otp-owner-{self.suffix}@example.test"
        gym = self.create_gym("OTP Gym", owner_email, temporary_password)
        with app.SessionLocal() as session:
            member = app.Member(
                gym_id=gym["id"],
                name="OTP Member",
                phone="9876507777",
                email=f"otp-member-{self.suffix}@example.test",
            )
            session.add(member)
            session.commit()
            member_email = member.email

        original_randbelow = app.secrets.randbelow
        original_sender = app.send_otp_email
        app.secrets.randbelow = lambda limit: 123456
        app.send_otp_email = lambda *args, **kwargs: True
        try:
            request = self.client.post(
                f"/api/registration/{gym['registration_token']}/renewal/otp",
                json={"phone": "9876507777", "email": member_email},
            )
            self.assertEqual(request.status_code, 200, request.text)
            verify = self.client.post(
                f"/api/registration/{gym['registration_token']}/renewal/verify",
                json={"phone": "9876507777", "email": member_email, "code": "223456"},
            )
            self.assertEqual(verify.status_code, 200, verify.text)
            self.assertEqual(verify.json()["ok"], True)
        finally:
            app.secrets.randbelow = original_randbelow
            app.send_otp_email = original_sender

    def test_owner_can_create_trainer_and_assign_member_to_pt_plan(self):
        temporary_password = secrets.token_urlsafe(24)
        owner_email = f"pt-owner-{self.suffix}@example.test"
        gym = self.create_gym("PT Gym", owner_email, temporary_password)
        login = self.client.post(
            "/api/auth/login",
            json={"email": owner_email, "password": temporary_password},
        )
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        password_change = self.client.post(
                "/api/auth/change-password",
                headers=headers,
                json={
                    "current_password": temporary_password,
                    "new_password": secrets.token_urlsafe(24),
                },
            )
        self.assertEqual(password_change.status_code, 200)
        headers = {"Authorization": f"Bearer {password_change.json()['token']}"}

        trainer_password = secrets.token_urlsafe(24)
        trainer_response = self.client.post(
            "/api/staff",
            headers=headers,
            json={
                "name": "PT Trainer",
                "email": f"trainer-{self.suffix}@example.test",
                "password": trainer_password,
            },
        )
        self.assertEqual(trainer_response.status_code, 200, trainer_response.text)
        trainer_id = trainer_response.json()["id"]

        member_response = self.client.post(
            "/api/members",
            headers=headers,
            json={
                "name": "PT Member",
                "phone": "9876504444",
                "email": f"pt-member-{self.suffix}@example.test",
            },
        )
        self.assertEqual(member_response.status_code, 200)
        member_id = member_response.json()["id"]

        pt_response = self.client.post(
            "/api/pt-plans",
            headers=headers,
            json={
                "member_id": member_id,
                "trainer_id": trainer_id,
                "name": "12 Session PT",
                "total_sessions": 12,
                "start_date": "2026-12-29",
                "amount": 4999,
            },
        )
        self.assertEqual(pt_response.status_code, 200, pt_response.text)
        plan_id = pt_response.json()["id"]

        trainer_login = self.client.post(
            "/api/auth/login",
            json={
                "email": f"trainer-{self.suffix}@example.test",
                "password": trainer_password,
            },
        )
        self.assertEqual(trainer_login.status_code, 200)
        trainer_token = trainer_login.json()["token"]
        trainer_headers = {"Authorization": f"Bearer {trainer_token}"}
        change_trainer_password = self.client.post(
            "/api/auth/change-password",
            headers=trainer_headers,
            json={
                "current_password": trainer_password,
                "new_password": secrets.token_urlsafe(24),
            },
        )
        self.assertEqual(change_trainer_password.status_code, 200)
        trainer_headers = {"Authorization": f"Bearer {change_trainer_password.json()['token']}"}
        session_response = self.client.post(
            f"/api/pt-plans/{plan_id}/sessions",
            headers=trainer_headers,
            json={"session_date": "2026-12-29", "notes": "First session completed"},
        )
        self.assertEqual(session_response.status_code, 200, session_response.text)
        trainer_plans = self.client.get("/api/trainer/pt-plans", headers=trainer_headers)
        self.assertEqual(trainer_plans.json()[0]["completed_sessions"], 1)

    def test_gym_creation_reports_welcome_email_status_without_exposing_password(self):
        temporary_password = secrets.token_urlsafe(24)
        email = f"welcome-{self.suffix}@example.test"
        response = self.client.post(
            "/api/platform/gyms",
            headers=self.admin_headers,
            json={
                "gym_name": "Welcome Email Gym",
                "owner_name": "Gym Owner",
                "owner_email": email,
                "owner_password": temporary_password,
                "subscription_plan": "Starter",
                "subscription_status": "trial",
            },
        )
        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertIn("owner_welcome_email", payload)
        self.assertFalse(payload["owner_welcome_email"]["sent"])
        self.assertNotIn(temporary_password, str(payload))

    def test_payment_receipt_email_reports_missing_member_email(self):
        temporary_password = secrets.token_urlsafe(24)
        owner_email = f"receipt-{self.suffix}@example.test"
        gym = self.create_gym("Receipt Email Gym", owner_email, temporary_password)
        with app.SessionLocal() as session:
            gym_row = session.get(app.Gym, gym["id"])
            plan = app.Plan(gym_id=gym_row.id, name="Monthly", duration_days=30, price=499, active=True)
            session.add(plan)
            session.flush()
            member = app.Member(
                gym_id=gym_row.id,
                name="No Email Member",
                phone="9876501122",
                email="",
            )
            session.add(member)
            session.flush()
            payment = app.Payment(
                gym_id=gym_row.id,
                member_id=member.id,
                total_amount=499,
                amount_received=499,
                payment_date=app.date.today(),
                method="Cash",
                reference="CASH-1",
                status="paid",
            )
            session.add(payment)
            session.commit()
            result = app.send_payment_receipt_email(session, gym_row.id, member, payment)
        self.assertFalse(result["sent"])
        self.assertEqual(result["reason"], "member_email_missing")

    def test_member_can_activate_and_read_member_portal(self):
        temporary_password = secrets.token_urlsafe(24)
        owner_email = f"member-owner-{self.suffix}@example.test"
        gym = self.create_gym("Member Portal Gym", owner_email, temporary_password)
        other_gym = self.create_gym(
            "Duplicate Member Email Gym",
            f"duplicate-owner-{self.suffix}@example.test",
            secrets.token_urlsafe(24),
        )
        with app.SessionLocal() as session:
            member = app.Member(
                gym_id=gym["id"],
                name="Portal Member",
                phone="9876505555",
                email=f"portal-member-{self.suffix}@example.test",
                password_hash=None,
            )
            duplicate_member = app.Member(
                gym_id=other_gym["id"],
                name="Same Email, Other Tenant",
                phone="9876506666",
                email=f"portal-member-{self.suffix}@example.test",
                password_hash=app.hash_password(secrets.token_urlsafe(24)),
            )
            session.add_all([member, duplicate_member])
            session.commit()
            email = member.email
            phone = member.phone

        member_password = secrets.token_urlsafe(24)
        original_randbelow = app.secrets.randbelow
        original_sender = app.send_otp_email
        app.secrets.randbelow = lambda limit: 123456
        app.send_otp_email = lambda *args, **kwargs: True
        try:
            setup = self.client.post(
                "/api/member/auth/setup/request",
                json={
                    "registration_token": gym["registration_token"],
                    "phone": phone,
                    "email": email,
                },
            )
            self.assertEqual(setup.status_code, 200, setup.text)
            invalid_setup = self.client.post(
                "/api/member/auth/setup/verify",
                json={
                    "registration_token": gym["registration_token"],
                    "phone": phone,
                    "email": email,
                    "code": "123456",
                    "password": member_password,
                },
            )
            self.assertEqual(invalid_setup.status_code, 400)
            valid_setup = self.client.post(
                "/api/member/auth/setup/verify",
                json={
                    "registration_token": gym["registration_token"],
                    "phone": phone,
                    "email": email,
                    "code": "223456",
                    "password": member_password,
                },
            )
            self.assertEqual(valid_setup.status_code, 200, valid_setup.text)
            replay = self.client.post(
                "/api/member/auth/setup/verify",
                json={
                    "registration_token": gym["registration_token"],
                    "phone": phone,
                    "email": email,
                    "code": "223456",
                    "password": member_password,
                },
            )
            self.assertEqual(replay.status_code, 400)
        finally:
            app.secrets.randbelow = original_randbelow
            app.send_otp_email = original_sender

        self.assertEqual(
            self.client.post(
                "/api/member/auth/setup",
                json={"email": email, "password": secrets.token_urlsafe(24)},
            ).status_code,
            404,
        )
        login = self.client.post(
            "/api/member/auth/login",
            json={
                "registration_token": gym["registration_token"],
                "email": email,
                "password": member_password,
            },
        )
        self.assertEqual(login.status_code, 200)
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        dashboard = self.client.get("/api/member/dashboard", headers=headers)
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.json()["member"]["name"], "Portal Member")
        wrong_tenant_login = self.client.post(
            "/api/member/auth/login",
            json={
                "registration_token": other_gym["registration_token"],
                "email": email,
                "password": member_password,
            },
        )
        self.assertEqual(wrong_tenant_login.status_code, 401)

    def test_staff_password_reset_uses_a_staff_scoped_challenge(self):
        temporary_password = secrets.token_urlsafe(24)
        owner_email = f"staff-reset-{self.suffix}@example.test"
        gym = self.create_gym("Staff Reset Gym", owner_email, temporary_password)
        with app.SessionLocal() as session:
            staff = session.execute(
                app.select(app.Staff).where(app.Staff.email == owner_email)
            ).scalar_one()
            member_max_id = session.execute(app.select(app.func.max(app.Member.id))).scalar_one() or 0
            while staff.id <= member_max_id:
                staff = app.Staff(
                    gym_id=gym["id"],
                    name="Reset Staff",
                    email=f"reset-{uuid.uuid4().hex}@example.test",
                    password_hash=app.hash_password(secrets.token_urlsafe(24)),
                    role="receptionist",
                )
                session.add(staff)
                session.flush()
            staff_id = staff.id
            other_gym = app.Gym(name="Collision Tenant")
            session.add(other_gym)
            session.flush()
            member = app.Member(
                id=staff_id,
                gym_id=other_gym.id,
                name="Collision Member",
                phone="9876502222",
                email=f"collision-{self.suffix}@example.test",
            )
            session.add(member)
            session.commit()
            reset_email = staff.email
            member_id = member.id

        self.assertEqual(member.id, staff_id)
        original_randbelow = app.secrets.randbelow
        original_sender = app.send_otp_email
        app.secrets.randbelow = lambda limit: 123456
        app.send_otp_email = lambda *args, **kwargs: True
        try:
            request = self.client.post(
                "/api/auth/password-reset/request",
                json={"email": reset_email},
            )
            self.assertEqual(request.status_code, 200)
            with app.SessionLocal() as session:
                staff_challenges = session.execute(
                    app.select(app.StaffOTPChallenge).where(
                        app.StaffOTPChallenge.staff_id == staff_id,
                        app.StaffOTPChallenge.gym_id == gym["id"],
                    )
                ).scalars().all()
                member_challenges = session.execute(
                    app.select(app.OTPChallenge).where(
                        app.OTPChallenge.gym_id == gym["id"],
                        app.OTPChallenge.member_id == member_id,
                        app.OTPChallenge.purpose == "staff_password_reset",
                    )
                ).scalars().all()
            self.assertEqual(len(staff_challenges), 1)
            self.assertEqual(member_challenges, [])
            reset = self.client.post(
                "/api/auth/password-reset/verify",
                json={
                    "email": reset_email,
                    "code": "223456",
                    "new_password": secrets.token_urlsafe(24),
                },
            )
            self.assertEqual(reset.status_code, 200, reset.text)
        finally:
            app.secrets.randbelow = original_randbelow
            app.send_otp_email = original_sender

    def test_member_payment_and_trainer_ids_cannot_cross_gym_boundaries(self):
        first_owner_email = f"isolation-one-{self.suffix}@example.test"
        second_owner_email = f"isolation-two-{self.suffix}@example.test"
        owner_password = secrets.token_urlsafe(24)
        first = self.create_gym("Isolation Gym One", first_owner_email, owner_password)
        second = self.create_gym("Isolation Gym Two", second_owner_email, owner_password)

        def owner_headers(email):
            login = self.client.post("/api/auth/login", json={"email": email, "password": owner_password})
            self.assertEqual(login.status_code, 200, login.text)
            changed = self.client.post(
                "/api/auth/change-password",
                headers={"Authorization": f"Bearer {login.json()['token']}"},
                json={"current_password": owner_password, "new_password": secrets.token_urlsafe(24)},
            )
            self.assertEqual(changed.status_code, 200, changed.text)
            return {"Authorization": f"Bearer {changed.json()['token']}"}

        first_headers = owner_headers(first_owner_email)
        second_headers = owner_headers(second_owner_email)
        first_member = self.client.post(
            "/api/members",
            headers=first_headers,
            json={"name": "First Tenant Member", "phone": "9876501111"},
        ).json()
        second_member = self.client.post(
            "/api/members",
            headers=second_headers,
            json={"name": "Second Tenant Member", "phone": "9876501112"},
        ).json()

        with app.SessionLocal() as session:
            first_plan = app.Plan(gym_id=first["id"], name="First Plan", duration_days=30, price=499)
            second_plan = app.Plan(gym_id=second["id"], name="Second Plan", duration_days=30, price=499)
            first_trainer = app.Staff(
                gym_id=first["id"],
                name="First Trainer",
                email=f"trainer-one-{self.suffix}@example.test",
                password_hash=app.hash_password(secrets.token_urlsafe(24)),
                role="trainer",
                must_change_password=False,
            )
            second_trainer = app.Staff(
                gym_id=second["id"],
                name="Second Trainer",
                email=f"trainer-two-{self.suffix}@example.test",
                password_hash=app.hash_password(secrets.token_urlsafe(24)),
                role="trainer",
                must_change_password=False,
            )
            session.add_all([first_plan, second_plan, first_trainer, second_trainer])
            session.flush()
            first_membership = app.Membership(
                gym_id=first["id"],
                member_id=first_member["id"],
                plan_id=first_plan.id,
                start_date=app.date.today(),
                expiry_date=app.date.today() + app.timedelta(days=29),
            )
            second_pt_plan = app.PTPlan(
                gym_id=second["id"],
                member_id=second_member["id"],
                trainer_id=second_trainer.id,
                name="Tenant Two PT",
                total_sessions=4,
                completed_sessions=0,
                start_date=app.date.today(),
                expiry_date=app.date.today() + app.timedelta(days=90),
                amount=1000,
            )
            session.add_all([first_membership, second_pt_plan])
            session.commit()
            first_membership_id = first_membership.id
            second_plan_id = second_plan.id
            second_pt_plan_id = second_pt_plan.id
            first_trainer_email = first_trainer.email

        self.assertEqual(
            self.client.get(f"/api/members/{first_member['id']}", headers=second_headers).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/api/members/{first_member['id']}/renew",
                headers=second_headers,
                json={
                    "plan_id": second_plan_id,
                    "renewal_date": app.date.today().isoformat(),
                    "amount_received": 499,
                    "payment_method": "Cash",
                },
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/payments",
                headers=second_headers,
                json={
                    "member_id": first_member["id"],
                    "total_amount": 499,
                    "amount_received": 499,
                    "method": "Cash",
                },
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/payments",
                headers=second_headers,
                json={
                    "member_id": second_member["id"],
                    "membership_id": first_membership_id,
                    "total_amount": 499,
                    "amount_received": 499,
                    "method": "Cash",
                },
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/pt-plans",
                headers=second_headers,
                json={
                    "member_id": first_member["id"],
                    "trainer_id": 1,
                    "name": "Cross-tenant PT",
                    "total_sessions": 4,
                    "amount": 1000,
                },
            ).status_code,
            404,
        )

        def trainer_headers(email):
            login = self.client.post(
                "/api/auth/login",
                json={"email": email, "password": owner_password},
            )
            self.assertEqual(login.status_code, 200, login.text)
            return {"Authorization": f"Bearer {login.json()['token']}"}

        with app.SessionLocal() as session:
            first_trainer_row = session.execute(
                app.select(app.Staff).where(app.Staff.email == first_trainer_email)
            ).scalar_one()
            first_trainer_row.password_hash = app.hash_password(owner_password)
            session.commit()
        first_trainer_auth = trainer_headers(first_trainer_email)
        self.assertEqual(
            self.client.post(
                f"/api/pt-plans/{second_pt_plan_id}/sessions",
                headers=first_trainer_auth,
                json={"session_date": app.date.today().isoformat(), "notes": "should not persist"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/api/pt-plans", headers=first_headers).json(),
            [],
        )

    def test_member_renewal_starts_on_selected_date_and_keeps_history(self):
        temporary_password = secrets.token_urlsafe(24)
        owner_email = f"renew-{self.suffix}@example.test"
        gym = self.create_gym("Renewal Gym", owner_email, temporary_password)
        login = self.client.post(
            "/api/auth/login",
            json={"email": owner_email, "password": temporary_password},
        )
        self.assertEqual(login.status_code, 200)
        token = login.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        response = self.client.post(
            "/api/auth/change-password",
            headers=headers,
            json={
                "current_password": temporary_password,
                "new_password": secrets.token_urlsafe(24),
            },
        )
        self.assertEqual(response.status_code, 200)
        headers = {"Authorization": f"Bearer {response.json()['token']}"}

        with app.SessionLocal() as session:
            plan = app.Plan(
                gym_id=gym["id"],
                name="Monthly",
                duration_days=30,
                price=499,
                active=True,
            )
            session.add(plan)
            session.commit()
            plan_id = plan.id

        member_response = self.client.post(
            "/api/members",
            headers=headers,
            json={
                "name": "Renewing Member",
                "phone": "9876509876",
                "plan_id": plan_id,
                "start_date": "2026-12-18",
            },
        )
        self.assertEqual(member_response.status_code, 200)
        member_id = member_response.json()["id"]
        renewal = self.client.post(
            f"/api/members/{member_id}/renew",
            headers=headers,
            json={
                "plan_id": plan_id,
                "renewal_date": "2026-12-21",
                "amount_received": 499,
                "payment_method": "Cash",
                "reference": "receipt-1",
            },
        )
        self.assertEqual(renewal.status_code, 200, renewal.text)
        payload = renewal.json()
        self.assertEqual(payload["membership"]["start"], "2026-12-21")
        self.assertEqual(payload["membership"]["expiry"], "2027-01-19")

        detail = self.client.get(f"/api/members/{member_id}", headers=headers)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.json()["memberships"]), 2)
        self.assertEqual(len(detail.json()["payments"]), 1)

    def test_production_startup_requires_private_secrets(self):
        original = (app.APP_ENV, app.JWT_SECRET, app.SUPER_ADMIN_EMAIL, app.SUPER_ADMIN_PASSWORD)
        try:
            app.APP_ENV = "production"
            app.JWT_SECRET = ""
            app.SUPER_ADMIN_EMAIL = TEST_ADMIN_EMAIL
            app.SUPER_ADMIN_PASSWORD = TEST_ADMIN_PASSWORD
            with self.assertRaises(RuntimeError):
                app.startup()
            app.JWT_SECRET = secrets.token_hex(32)
            app.SUPER_ADMIN_PASSWORD = ""
            with self.assertRaises(RuntimeError):
                app.startup()
        finally:
            app.APP_ENV, app.JWT_SECRET, app.SUPER_ADMIN_EMAIL, app.SUPER_ADMIN_PASSWORD = original


if __name__ == "__main__":
    unittest.main()
