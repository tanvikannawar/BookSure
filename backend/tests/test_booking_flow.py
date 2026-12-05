from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import text

import main


# Helpers

def reserve(client, headers, seat_ids):
    response = client.post(
        "/events/1/holds",
        headers=headers,
        json={"seat_ids": seat_ids},
    )

    assert response.status_code == 201, response.text
    return response.json()


def checkout(client, headers, hold):
    response = client.post(
        "/events/1/checkout",
        headers=headers,
        json={"hold_token": hold["hold_token"]},
    )

    assert response.status_code == 200, response.text
    return response.json()


def expire_hold(hold_token):
    assert main.engine.url.database == "booksure_test"

    with main.engine.begin() as connection:
        actual_database = connection.execute(
            text("SELECT current_database()")
        ).scalar_one()

        assert actual_database == "booksure_test"

        connection.execute(
            text("""
                UPDATE seat_holds
                SET
                    created_at = clock_timestamp() - INTERVAL '10 minutes',
                    expires_at = clock_timestamp() - INTERVAL '1 minute'
                WHERE hold_token = :hold_token
            """),
            {"hold_token": UUID(hold_token)},
        )


# 1. Authentication required

def test_reservation_requires_login(client):
    response = client.post(
        "/events/1/holds",
        json={"seat_ids": [1]},
    )

    assert response.status_code == 401

    seats = client.get("/events/1/seats").json()

    assert all(
        seat["status"] == "available"
        for seat in seats
    )


# 2. Repeated checkout creates one booking

def test_repeated_checkout_creates_one_booking(client, account):
    headers = account("customer@example.com")
    hold = reserve(client, headers, [1, 2])

    first = checkout(client, headers, hold)
    second = checkout(client, headers, hold)

    assert first["booking_id"] == second["booking_id"]
    assert first["created_at"] == second["created_at"]
    assert first["total"] == 998
    assert first["event_title"] == "Test Comedy Event"

    history = client.get(
        "/me/bookings",
        headers=headers,
    )

    assert history.status_code == 200
    assert len(history.json()) == 1

    seats = client.get("/events/1/seats").json()

    status = {
        seat["id"]: seat["status"]
        for seat in seats
    }

    assert status[1] == "booked"
    assert status[2] == "booked"
    assert status[3] == "available"


# 3. Account ownership is enforced

def test_other_account_cannot_checkout_or_cancel(client, account):
    owner = account("owner@example.com")
    other = account("other@example.com")

    hold = reserve(client, owner, [1])

    rejected_checkout = client.post(
        "/events/1/checkout",
        headers=other,
        json={"hold_token": hold["hold_token"]},
    )

    assert rejected_checkout.status_code in (404, 409)

    booking = checkout(client, owner, hold)

    rejected_cancel = client.post(
        f"/bookings/{booking['booking_id']}/cancel",
        headers=other,
    )

    assert rejected_cancel.status_code == 404

    other_history = client.get(
        "/me/bookings",
        headers=other,
    )

    assert other_history.status_code == 200
    assert other_history.json() == []

    owner_history = client.get(
        "/me/bookings",
        headers=owner,
    )

    assert owner_history.status_code == 200
    assert owner_history.json()[0]["status"] == "confirmed"


# 4. Failed multi-seat reservations roll back

def test_failed_multi_seat_hold_rolls_back_earlier_seat(
    client,
    account,
):
    owner = account("owner@example.com")
    other = account("other@example.com")

    # Seat 1 is processed before the conflicting seat 2.
    reserve(client, owner, [2])

    rejected = client.post(
        "/events/1/holds",
        headers=other,
        json={"seat_ids": [1, 2]},
    )

    assert rejected.status_code == 409

    seats = client.get("/events/1/seats").json()

    status = {
        seat["id"]: seat["status"]
        for seat in seats
    }

    assert status[1] == "available"
    assert status[2] == "held"

    # Seat 1 remains reservable after the failed request.
    reserve(client, other, [1])


# 5. Cancellation preserves history and releases seats

def test_cancellation_preserves_history_and_releases_seat(
    client,
    account,
):
    owner = account("owner@example.com")
    other = account("other@example.com")

    hold = reserve(client, owner, [1])
    booking = checkout(client, owner, hold)

    path = f"/bookings/{booking['booking_id']}/cancel"

    first = client.post(path, headers=owner)
    second = client.post(path, headers=owner)

    assert first.status_code == 200
    assert second.status_code == 200

    cancelled = first.json()

    assert cancelled["status"] == "cancelled"
    assert cancelled["seat_labels"] == ["A1"]
    assert cancelled["cancelled_at"] is not None

    assert (
        second.json()["cancelled_at"]
        == cancelled["cancelled_at"]
    )

    new_hold = reserve(client, other, [1])
    new_booking = checkout(client, other, new_hold)

    assert new_booking["booking_id"] != booking["booking_id"]

    history_response = client.get(
        "/me/bookings",
        headers=owner,
    )

    assert history_response.status_code == 200

    history = history_response.json()

    assert len(history) == 1
    assert history[0]["status"] == "cancelled"
    assert history[0]["seat_labels"] == ["A1"]


