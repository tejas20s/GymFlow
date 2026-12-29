import atexit
import os
import secrets
import sqlite3
import unittest
import uuid

from fastapi.testclient import TestClient

DATABASE_NAME = f"gymflow_platform_{uuid.uuid4().hex}"
DATABASE_URI = f"file:{DATABASE_NAME}?mode=memory&cache=shared"
legacy_schema_connection = sqlite3.connect(DATABASE_URI, uri=True)
legacy_schema_connection.executescript(
    """
    CREATE TABLE gyms (
        id INTEGER PRIMARY KEY,
        name VARCHAR NOT NULL,
        address VARCHAR,
        phone VARCHAR,
        logo VARCHAR,
        registration_token VARCHAR UNIQUE,
        demo BOOLEAN,
        whatsapp_mode VARCHAR
    );
    CREATE TABLE staff (
        id INTEGER PRIMARY KEY,
        gym_id INTEGER NOT NULL,
        name VARCHAR NOT NULL,
        email VARCHAR NOT NULL UNIQUE,
        password_hash VARCHAR NOT NULL,
        role VARCHAR,
        active BOOLEAN
    );
    """
)
os.environ["DATABASE_URL"] = f"sqlite:///{DATABASE_URI}&uri=true"
os.environ["APP_ENV"] = "test"
os.environ["ENABLE_DEMO_DATA"] = "false"
TEST_ADMIN_EMAIL = f"platform-{uuid.uuid4().hex}@example.test"
TEST_ADMIN_PASSWORD = secrets.token_urlsafe(24)
TEMPORARY_PASSWORD = secrets.token_urlsafe(24)
PERMANENT_PASSWORD = secrets.token_urlsafe(24)
os.environ["JWT_SECRET"] = secrets.token_hex(32)
os.environ["SUPER_ADMIN_EMAIL"] = TEST_ADMIN_EMAIL
os.environ["SUPER_ADMIN_PASSWORD"] = TEST_ADMIN_PASSWORD

import app


