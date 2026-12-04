# BookSure — Event Ticket Booking Platform

[![BookSure CI](https://github.com/tanvikannawar/BookSure/actions/workflows/ci.yml/badge.svg)](https://github.com/tanvikannawar/BookSure/actions/workflows/ci.yml)

BookSure is a full-stack event ticket booking project built with React, TypeScript, FastAPI, and PostgreSQL.

Customers can browse events, select seats, reserve them temporarily, complete simulated checkout, view their booking history, and cancel bookings.

The project focuses on booking consistency, account ownership, and automated API testing.

## Features

- Event listings with search by title, city, or category.
- Interactive seat selection.
- Five-minute seat reservations.
- Reservation prices stay fixed until the hold expires.
- Automatic availability updates through polling.
- Conflict handling when customers request the same seat.
- All-or-nothing reservations for multiple seats.
- Registration and login.
- Argon2 password hashing and expiring JWT authentication.
- Account-specific booking history with event names, dates, and venues.
- Simulated checkout with duplicate-request protection.
- Booking cancellation that releases seats and preserves history.
- Automated backend tests and frontend build checks.

No real payments are processed.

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
    B --> C["Authentication and ownership checks"]
    B --> D["Reservation and booking transactions"]
    C --> E["PostgreSQL"]
    D --> E
```

The frontend requests event and seat information from FastAPI. Protected requests include a bearer token. The backend checks the account and processes reservations, checkout, and cancellation using database transactions.

## Booking Workflow

1. Register an account and log in.
2. Browse events and choose available seats.
3. Reserve up to eight seats for five minutes.
4. Complete simulated checkout before the hold expires.
5. View the confirmed booking in My Bookings.
6. Cancel a confirmed booking to release its seats.

The backend saves the ticket price and currency when creating a reservation. Checkout uses these saved values, so changing an event's price does not affect an existing active reservation. New reservations use the updated price.

Repeating a successful checkout returns the existing booking instead of creating another one. Repeating cancellation returns the existing cancelled booking without changing its cancellation timestamp.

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
│   ├── requirements.txt
│   └── tests/
│       ├── conftest.py
│       ├── schema.sql
│       └── test_booking_flow.py
├── frontend/
│   ├── src/
│   │   ├── AccountPanel.tsx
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

The repository currently requires access because it is private.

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

This creates the tables and inserts one test event with three seats. Run it only once against an empty database; it is not an upgrade script for an existing installation.

The additional demo events shown during development were inserted separately.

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

## Main API Endpoints

| Method | Endpoint | Purpose | Login required |
|---|---|---|---|
| POST | `/auth/register` | Create an account | No |
| POST | `/auth/login` | Obtain an access token | No |
| GET | `/auth/me` | View the current account | Yes |
| GET | `/events` | List events | No |
| GET | `/events/{event_id}` | View an event | No |
| GET | `/events/{event_id}/seats` | View seat availability | No |
| POST | `/events/{event_id}/holds` | Temporarily reserve seats at a fixed price | Yes |
| POST | `/events/{event_id}/checkout` | Complete simulated checkout | Yes |
| GET | `/me/bookings` | View the account's bookings and event details | Yes |
| POST | `/bookings/{booking_id}/cancel` | Cancel an owned booking | Yes |

## Automated Tests

Run from the activated `backend` terminal:

```powershell
python -m pytest tests -v --junitxml=reports/booksure-tests.xml
```

The PostgreSQL service must be running. Starting Uvicorn is not required because TestClient calls the application directly.

Tests connect to `booksure_test`. Each test creates a temporary schema, seeds its own data, and removes that schema afterward.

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

Latest observed local result:

```text
9 passed, 1 warning in 7.95s
```

The warning concerns a deprecated HTTPX integration in the test client. These nine checks do not represent complete test coverage.

The concurrency test starts two request workers together. Exact request scheduling depends on the operating system; this is not a load test.

The JUnit XML report is generated at:

```text
backend/reports/booksure-tests.xml
```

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

Push-triggered and manually triggered runs have passed. Check the workflow badge or Actions tab for the latest commit's result.

The workflow validates tests and the build. It does not deploy the application.

## Current Limitations

- Checkout simulates successful payment; there is no payment gateway.
- Closing or refreshing the seat picker loses its local hold reference.
- Login tokens are stored in the browser tab's session storage.
- Logout clears the browser token; server-side token revocation is not implemented.
- Availability refreshes through polling rather than WebSockets.
- Event details in booking history reflect the current event record rather than an immutable snapshot.
- Database migrations and a dedicated development seed script are pending.
- Admin event management, email tickets, browser automation, and load testing are pending.
- The application has not been deployed.

## Author

Tanvi Kannawar  
BTech Information Technology, VIT Pune