# 6. Expired holds cannot complete checkout

def test_expired_hold_cannot_be_checked_out(client, account):
    headers = account("expiry@example.com")
    hold = reserve(client, headers, [1])

    expire_hold(hold["hold_token"])

    response = client.post(
        "/events/1/checkout",
        headers=headers,
        json={"hold_token": hold["hold_token"]},
    )

    assert response.status_code == 409

    history = client.get(
        "/me/bookings",
        headers=headers,
    )

    assert history.status_code == 200
    assert history.json() == []

    seats = client.get("/events/1/seats").json()

    seat = next(
        item for item in seats
        if item["id"] == 1
    )

    assert seat["status"] == "available"


# 7. Expired seats can be reserved by another account

def test_expired_seat_can_be_reserved_by_another_account(
    client,
    account,
):
    owner = account("first@example.com")
    other = account("second@example.com")

    old_hold = reserve(client, owner, [1])

    expire_hold(old_hold["hold_token"])

    new_hold = reserve(client, other, [1])

    assert (
        new_hold["hold_token"]
        != old_hold["hold_token"]
    )

    rejected = client.post(
        "/events/1/checkout",
        headers=owner,
        json={"hold_token": old_hold["hold_token"]},
    )

    assert rejected.status_code == 409

    booking = checkout(client, other, new_hold)

    assert booking["status"] == "confirmed"
    assert booking["seat_labels"] == ["A1"]


# 8. Competing requests produce one successful reservation

def test_competing_requests_only_one_reserves_the_seat(
    client,
    account,
):
    first = account("concurrent1@example.com")
    second = account("concurrent2@example.com")

    start = Barrier(2)

    def request_hold(headers):
        with TestClient(main.app) as worker_client:
            start.wait(timeout=10)

            return worker_client.post(
                "/events/1/holds",
                headers=headers,
                json={"seat_ids": [1]},
            )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_future = executor.submit(
            request_hold,
            first,
        )

        second_future = executor.submit(
            request_hold,
            second,
        )

        responses = [
            first_future.result(timeout=20),
            second_future.result(timeout=20),
        ]

    assert sorted(
        response.status_code
        for response in responses
    ) == [201, 409]

    winner_index = next(
        index
        for index, response in enumerate(responses)
        if response.status_code == 201
    )

    winner_headers = [first, second][winner_index]
    loser_headers = [first, second][1 - winner_index]

    winning_hold = responses[winner_index].json()

    with main.engine.connect() as connection:
        count = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM seat_holds
                WHERE seat_id = 1
            """)
        ).scalar_one()

    assert count == 1

    booking = checkout(
        client,
        winner_headers,
        winning_hold,
    )

    assert booking["seat_labels"] == ["A1"]

    loser_history = client.get(
        "/me/bookings",
        headers=loser_headers,
    )

    assert loser_history.status_code == 200
    assert loser_history.json() == []


# 9. Checkout keeps the original reservation price

def test_checkout_uses_reserved_price_after_event_price_changes(
    client,
    account,
):
    headers = account("price@example.com")

    hold = reserve(client, headers, [1, 2])

    assert hold["total"] == 998
    assert hold["currency"] == "INR"

    assert main.engine.url.database == "booksure_test"

    with main.engine.begin() as connection:
        connection.execute(
            text("""
                UPDATE events
                SET price = 799
                WHERE id = 1
            """)
        )

    booking = checkout(client, headers, hold)

    assert booking["total"] == 998
    assert booking["currency"] == "INR"

    # New reservations receive the updated price.
    new_hold = reserve(client, headers, [3])

    assert new_hold["total"] == 799


# 10. New accounts start as customers

def test_new_account_has_customer_role(client, account):
    headers = account("rolecheck@example.com")

    response = client.get(
        "/auth/me",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["role"] == "customer"


# 11. Registration cannot grant organiser access

def test_registration_cannot_assign_organiser_role(client):
    response = client.post(
        "/auth/register",
        json={
            "full_name": "Role Test",
            "email": "roleattempt@example.com",
            "password": "BookSure-test-password!",
            "role": "organiser",
        },
    )

    assert response.status_code == 422

    with main.engine.connect() as connection:
        count = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM users
                WHERE email = :email
            """),
            {"email": "roleattempt@example.com"},
        ).scalar_one()

    assert count == 0