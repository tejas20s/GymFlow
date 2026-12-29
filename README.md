# GymFlow

A multi-gym SaaS demo for gym member, payment, expiry, QR registration and WhatsApp reminder workflows.

## Demo data

Demo accounts are not shipped with default passwords. To enable sample data locally, set `ENABLE_DEMO_DATA=true` and configure the demo owner and receptionist credentials in `.env`. Demo passwords must be at least 12 characters.

The sample registration link is `http://localhost:3000/register/fitzone-demo`.

## Local development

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

```powershell
Copy-Item .env.example .env
# Set private secrets in .env, then:
docker compose up --build
```

- GymFlow: `http://localhost:3000`
- Platform admin: `http://localhost:3000/super-admin`

## Configuration

Copy `.env.example` to `.env`. Set private `JWT_SECRET`, `SUPER_ADMIN_EMAIL`, and `SUPER_ADMIN_PASSWORD` values. No admin or demo login is hardcoded. Set `APP_ENV=production`, `ENABLE_DEMO_DATA=false`, `CORS_ORIGINS=https://your-domain`, and `PUBLIC_FRONTEND_URL=https://your-domain` for production. WhatsApp credentials are optional; without them reminders stay in simulation mode.

When SMTP is configured, creating a gym emails the owner their login email, temporary password, and login URL. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, and optionally `SMTP_FROM_NAME`, `SMTP_USE_TLS`, or `SMTP_USE_SSL`. For Gmail, use an app password rather than the account’s normal password. Never put real SMTP credentials in source code or shared screenshots. If email delivery fails, the gym account is still created and GymFlow reports `owner_welcome_email.sent=false`; share the login details through another trusted channel.

Completed payments also send an email receipt when the member has an email address and SMTP is configured. GymFlow records whether email delivery succeeded in `email_receipt.sent`; it does not claim delivery if SMTP fails or no member email exists. WhatsApp receipt delivery remains optional and requires a separately approved Meta template.

## API highlights

- `POST /api/auth/login`
- `POST /api/member/auth/setup/request` and `POST /api/member/auth/setup/verify`
- `POST /api/member/auth/login` (requires the gym registration code)
- `GET /api/member/dashboard`
- `POST /api/staff`
- `GET|POST /api/pt-plans`
- `POST /api/pt-plans/{plan_id}/sessions`
- `GET /api/trainer/pt-plans`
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

## Online registration payments

Public registration supports either cash-at-gym or Razorpay online payment. Configure `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` in `.env`, restart the backend, and test with Razorpay test-mode credentials before using live credentials.

Razorpay checkout creates an order on the server. GymFlow verifies the Razorpay signature and independently confirms that the payment is captured before marking the member payment as paid. The public registration page will not accept a client-only success response.

WhatsApp receipts require Meta WhatsApp credentials, an approved payment-receipt template, and member consent. Configure `WHATSAPP_RECEIPT_TEMPLATE_NAME`, `WHATSAPP_RECEIPT_TEMPLATE_LANGUAGE`, and `WHATSAPP_RECEIPT_TEMPLATE_PARAMETERS`. The template parameter names are `name`, `amount`, `receipt`, `gym`, and `payment_id`; leave the parameter list empty or match the approved template’s variables exactly. If WhatsApp is not configured or the member has not consented, the payment remains valid and GymFlow reports receipt delivery as skipped rather than claiming that a receipt was sent.

## Membership renewal reminders

The renewal reminder processor sends only when the latest membership expiry is exactly 5 days, 2 days, or 0 days away. Configure `WHATSAPP_TEMPLATE_PARAMETERS=name,expiry,days` to match an approved Meta template with those body parameters. Call `POST /api/webhooks/n8n/daily-reminders` once per day from n8n or another scheduler with an authenticated gym-owner request. The reminder log prevents sending the same template more than once per member per day. WhatsApp template approval and live delivery are external Meta requirements; local/demo mode records simulated reminders.

## Personal training and role portals

Gym owners can create trainer accounts from **Staff**, create personal-training plans from **Personal Training**, and assign a member and trainer. Trainers sign in through the gym staff login; accounts with the `trainer` role open the Trainer Portal, where they can see only assigned PT plans and record completed sessions. Members activate at `/member` using the gym registration code, their registered phone and email, and a one-time email verification code. They then sign in with the gym code to view memberships, payments, and PT plans.

## Multi-gym data isolation

GymFlow uses a shared PostgreSQL database with `gym_id` ownership on gym business records. Authenticated gym and member requests derive their tenant from the verified token; request-supplied gym IDs are not used to select tenant data. Resource lookups and mutations are scoped to that tenant, including members, plans, memberships, payments, trainers, and PT plans. The platform administrator is the only intentionally cross-gym role. This is application-enforced row isolation, not a separate physical database or PostgreSQL row-level security policy for each gym.

The SQLite fallback is suitable for local demos only. PostgreSQL is configured for Docker and production.
