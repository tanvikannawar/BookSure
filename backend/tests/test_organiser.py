from uuid import UUID

from sqlalchemy import text

import main


# Helpers

def event_payload():
    return {
        "title": "College Cultural Evening",
        "category": "Cultural",
        "city": "Pune",
        "venue": "College Auditorium",
        "date": "2027-02-20",
        "price": 0,
        "rows": 4,
        "seats_per_row": 8,
    }


def organiser_account(client, account, email):
    headers = account(email)

    response = client.get(
        "/auth/me",
        headers=headers,
    )

    assert response.status_code == 200

    user_id = UUID(response.json()["id"])

    assert main.engine.url.database == "booksure_test"

    with main.engine.begin() as connection:
        connection.execute(
            text("""
                UPDATE users
                SET role = 'organiser'
                WHERE id = :user_id
            """),
            {"user_id": user_id},
        )

    return headers, str(user_id)


# 1. Event creation requires login

def test_event_creation_requires_login(client):
    response = client.post(
        "/organiser/events",
        json=event_payload(),
    )

    assert response.status_code == 401


# 2. Customers cannot create events

def test_customer_cannot_create_events(client, account):
    headers = account("customer@example.com")

    response = client.post(
        "/organiser/events",
        headers=headers,
        json=event_payload(),
    )

    assert response.status_code == 403


# 3. Organisers can create events and seats

def test_organiser_creates_event_and_seats(client, account):
    headers, user_id = organiser_account(
        client,
        account,
        "organiser@example.com",
    )

    response = client.post(
        "/organiser/events",
        headers=headers,
        json=event_payload(),
    )

    assert response.status_code == 201, response.text

    event = response.json()

    assert event["organiser_id"] == user_id
    assert event["total_seats"] == 32
    assert event["price"] == 0

    seats_response = client.get(
        f"/events/{event['id']}/seats"
    )

    assert seats_response.status_code == 200

    seats = seats_response.json()

    assert len(seats) == 32
    assert seats[0]["row_label"] == "A"
    assert seats[0]["seat_number"] == 1
    assert seats[-1]["row_label"] == "D"
    assert seats[-1]["seat_number"] == 8

    own_events = client.get(
        "/organiser/events",
        headers=headers,
    )

    assert own_events.status_code == 200

    assert [
        item["id"] for item in own_events.json()
    ] == [event["id"]]


# 4. Organisers only list their own events

def test_organiser_only_lists_their_own_events(client, account):
    first, _ = organiser_account(
        client,
        account,
        "first@example.com",
    )

    second, _ = organiser_account(
        client,
        account,
        "second@example.com",
    )

    created = client.post(
        "/organiser/events",
        headers=first,
        json=event_payload(),
    )

    assert created.status_code == 201

    other_events = client.get(
        "/organiser/events",
        headers=second,
    )

    assert other_events.status_code == 200
    assert other_events.json() == []


# 5. Owners can edit their event details

def test_owner_can_edit_event_details(client, account):
    headers, _ = organiser_account(
        client,
        account,
        "editor@example.com",
    )

    created = client.post(
        "/organiser/events",
        headers=headers,
        json=event_payload(),
    )

    assert created.status_code == 201

    event_id = created.json()["id"]

    changes = {
        "title": "Updated Cultural Evening",
        "category": "Cultural",
        "city": "Mumbai",
        "venue": "Updated Auditorium",
        "date": "2027-03-20",
        "price": 250,
    }

    updated = client.post(
        f"/organiser/events/{event_id}/update",
        headers=headers,
        json=changes,
    )

    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == changes["title"]
    assert updated.json()["price"] == 250

    public_event = client.get(
        f"/events/{event_id}"
    )

    assert public_event.status_code == 200
    assert public_event.json()["venue"] == changes["venue"]

    seats_response = client.get(
        f"/events/{event_id}/seats"
    )

    assert seats_response.status_code == 200
    assert len(seats_response.json()) == 32


# 6. Other organisers cannot edit or view private statistics