legacy_schema_connection.close()
atexit.register(app.engine.dispose)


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
        self.email_suffix = uuid.uuid4().hex

    def tearDown(self):
        self.client_context.__exit__(None, None, None)

    def create_gym(self, name: str, email: str):
        response = self.client.post(
            "/api/platform/gyms",
            headers=self.admin_headers,
            json={
                "gym_name": name,
                "owner_name": "Gym Owner",
                "owner_email": email,
                "owner_password": TEMPORARY_PASSWORD,
                "subscription_plan": "Starter",
                "subscription_status": "trial",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def owner_login(self, email: str, password: str):
        response = self.client.post(
            "/api/auth/login",
            json={"email": email, "password": password},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def change_temporary_password(self, token: str):
        headers = {"Authorization": f"Bearer {token}"}
        response = self.client.post(
            "/api/auth/change-password",
            headers=headers,
            json={
                "current_password": TEMPORARY_PASSWORD,
                "new_password": PERMANENT_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        return headers

    def test_platform_provisions_isolated_gym_accounts_and_can_suspend_access(self):
        suffix = self.email_suffix
        first_email = f"owner-one-{suffix}@example.test"
        second_email = f"owner-two-{suffix}@example.test"
        first = self.create_gym(f"Gym One {suffix}", first_email)
        second = self.create_gym(f"Gym Two {suffix}", second_email)

        self.assertNotEqual(first["registration_token"], second["registration_token"])
        first_registration = self.client.get(f"/api/registration/{first['registration_token']}")
        second_registration = self.client.get(f"/api/registration/{second['registration_token']}")
        self.assertEqual(first_registration.json()["gym"]["name"], first["name"])
        self.assertEqual(second_registration.json()["gym"]["name"], second["name"])
        self.assertEqual(self.client.get("/api/platform/gyms").status_code, 401)
        self.assertEqual(
            self.client.get(
                "/api/platform/gyms",
                headers={"Authorization": f"Bearer {self.owner_login(first_email, TEMPORARY_PASSWORD)['token']}"},
            ).status_code,
            403,
        )

        first_login = self.owner_login(first_email, TEMPORARY_PASSWORD)
        first_headers = self.change_temporary_password(first_login["token"])
        second_login = self.owner_login(second_email, TEMPORARY_PASSWORD)
        second_headers = self.change_temporary_password(second_login["token"])

        member_response = self.client.post(
            "/api/members",
            headers=first_headers,
            json={"name": "Gym One Member", "phone": "9876543210"},
        )
        self.assertEqual(member_response.status_code, 200, member_response.text)
        member_id = member_response.json()["id"]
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
        self.assertEqual(update.status_code, 200, update.text)
        self.assertEqual(
            self.client.get("/api/dashboard", headers=first_headers).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/dashboard", headers=second_headers).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(f"/api/registration/{first['registration_token']}").status_code,
            404,
        )

    def test_temporary_password_must_be_changed_before_using_gym_api(self):
        email = f"owner-{self.email_suffix}@example.test"
        self.create_gym(f"Gym {self.email_suffix}", email)
        login = self.owner_login(email, TEMPORARY_PASSWORD)
        headers = {"Authorization": f"Bearer {login['token']}"}

        self.assertTrue(login["user"]["must_change_password"])
        self.assertEqual(self.client.get("/api/dashboard", headers=headers).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/auth/change-password",
                headers=headers,
                json={"current_password": "", "new_password": PERMANENT_PASSWORD},
            ).status_code,
            401,
        )
        self.change_temporary_password(login["token"])
        self.assertEqual(self.client.get("/api/dashboard", headers=headers).status_code, 200)

    def test_existing_demo_accounts_are_unavailable_when_demo_data_is_disabled(self):
        email = f"legacy-demo-{self.email_suffix}@example.test"
        password = secrets.token_urlsafe(24)
        with app.SessionLocal() as session:
            gym = app.Gym(
                name=f"Legacy demo {self.email_suffix}",
                registration_token=secrets.token_urlsafe(18),
                demo=True,
            )
            session.add(gym)
            session.flush()
            owner = app.Staff(
                gym_id=gym.id,
                name="Demo Owner",
                email=email,
                password_hash=app.hash_password(password),
                role="owner",
            )
            session.add(owner)
            session.commit()
            gym_id = gym.id
            owner_id = owner.id

        self.assertEqual(
            self.client.post("/api/auth/login", json={"email": email, "password": password}).status_code,
            403,
        )
        legacy_token = app.create_token(owner_id, gym_id, "owner")
        self.assertEqual(
            self.client.get("/api/dashboard", headers={"Authorization": f"Bearer {legacy_token}"}).status_code,
            403,
        )

    def test_existing_database_receives_saas_columns(self):
        gym_columns = {column["name"] for column in app.inspect(app.engine).get_columns("gyms")}
        staff_columns = {column["name"] for column in app.inspect(app.engine).get_columns("staff")}
        self.assertTrue(
            {"upi_id", "account_status", "subscription_plan", "subscription_status", "subscription_end_date"}.issubset(gym_columns)
        )
        self.assertIn("must_change_password", staff_columns)

    def test_production_startup_rejects_default_or_missing_secrets(self):
        original = (app.APP_ENV, app.JWT_SECRET, app.SUPER_ADMIN_PASSWORD)
        try:
            app.APP_ENV = "production"
            app.JWT_SECRET = ""
            app.SUPER_ADMIN_PASSWORD = TEST_ADMIN_PASSWORD
            with self.assertRaises(RuntimeError):
                app.startup()

            app.JWT_SECRET = secrets.token_hex(32)
            app.SUPER_ADMIN_PASSWORD = ""
            with self.assertRaises(RuntimeError):
                app.startup()
        finally:
            app.APP_ENV, app.JWT_SECRET, app.SUPER_ADMIN_PASSWORD = original


if __name__ == "__main__":
    unittest.main()
