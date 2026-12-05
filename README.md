# BookSure — Event Ticket Booking Platform

[![BookSure CI](https://github.com/tanvikannawar/BookSure/actions/workflows/ci.yml/badge.svg)](https://github.com/tanvikannawar/BookSure/actions/workflows/ci.yml)

BookSure is a full-stack event ticket booking project built with React, TypeScript, FastAPI, and PostgreSQL.

Customers can browse events, select seats, reserve them temporarily, complete simulated checkout, view their booking history, and cancel bookings.

Organisers can create events, configure seats, edit event details, and view booking statistics for their own events.

The project focuses on booking consistency, account ownership, role-based access, and automated API testing.

No real payments are processed.

## Features

### Customer Features

- Event listings with search by title, city, or category.
- Interactive seat selection.
- Five-minute reservations for up to eight seats.
- Reservation prices stay fixed until the hold expires.
- Automatic seat-availability updates through polling.
- Conflict handling when customers request the same seat.
- All-or-nothing reservations for multiple seats.
- Registration and login.
- Account-specific booking history with event names, dates, and venues.
- Simulated checkout with duplicate-request protection.
- Booking cancellation that releases seats and preserves history.

### Organiser Features

- Separate customer and organiser roles.
- Organiser dashboard for managing owned events.
- Event creation with title, category, city, venue, date, and ticket price.
- Configurable layouts with 1–26 rows and 1–8 seats per row.
- Free events using a ticket price of zero.
- Event editing without changing existing seat layouts.
- Overview of total, available, held, and booked seats.
- Confirmed and cancelled booking counts.
- Simulated booking totals for confirmed bookings.
- Backend ownership checks that prevent organisers from managing another organiser's events.

### Engineering Features

- Argon2 password hashing.
- Expiring JWT authentication.
- Database transactions and ordered seat locking.
- Saved reservation prices and currencies.
- Automated API tests using an isolated PostgreSQL test database.
- GitHub Actions for backend tests and frontend production builds.

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, CSS |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| Database access | SQLAlchemy Core, Psycopg |
| Authentication | PyJWT, pwdlib with Argon2 |
| Testing | pytest, FastAPI TestClient, HTTPX |
| Continuous integration | GitHub Actions |

## Architecture

```mermaid
flowchart TD
    A["React frontend"] --> B["FastAPI application"]
    B --> C["Authentication and role checks"]
    B --> D["Booking and organiser operations"]
    C --> E["PostgreSQL"]
    D --> E
```

The frontend requests event and seat information from FastAPI. Protected requests include a bearer token.

The backend reads the account's current role from PostgreSQL and checks ownership before allowing protected operations. Reservations, checkout, event creation, and cancellation use database transactions.

## Customer Booking Workflow

1. Register an account and log in.
2. Browse events and choose available seats.
3. Reserve up to eight seats for five minutes.
4. Complete simulated checkout before the hold expires.
5. View the confirmed booking in My Bookings.
6. Cancel a confirmed booking to release its seats.

The backend saves each reserved seat's price and currency. Checkout uses these saved values, so changing an event's price does not affect an existing active reservation. New reservations use the updated price.

Repeating a successful checkout returns the existing booking instead of creating another one. Repeating cancellation returns the existing cancelled booking without changing its cancellation timestamp.

## Organiser Workflow

1. Log in with an organiser account.
2. Open the Organiser Workspace.
3. Create an event and configure its seat layout.
4. View the event under My Events.
5. Edit the title, category, city, venue, date, or ticket price.
6. Open View Overview to inspect booking and seat statistics.
7. Click Refresh Overview after reservations, bookings, cancellations, or hold expiry.

Event creation inserts the event and its seats in one transaction.

Organisers can manage only events they own. The backend enforces these restrictions independently of the interface.

The simulated booking total includes confirmed bookings only. It is not a record of real money received.

## Project Structure

```text
BookSure/
├── .github/
│   └── workflows/
│       └── ci.yml
├── backend/
│   ├── auth.py
│   ├── database.py
│   ├── main.py
│   ├── organiser.py
│   ├── requirements.txt
│   └── tests/
│       ├── conftest.py
│       ├── schema.sql
│       ├── test_booking_flow.py
│       └── test_organiser.py
├── frontend/
│   ├── src/
│   │   ├── AccountPanel.tsx
│   │   ├── OrganiserPanel.tsx
│   │   ├── App.tsx
│   │   ├── SeatPicker.tsx
│   │   ├── api.ts
│   │   ├── App.css
│   │   └── index.css
│   └── package.json
└── README.md
```

## Local Setup

### Prerequisites

- Python 3.13.
- Node.js 24 for the CI-aligned frontend environment.
- PostgreSQL 18.
- Git.

### Clone the Repository

```powershell
git clone https://github.com/tanvikannawar/BookSure.git
cd BookSure
```

If the repository is private, GitHub access is required.

### Create the Databases

Using pgAdmin, create:

- `booksure` — local application database.
- `booksure_test` — automated test database.

### Set Up the Backend

From the repository root:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create `backend/.env`:

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_NAME=booksure
DB_USER=postgres
DB_PASSWORD="YOUR_LOCAL_DATABASE_PASSWORD"
JWT_SECRET="YOUR_GENERATED_SECRET"
```

Use your actual PostgreSQL port and credentials.

Generate a random signing secret:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Copy the generated value into `JWT_SECRET`. Do not commit `.env`.

### Initialise an Empty Local Application Database

The project currently has no production migration system. The test schema can initialise an empty local development database.

In pgAdmin:

1. Right-click the empty `booksure` database.
2. Open Query Tool.
3. Verify the connection:

```sql
SELECT current_database();
```

The result must be `booksure`.

Open `backend/tests/schema.sql` using the Query Tool's file-opening option, then execute its contents.

This creates the current tables and inserts one test event with three seats.

Run this script only once against an empty database. It is not an upgrade script for an existing installation.

The additional demo events shown during development were inserted separately. The seeded test event has no assigned organiser and therefore does not appear in an organiser's My Events list.

### Run the Backend

From the activated `backend` terminal:

```powershell
python -m uvicorn main:app --reload
```

- API: http://127.0.0.1:8000
- Interactive documentation: http://127.0.0.1:8000/docs

### Run the Frontend

Open a second terminal from the repository root:

```powershell
cd frontend
npm ci
npm run dev
```

Open the Local URL printed by Vite, normally:

```text
http://localhost:5173
```

The backend currently allows frontend origins on port 5173. If Vite starts on another port, update the allowed origins or free port 5173.

PostgreSQL must remain running. pgAdmin does not need to remain open.

### Register a Customer Account

Open BookSure and choose Register.

Enter a name, email address, and a password between 12 and 128 characters. After registration, log in using those credentials.

All new accounts receive the `customer` role. Registration rejects a client-supplied role.

### Enable a Local Organiser Account

To try the organiser dashboard locally:

1. Register an account through BookSure.
2. Open pgAdmin's Query Tool connected to `booksure`.
3. Replace the example email below with the account you registered.
4. Execute:

```sql
UPDATE users
SET role = 'organiser'
WHERE LOWER(email) = LOWER('your-email@example.com');

SELECT full_name, email, role
FROM users
WHERE LOWER(email) = LOWER('your-email@example.com');
```

The result should show the account's role as `organiser`.

Log out and log in again to refresh the interface. The Organiser Workspace should appear.

Use this manual promotion for local setup. There is no public self-service organiser promotion endpoint.

New events automatically belong to the logged-in organiser. Existing demo events with no assigned organiser remain outside My Events.

### Create a Demo Event

In the Organiser Workspace, enter:

| Field | Example |
|---|---|
| Title | College Cultural Evening |
| Category | Cultural |
| City | Pune |
| Venue | College Auditorium |
| Date | A future date |
| Price | 0 |
| Seat rows | 4 |
| Seats per row | 8 |

Click Create Event once.

The event should appear under My Events with 32 seats. Refresh the main page to see it under Discover Events.

## Main API Endpoints

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| POST | `/auth/register` | Create a customer account | Public |
| POST | `/auth/login` | Obtain an access token | Public |
| GET | `/auth/me` | View the current account and role | Logged-in account |
| GET | `/events` | List events | Public |
| GET | `/events/{event_id}` | View an event | Public |
| GET | `/events/{event_id}/seats` | View seat availability | Public |
| POST | `/events/{event_id}/holds` | Temporarily reserve seats at a fixed price | Logged-in account |
| POST | `/events/{event_id}/checkout` | Complete simulated checkout for an owned hold | Logged-in account |
| GET | `/me/bookings` | View the account's bookings and event details | Logged-in account |
| POST | `/bookings/{booking_id}/cancel` | Cancel an owned booking | Logged-in account |
| POST | `/organiser/events` | Create an event and its seats | Organiser |
| GET | `/organiser/events` | List owned events | Organiser |
| POST | `/organiser/events/{event_id}/update` | Edit an owned event | Owning organiser |
| GET | `/organiser/events/{event_id}/overview` | View an owned event's booking statistics | Owning organiser |

## Automated Tests

Run from the activated `backend` terminal:

```powershell
python -m pytest tests -v --junitxml=reports/booksure-tests.xml
```

The PostgreSQL service must be running. Starting Uvicorn is not required because TestClient calls the application directly.

Tests connect to `booksure_test`. Each test creates a temporary schema, seeds its own data, and removes that schema afterward.

The test fixture replaces the database engines used by the application, authentication, and organiser modules with the isolated test engine.

### Booking and Authentication Tests

| Test scenario | Expected behaviour |
|---|---|
| Reservation without login | Returns 401 and creates no hold |
| Repeated checkout | Returns the same booking; history contains one booking |
| Another account uses a reservation or booking | Checkout and cancellation are rejected; history stays private |
| Multi-seat reservation includes a held seat | Returns 409 and rolls back earlier seat changes |
| Cancellation and rebooking | Retains cancelled history and allows another customer to book the seat |
| Checkout after expiry | Returns 409 and creates no booking |
| Reservation after expiry | Another account can reserve the released seat |
| Competing reservation requests | One request succeeds and the other receives 409 |
| Event price changes after reservation | Existing reservations keep their original price; new reservations use the updated price |
| New account role | Registered accounts receive the customer role |
| Organiser role in registration | Request is rejected and no account is created |

### Organiser Tests

| Test scenario | Expected behaviour |
|---|---|
| Event creation without login | Returns 401 |
| Customer creates an event | Returns 403 |
| Organiser creates an event | Creates the event and configured seats |
| Organiser event listing | Only the organiser's own events appear |
| Owner edits an event | Details update while the seat layout stays unchanged |
| Another organiser edits or views statistics | Both requests return 404 |
| Customer edits or views organiser statistics | Both requests return 403 |
| Booking overview lifecycle | Counts and simulated totals reflect holds, bookings, and cancellation |

Latest observed local result:

```text
19 passed, 1 warning in 12.33s
```

The warning concerns a deprecated HTTPX integration in the test client. These nineteen checks do not represent complete test coverage.

The concurrency test starts two request workers together. Exact request scheduling depends on the operating system; this is not a load test.

The JUnit XML report is generated at:

```text
backend/reports/booksure-tests.xml
```

## Frontend Production Build

From the `frontend` directory:

```powershell
npm run build
```

This runs the TypeScript build checks and creates the Vite production output in `frontend/dist`.

A successful build does not deploy the application.

## Continuous Integration

GitHub Actions runs on:

- Pushes to `main`.
- Pull requests targeting `main`.
- Manual workflow dispatch.

The workflow:

1. Starts a temporary PostgreSQL 18 service.
2. Installs backend dependencies.
3. Runs the API tests.
4. Uploads the JUnit XML report.
5. Installs frontend dependencies and builds the frontend.

The organiser dashboard update passed CI for commit `4b9bf27`.

Check the workflow badge or Actions tab for the latest commit's result.

The workflow validates tests and the build. It does not deploy the application.

## Current Limitations

- Checkout simulates successful payment; there is no payment gateway.
- Closing or refreshing the seat picker loses its local hold reference.
- Login tokens are stored in the browser tab's session storage.
- Logout clears the browser token; server-side token revocation is not implemented.
- Availability refreshes through polling rather than WebSockets.
- Organiser statistics refresh manually.
- Seat layouts cannot be changed after event creation.
- Event details in booking history reflect the current event record rather than an immutable snapshot.
- Event changes do not automatically notify existing ticket holders.
- There is no public organiser application or approval workflow.
- Database migrations and a dedicated development seed script are pending.
- Email tickets, browser automation, and load testing are pending.
- The application has not been deployed.

## Author

Tanvi Kannawar  
BTech Information Technology, VIT Pune