def test_other_organiser_cannot_edit_or_view_overview(
    client,
    account,
):
    owner, _ = organiser_account(
        client,
        account,
        "owner@example.com",
    )

    other, _ = organiser_account(
        client,
        account,
        "other@example.com",
    )

    created = client.post(
        "/organiser/events",
        headers=owner,
        json=event_payload(),
    )

    assert created.status_code == 201

    event_id = created.json()["id"]

    changes = event_payload()
    changes.pop("rows")
    changes.pop("seats_per_row")
    changes["title"] = "Unauthorised change"

    rejected_update = client.post(
        f"/organiser/events/{event_id}/update",
        headers=other,
        json=changes,
    )

    rejected_overview = client.get(
        f"/organiser/events/{event_id}/overview",
        headers=other,
    )

    assert rejected_update.status_code == 404
    assert rejected_overview.status_code == 404

    unchanged = client.get(
        f"/events/{event_id}"
    )

    assert unchanged.status_code == 200
    assert unchanged.json()["title"] == event_payload()["title"]


# 7. Customers cannot edit events or view organiser statistics

def test_customer_cannot_edit_or_view_overview(client, account):
    owner, _ = organiser_account(
        client,
        account,
        "organiser@example.com",
    )

    customer = account("customer@example.com")

    created = client.post(
        "/organiser/events",
        headers=owner,
        json=event_payload(),
    )

    assert created.status_code == 201

    event_id = created.json()["id"]

    changes = event_payload()
    changes.pop("rows")
    changes.pop("seats_per_row")

    rejected_update = client.post(
        f"/organiser/events/{event_id}/update",
        headers=customer,
        json=changes,
    )

    rejected_overview = client.get(
        f"/organiser/events/{event_id}/overview",
        headers=customer,
    )

    assert rejected_update.status_code == 403
    assert rejected_overview.status_code == 403


# 8. Statistics track reservations, bookings and cancellation

def test_overview_tracks_holds_bookings_and_cancellation(
    client,
    account,
):
    owner, _ = organiser_account(
        client,
        account,
        "organiser@example.com",
    )

    customer = account("visitor@example.com")

    payload = event_payload()
    payload["price"] = 100

    created = client.post(
        "/organiser/events",
        headers=owner,
        json=payload,
    )

    assert created.status_code == 201

    event_id = created.json()["id"]

    seats_response = client.get(
        f"/events/{event_id}/seats"
    )

    assert seats_response.status_code == 200

    seats = seats_response.json()
    seat_ids = [seats[0]["id"], seats[1]["id"]]

    held = client.post(
        f"/events/{event_id}/holds",
        headers=customer,
        json={"seat_ids": seat_ids},
    )

    assert held.status_code == 201

    overview_path = (
        f"/organiser/events/{event_id}/overview"
    )

    held_response = client.get(
        overview_path,
        headers=owner,
    )

    assert held_response.status_code == 200

    held_overview = held_response.json()

    assert held_overview["total_seats"] == 32
    assert held_overview["held_seats"] == 2
    assert held_overview["available_seats"] == 30
    assert held_overview["simulated_booking_total"] == 0

    booked = client.post(
        f"/events/{event_id}/checkout",
        headers=customer,
        json={
            "hold_token": held.json()["hold_token"],
        },
    )

    assert booked.status_code == 200

    booked_response = client.get(
        overview_path,
        headers=owner,
    )

    assert booked_response.status_code == 200

    booked_overview = booked_response.json()

    assert booked_overview["booked_seats"] == 2
    assert booked_overview["held_seats"] == 0
    assert booked_overview["confirmed_bookings"] == 1
    assert booked_overview["simulated_booking_total"] == 200

    cancelled = client.post(
        f"/bookings/{booked.json()['booking_id']}/cancel",
        headers=customer,
    )

    assert cancelled.status_code == 200

    final_response = client.get(
        overview_path,
        headers=owner,
    )

    assert final_response.status_code == 200

    final_overview = final_response.json()

    assert final_overview["booked_seats"] == 0
    assert final_overview["available_seats"] == 32
    assert final_overview["confirmed_bookings"] == 0
    assert final_overview["cancelled_bookings"] == 1
    assert final_overview["simulated_booking_total"] == 0