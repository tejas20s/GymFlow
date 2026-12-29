# GymFlow

A multi-gym SaaS starter for gym member, payment, expiry, QR registration and WhatsApp reminder workflows.

## Demo data

Demo accounts are not shipped with default passwords. To enable the sample dataset locally, set `ENABLE_DEMO_DATA=true` and configure `DEMO_OWNER_EMAIL`, `DEMO_OWNER_PASSWORD`, `DEMO_RECEPTIONIST_EMAIL`, and `DEMO_RECEPTIONIST_PASSWORD` in `.env`. Demo passwords must be at least 12 characters. Keep demo data disabled in production.

The sample registration link is `http://localhost:3000/register/fitzone-demo`.

## Local development

Create a local environment file first:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set `POSTGRES_PASSWORD`, `JWT_SECRET`, `SUPER_ADMIN_EMAIL`, and `SUPER_ADMIN_PASSWORD`. Use unique random values for the secrets; the super-admin password must be at least 12 characters. No admin or demo account credentials are embedded in the application.

Terminal 1:

```powershell
cd backend
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload --port 8000
```

Terminal 2:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## Docker

Copy `.env.example` to `.env` and set the required values before starting Docker:

```powershell
Copy-Item .env.example .env
# Edit .env, then:
docker compose up --build
```

- GymFlow: `http://localhost:3000`
- Platform admin: `http://localhost:3000/super-admin`
- API docs (local only): `http://localhost:8000/docs`

## Configuration

The platform administrator credentials come from `SUPER_ADMIN_EMAIL` and `SUPER_ADMIN_PASSWORD`; there is no public admin signup. Sign in at `/super-admin` to create gym accounts, assign an owner login, track subscription status manually, and suspend or reactivate access. New owners must change their temporary password on first login. Gym data and public registration links are scoped to their gym. Demo account credentials, when demo data is enabled, also come from `.env`.

For production, set `APP_ENV=production`, `ENABLE_DEMO_DATA=false`, `BIND_ADDRESS=127.0.0.1`, `CORS_ORIGINS=https://your-domain`, `PUBLIC_FRONTEND_URL=https://your-domain`, a strong random `JWT_SECRET`, a unique `POSTGRES_PASSWORD`, and private super-admin credentials. The application checks the production secrets at startup. Put a TLS reverse proxy such as Caddy in front of the frontend and allow public inbound traffic only on ports 80 and 443 (plus restricted SSH). The PostgreSQL service is not published to the host. Back up the `gymflow_pg` volume regularly.

This is the first SaaS foundation: subscription tracking is manual, and online billing, owner self-signup, email invitations, password recovery, and production operations monitoring are not included. Review those needs and test with non-sensitive data before onboarding paying gyms. WhatsApp credentials are optional; without them reminders stay in simulation mode.

## API highlights

- `POST /api/auth/login`
- `POST /api/platform/auth/login`
- `GET|POST /api/platform/gyms`
- `PUT /api/platform/gyms/{gym_id}`
- `GET /api/dashboard`
- `GET|POST /api/members`
- `GET|POST /api/plans`
- `GET|POST /api/payments`
- `GET /api/expiry`
- `POST /api/members/{id}/remind`
- `GET|POST /api/registration/{token}`
- `GET /api/reports/csv`

## Cash and UPI payments

- Gym owners can configure a real UPI ID under **Settings**.
- Staff can print or download separate registration and UPI QR codes under **QR Codes**.
- UPI QR payments remain manual: check the bank notification or UTR, then record the payment in GymFlow.
- Cash payments can also be recorded directly in GymFlow.
- The UPI QR is not an online payment gateway and does not verify or reconcile payments automatically.

The SQLite fallback is suitable for local demos only. PostgreSQL is configured for Docker and production.
