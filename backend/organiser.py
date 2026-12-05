from datetime import date as EventDate
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)
from sqlalchemy import text

from auth import require_organiser
from database import engine


router = APIRouter(
    prefix="/organiser",
    tags=["Organiser"],
)

PositiveInteger = Annotated[int, Field(strict=True, gt=0)]


# Request models

class EventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=50)
    city: str = Field(min_length=1, max_length=100)
    venue: str = Field(min_length=1, max_length=200)
    date: EventDate
    price: int = Field(strict=True, ge=0, le=10_000_000)
    rows: PositiveInteger = Field(le=26)
    seats_per_row: PositiveInteger = Field(le=8)

    @field_validator("title", "category", "city", "venue")
    @classmethod
    def reject_blank_text(cls, value: str):
        value = value.strip()

        if not value:
            raise ValueError("This field cannot be blank")

        return value


class EventUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=50)
    city: str = Field(min_length=1, max_length=100)
    venue: str = Field(min_length=1, max_length=200)
    date: EventDate
    price: int = Field(strict=True, ge=0, le=10_000_000)

    @field_validator("title", "category", "city", "venue")
    @classmethod
    def reject_blank_text(cls, value: str):
        value = value.strip()

        if not value:
            raise ValueError("This field cannot be blank")

        return value


# Create an event and its seats

@router.post("/events", status_code=201)
def create_event(
    request: EventCreate,
    user=Depends(require_organiser),
):
    with engine.begin() as connection:
        event = connection.execute(
            text("""
                INSERT INTO events (
                    title,
                    category,
                    city,
                    venue,
                    date,
                    price,
                    currency,
                    organiser_id
                )
                VALUES (
                    :title,
                    :category,
                    :city,
                    :venue,
                    :date,
                    :price,
                    'INR',
                    :organiser_id
                )
                RETURNING
                    id, title, category, city, venue,
                    date, price, currency, organiser_id
            """),
            {
                "title": request.title,
                "category": request.category,
                "city": request.city,
                "venue": request.venue,
                "date": request.date,
                "price": request.price,
                "organiser_id": user["id"],
            },
        ).mappings().one()

        seat_records = [
            {
                "event_id": event["id"],
                "row_label": chr(ord("A") + row),
                "seat_number": number,
            }
            for row in range(request.rows)
            for number in range(1, request.seats_per_row + 1)
        ]

        connection.execute(
            text("""
                INSERT INTO seats (
                    event_id,
                    row_label,
                    seat_number
                )
                VALUES (
                    :event_id,
                    :row_label,
                    :seat_number
                )
            """),
            seat_records,
        )

        response = dict(event)
        response["organiser_id"] = str(event["organiser_id"])
        response["total_seats"] = len(seat_records)

    return response


# List only events owned by the logged-in organiser

@router.get("/events")
def list_own_events(user=Depends(require_organiser)):
    with engine.connect() as connection:
        events = connection.execute(
            text("""
                SELECT
                    e.id,
                    e.title,
                    e.category,
                    e.city,
                    e.venue,
                    e.date,
                    e.price,
                    e.currency,
                    (
                        SELECT COUNT(*)
                        FROM seats AS s
                        WHERE s.event_id = e.id
                    ) AS total_seats
                FROM events AS e
                WHERE e.organiser_id = :organiser_id
                ORDER BY e.date, e.id
            """),
            {"organiser_id": user["id"]},
        ).mappings().all()

        return [dict(event) for event in events]


# Update event details without changing the seat layout

@router.post("/events/{event_id}/update")
def update_event(
    event_id: int,
    request: EventUpdate,
    user=Depends(require_organiser),
):
    with engine.begin() as connection:
        event = connection.execute(
            text("""
                UPDATE events
                SET
                    title = :title,
                    category = :category,
                    city = :city,
                    venue = :venue,
                    date = :date,
                    price = :price
                WHERE id = :event_id
                  AND organiser_id = :organiser_id
                RETURNING
                    id, title, category, city, venue,
                    date, price, currency
            """),
            {
                **request.model_dump(),
                "event_id": event_id,
                "organiser_id": user["id"],
            },
        ).mappings().first()

        if event is None:
            raise HTTPException(
                status_code=404,
                detail="Event not found for this organiser",
            )

        response = dict(event)

    return response


# View booking and seat statistics for an owned event

@router.get("/events/{event_id}/overview")
def event_overview(
    event_id: int,
    user=Depends(require_organiser),
):
    with engine.connect() as connection:
        overview = connection.execute(
            text("""
                SELECT
                    e.id,
                    e.title,
                    e.currency,

                    (
                        SELECT COUNT(*)
                        FROM seats AS s
                        WHERE s.event_id = e.id
                    ) AS total_seats,

                    (
                        SELECT COUNT(*)
                        FROM booking_seats AS bs
                        WHERE bs.event_id = e.id
                    ) AS booked_seats,

                    (
                        SELECT COUNT(*)
                        FROM seat_holds AS h
                        JOIN seats AS s
                            ON s.id = h.seat_id
                        WHERE s.event_id = e.id
                          AND h.expires_at > statement_timestamp()
                          AND NOT EXISTS (
                              SELECT 1
                              FROM booking_seats AS bs
                              WHERE bs.seat_id = h.seat_id
                          )
                    ) AS held_seats,

                    (
                        SELECT COUNT(*)
                        FROM bookings AS b
                        WHERE b.event_id = e.id
                          AND b.status = 'confirmed'
                    ) AS confirmed_bookings,

                    (
                        SELECT COUNT(*)
                        FROM bookings AS b
                        WHERE b.event_id = e.id
                          AND b.status = 'cancelled'
                    ) AS cancelled_bookings,

                    (
                        SELECT COALESCE(SUM(b.total), 0)
                        FROM bookings AS b
                        WHERE b.event_id = e.id
                          AND b.status = 'confirmed'
                    ) AS simulated_booking_total

                FROM events AS e
                WHERE e.id = :event_id
                  AND e.organiser_id = :organiser_id
            """),
            {
                "event_id": event_id,
                "organiser_id": user["id"],
            },
        ).mappings().first()

        if overview is None:
            raise HTTPException(
                status_code=404,
                detail="Event not found for this organiser",
            )

        response = dict(overview)

        response["available_seats"] = (
            response["total_seats"]
            - response["booked_seats"]
            - response["held_seats"]
        )

        return response