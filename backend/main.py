from datetime import timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import bindparam, text

from auth import get_current_user, router as auth_router
from database import engine


app = FastAPI(
    title="BookSure API",
    description="Backend for the BookSure event ticket booking platform.",
    version="0.3.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(auth_router)


# Request models

PositiveSeatId = Annotated[int, Field(strict=True, gt=0)]


class HoldRequest(BaseModel):
    seat_ids: list[PositiveSeatId] = Field(
        min_length=1,
        max_length=8,
    )


class CheckoutRequest(BaseModel):
    hold_token: UUID


# Helper functions

def lock_event_seats(connection, event_id, seat_ids):
    query = text("""
        SELECT id, row_label, seat_number
        FROM seats
        WHERE event_id = :event_id
          AND id IN :seat_ids
        ORDER BY id
        FOR UPDATE
    """).bindparams(
        bindparam("seat_ids", expanding=True)
    )

    return connection.execute(
        query,
        {
            "event_id": event_id,
            "seat_ids": seat_ids,
        },
    ).mappings().all()

def booking_response(connection, booking):
    details = connection.execute(
        text("""
            SELECT
                b.status,
                b.cancelled_at,
                e.title AS event_title,
                e.date AS event_date,
                e.venue AS event_venue,
                e.city AS event_city
            FROM bookings AS b
            JOIN events AS e ON e.id = b.event_id
            WHERE b.id = :booking_id
        """),
        {"booking_id": booking["id"]},
    ).mappings().one()

    seats = connection.execute(
        text("""
            SELECT s.id, s.row_label, s.seat_number
            FROM seats AS s
            JOIN (
                SELECT seat_id
                FROM booking_seat_history
                WHERE booking_id = :booking_id

                UNION

                SELECT seat_id
                FROM booking_seats
                WHERE booking_id = :booking_id
            ) AS recorded_seats
                ON recorded_seats.seat_id = s.id
            ORDER BY s.row_label, s.seat_number
        """),
        {"booking_id": booking["id"]},
    ).mappings().all()

    return {
        "booking_id": str(booking["id"]),
        "event_id": booking["event_id"],
        "event_title": details["event_title"],
        "event_date": details["event_date"],
        "event_venue": details["event_venue"],
        "event_city": details["event_city"],
        "status": details["status"],
        "payment_mode": booking["payment_mode"],
        "total": booking["total"],
        "currency": booking["currency"],
        "created_at": booking["created_at"],
        "cancelled_at": details["cancelled_at"],
        "seat_ids": [seat["id"] for seat in seats],
        "seat_labels": [
            f"{seat['row_label']}{seat['seat_number']}"
            for seat in seats
        ],
    }

# Basic endpoints

@app.get("/")
def root():
    return {"message": "Welcome to BookSure API"}


@app.get("/health")
def health():
    return {"status": "healthy"}


# Public event endpoints

@app.get("/events", tags=["Events"])
def list_events():
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    id, title, category, city, venue,
                    date, price, currency
                FROM events
                ORDER BY id
            """)
        )

        return [dict(row) for row in result.mappings()]


@app.get("/events/{event_id}", tags=["Events"])
def get_event(event_id: int):
    with engine.connect() as connection:
        event = connection.execute(
            text("""
                SELECT
                    id, title, category, city, venue,
                    date, price, currency
                FROM events
                WHERE id = :event_id
            """),
            {"event_id": event_id},
        ).mappings().first()

        if event is None:
            raise HTTPException(
                status_code=404,
                detail="Event not found",
            )

        return dict(event)


@app.get("/events/{event_id}/seats", tags=["Seats"])
def list_event_seats(event_id: int):
    with engine.connect() as connection:
        event_exists = connection.execute(
            text("""
                SELECT id
                FROM events
                WHERE id = :event_id
            """),
            {"event_id": event_id},
        ).scalar_one_or_none()

        if event_exists is None:
            raise HTTPException(
                status_code=404,
                detail="Event not found",
            )

        result = connection.execute(
            text("""
                SELECT
                    s.id,
                    s.event_id,
                    s.row_label,
                    s.seat_number,
                    CASE
                        WHEN bs.seat_id IS NOT NULL
                            THEN 'booked'
                        WHEN h.expires_at > clock_timestamp()
                            THEN 'held'
                        ELSE 'available'
                    END AS status
                FROM seats AS s
                LEFT JOIN seat_holds AS h
                    ON h.seat_id = s.id
                LEFT JOIN booking_seats AS bs
                    ON bs.seat_id = s.id
                WHERE s.event_id = :event_id
                ORDER BY s.row_label, s.seat_number
            """),
            {"event_id": event_id},
        )

        return [dict(row) for row in result.mappings()]


# Authenticated reservations

@app.post(
    "/events/{event_id}/holds",
    tags=["Reservations"],
    status_code=201,
)
def reserve_seats(
    event_id: int,
    request: HoldRequest,
    user=Depends(get_current_user),
):
    seat_ids = sorted(request.seat_ids)

    if len(seat_ids) != len(set(seat_ids)):
        raise HTTPException(
            status_code=422,
            detail="Duplicate seat IDs are not allowed",
        )

    hold_token = uuid4()

    # All holds succeed together, or the transaction rolls back.
    with engine.begin() as connection:
        event = connection.execute(
            text("""
                SELECT id, price, currency
                FROM events
                WHERE id = :event_id
            """),
            {"event_id": event_id},
        ).mappings().first()

        if event is None:
            raise HTTPException(
                status_code=404,
                detail="Event not found",
            )

        # Lock requested seats in a consistent order.
        seats = lock_event_seats(
            connection,
            event_id,
            seat_ids,
        )

        if len(seats) != len(seat_ids):
            raise HTTPException(
                status_code=422,
                detail="One or more seats do not belong to this event",
            )

        booked_query = text("""
            SELECT seat_id
            FROM booking_seats
            WHERE seat_id IN :seat_ids
        """).bindparams(
            bindparam("seat_ids", expanding=True)
        )

        booked_seat = connection.execute(
            booked_query,
            {"seat_ids": seat_ids},
        ).first()

        if booked_seat is not None:
            raise HTTPException(
                status_code=409,
                detail="One or more seats are already booked",
            )

        # Read the database time after acquiring seat locks.
        now = connection.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

        expires_at = now + timedelta(minutes=5)

        for seat in seats:
            reserved_id = connection.execute(
                text("""
                    INSERT INTO seat_holds (
                        seat_id,
                        hold_token,
                        created_at,
                        expires_at,
                        user_id
                    )
                    VALUES (
                        :seat_id,
                        :hold_token,
                        :now,
                        :expires_at,
                        :user_id
                    )
                    ON CONFLICT (seat_id) DO UPDATE
                    SET
                        hold_token = EXCLUDED.hold_token,
                        created_at = EXCLUDED.created_at,
                        expires_at = EXCLUDED.expires_at,
                        user_id = EXCLUDED.user_id
                    WHERE seat_holds.expires_at <= :now
                    RETURNING seat_id
                """),
                {
                    "seat_id": seat["id"],
                    "hold_token": hold_token,
                    "now": now,
                    "expires_at": expires_at,
                    "user_id": user["id"],
                },
            ).scalar_one_or_none()

            if reserved_id is None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "One or more seats are already held. "
                        "Choose available seats and try again."
                    ),
                )

        ordered_seats = sorted(
            seats,
            key=lambda seat: (
                seat["row_label"],
                seat["seat_number"],
            ),
        )

        response = {
            "hold_token": str(hold_token),
            "event_id": event_id,
            "seat_ids": seat_ids,
            "seat_labels": [
                f"{seat['row_label']}{seat['seat_number']}"
                for seat in ordered_seats
            ],
            "expires_at": expires_at,
            "total": event["price"] * len(seats),
            "currency": event["currency"],
        }

    return response


# Authenticated simulated checkout

@app.post(
    "/events/{event_id}/checkout",
    tags=["Checkout"],
)
def checkout(
    event_id: int,
    request: CheckoutRequest,
    user=Depends(get_current_user),
):
    with engine.begin() as connection:
        # Serialize checkout attempts using the same hold token.
        connection.execute(
            text("""
                SELECT pg_advisory_xact_lock(
                    hashtextextended(:token_text, 0)
                )
            """),
            {"token_text": str(request.hold_token)},
        )

        existing_booking = connection.execute(
            text("""
                SELECT
                    id, event_id, total, currency,
                    payment_mode, created_at, user_id
                FROM bookings
                WHERE hold_token = :hold_token
            """),
            {"hold_token": request.hold_token},
        ).mappings().first()

        # A repeated successful checkout returns the same booking,
        # but only to the account that owns it.
        if existing_booking is not None:
            if (
                existing_booking["event_id"] != event_id
                or existing_booking["user_id"] != user["id"]
            ):
                raise HTTPException(
                    status_code=404,
                    detail="Reservation not found for this account",
                )

            return booking_response(
                connection,
                existing_booking,
            )

        event = connection.execute(
            text("""
                SELECT id, price, currency
                FROM events
                WHERE id = :event_id
                FOR SHARE
            """),
            {"event_id": event_id},
        ).mappings().first()

        if event is None:
            raise HTTPException(
                status_code=404,
                detail="Event not found",
            )

        parameters = {
            "hold_token": request.hold_token,
            "event_id": event_id,
            "user_id": user["id"],
        }

        seat_ids = connection.execute(
            text("""
                SELECT h.seat_id
                FROM seat_holds AS h
                JOIN seats AS s ON s.id = h.seat_id
                WHERE h.hold_token = :hold_token
                  AND s.event_id = :event_id
                  AND h.user_id = :user_id
                ORDER BY h.seat_id
            """),
            parameters,
        ).scalars().all()

        if not seat_ids:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Reservation is unavailable, expired, "
                    "or does not belong to this account"
                ),
            )

        # Use the same seat locks as the reservation endpoint.
        seats = lock_event_seats(
            connection,
            event_id,
            seat_ids,
        )

        # Recheck ownership and expiry after acquiring locks.
        active_holds = connection.execute(
            text("""
                SELECT h.seat_id
                FROM seat_holds AS h
                JOIN seats AS s ON s.id = h.seat_id
                WHERE h.hold_token = :hold_token
                  AND s.event_id = :event_id
                  AND h.user_id = :user_id
                  AND h.expires_at > clock_timestamp()
            """),
            parameters,
        ).scalars().all()

        if (
            len(seats) != len(seat_ids)
            or set(active_holds) != set(seat_ids)
        ):
            raise HTTPException(
                status_code=409,
                detail="Reservation has expired or changed",
            )

        booked_query = text("""
            SELECT seat_id
            FROM booking_seats
            WHERE seat_id IN :seat_ids
        """).bindparams(
            bindparam("seat_ids", expanding=True)
        )

        already_booked = connection.execute(
            booked_query,
            {"seat_ids": seat_ids},
        ).first()

        if already_booked is not None:
            raise HTTPException(
                status_code=409,
                detail="One or more seats are already booked",
            )

        # Simulated payment: no real money is processed.
        booking_id = uuid4()
        total = event["price"] * len(seat_ids)

        booking = connection.execute(
            text("""
                INSERT INTO bookings (
                    id,
                    hold_token,
                    event_id,
                    total,
                    currency,
                    payment_mode,
                    user_id
                )
                VALUES (
                    :id,
                    :hold_token,
                    :event_id,
                    :total,
                    :currency,
                    'simulated',
                    :user_id
                )
                RETURNING
                    id, event_id, total, currency,
                    payment_mode, created_at
            """),
            {
                "id": booking_id,
                "hold_token": request.hold_token,
                "event_id": event_id,
                "total": total,
                "currency": event["currency"],
                "user_id": user["id"],
            },
        ).mappings().one()

        connection.execute(
            text("""
                INSERT INTO booking_seats (
                    booking_id,
                    event_id,
                    seat_id
                )
                VALUES (
                    :booking_id,
                    :event_id,
                    :seat_id
                )
            """),
            [
                {
                    "booking_id": booking_id,
                    "event_id": event_id,
                    "seat_id": seat_id,
                }
                for seat_id in seat_ids
            ],
        )

        connection.execute(
            text("""
                DELETE FROM seat_holds
                WHERE hold_token = :hold_token
                  AND user_id = :user_id
            """),
            {
                "hold_token": request.hold_token,
                "user_id": user["id"],
            },
        )

        response = booking_response(connection, booking)

    return response


# Booking history for the logged-in account

@app.get("/me/bookings", tags=["My bookings"])
def my_bookings(user=Depends(get_current_user)):
    with engine.connect() as connection:
        bookings = connection.execute(
            text("""
                SELECT
                    id, event_id, total, currency,
                    payment_mode, created_at
                FROM bookings
                WHERE user_id = :user_id
                ORDER BY created_at DESC
            """),
            {"user_id": user["id"]},
        ).mappings().all()

        return [
            booking_response(connection, booking)
            for booking in bookings
        ]
@app.post(
    "/bookings/{booking_id}/cancel",
    tags=["My bookings"],
)
def cancel_booking(
    booking_id: UUID,
    user=Depends(get_current_user),
):
    with engine.begin() as connection:
        # Lock the booking so repeated cancellations are serialized.
        booking = connection.execute(
            text("""
                SELECT
                    id, event_id, total, currency,
                    payment_mode, created_at, status
                FROM bookings
                WHERE id = :booking_id
                  AND user_id = :user_id
                FOR UPDATE
            """),
            {
                "booking_id": booking_id,
                "user_id": user["id"],
            },
        ).mappings().first()

        if booking is None:
            raise HTTPException(
                status_code=404,
                detail="Booking not found for this account",
            )

        # Repeating cancellation returns the cancelled booking.
        if booking["status"] == "cancelled":
            return booking_response(connection, booking)

        seat_ids = connection.execute(
            text("""
                SELECT seat_id
                FROM booking_seats
                WHERE booking_id = :booking_id
                ORDER BY seat_id
            """),
            {"booking_id": booking_id},
        ).scalars().all()

        if seat_ids:
            # Use the same seat-locking order as reservations.
            lock_event_seats(
                connection,
                booking["event_id"],
                seat_ids,
            )

        # Preserve seat details before releasing active occupancy.
        connection.execute(
            text("""
                INSERT INTO booking_seat_history (
                    booking_id, event_id, seat_id
                )
                SELECT booking_id, event_id, seat_id
                FROM booking_seats
                WHERE booking_id = :booking_id
                ON CONFLICT (booking_id, seat_id) DO NOTHING
            """),
            {"booking_id": booking_id},
        )

        connection.execute(
            text("""
                DELETE FROM booking_seats
                WHERE booking_id = :booking_id
            """),
            {"booking_id": booking_id},
        )

        connection.execute(
            text("""
                UPDATE bookings
                SET
                    status = 'cancelled',
                    cancelled_at = clock_timestamp()
                WHERE id = :booking_id
            """),
            {"booking_id": booking_id},
        )

        response = booking_response(connection, booking)

    return response