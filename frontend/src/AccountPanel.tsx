import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  apiFetch,
  AUTH_EVENT,
  getToken,
  setToken,
} from "./api";

type User = {
  id: string;
  full_name: string;
  email: string;
};

type Booking = {
  booking_id: string;
  event_id: number;
  status: "confirmed" | "cancelled";
  total: number;
  currency: string;
  created_at: string;
  cancelled_at: string | null;
  seat_labels: string[];
};

type Mode = "login" | "register";

function getErrorMessage(data: unknown, fallback: string): string {
  if (typeof data !== "object" || data === null) {
    return fallback;
  }

  const detail = (data as { detail?: unknown }).detail;

  if (typeof detail === "string") {
    return detail;
  }

  if (Array.isArray(detail)) {
    const messages = detail
      .map((item: unknown) => {
        if (
          typeof item === "object" &&
          item !== null &&
          "msg" in item &&
          typeof item.msg === "string"
        ) {
          return item.msg;
        }

        return "";
      })
      .filter(Boolean);

    if (messages.length > 0) {
      return messages.join(". ");
    }
  }

  return fallback;
}

export default function AccountPanel() {
  const [mode, setMode] = useState<Mode>("login");
  const [user, setUser] = useState<User | null>(null);

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [authVersion, setAuthVersion] = useState(0);

  const [showBookings, setShowBookings] = useState(false);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [bookingsLoading, setBookingsLoading] = useState(false);
  const [bookingsError, setBookingsError] = useState("");
  const [bookingsMessage, setBookingsMessage] = useState("");
  const [bookingsVersion, setBookingsVersion] = useState(0);

  const [cancellingId, setCancellingId] = useState<string | null>(
    null
  );

  // Prevent repeated clicks before React updates the button state.
  const cancellationInProgress = useRef(false);

  // Incremented whenever authentication changes.
  // Old requests must not update a different account's screen.
  const accountGeneration = useRef(0);

  useEffect(() => {
    function onAuthChanged() {
      accountGeneration.current += 1;

      setUser(null);
      setBookings([]);
      setShowBookings(false);
      setBookingsError("");
      setBookingsMessage("");
      setBookingsLoading(false);
      setCancellingId(null);

      cancellationInProgress.current = false;

      setPassword("");
      setError("");
      setMessage("");
      setChecking(true);
      setAuthVersion((current) => current + 1);
    }

    window.addEventListener(AUTH_EVENT, onAuthChanged);

    return () => {
      window.removeEventListener(AUTH_EVENT, onAuthChanged);
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    async function loadUser() {
      if (!getToken()) {
        setUser(null);
        setChecking(false);
        return;
      }

      setChecking(true);
      setError("");

      try {
        const response = await apiFetch("/auth/me", {
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error("Please log in again.");
        }

        const data: User = await response.json();

        if (!controller.signal.aborted) {
          setUser(data);
        }
      } catch (error) {
        if (controller.signal.aborted) return;

        setUser(null);

        setError(
          error instanceof Error
            ? error.message
            : "Unable to verify your login."
        );
      } finally {
        if (!controller.signal.aborted) {
          setChecking(false);
        }
      }
    }

    loadUser();

    return () => controller.abort();
  }, [authVersion]);

  useEffect(() => {
    if (!showBookings || !user) return;

    const controller = new AbortController();
    const generation = accountGeneration.current;

    async function loadBookings() {
      setBookingsLoading(true);
      setBookingsError("");
      setBookings([]);

      try {
        const response = await apiFetch("/me/bookings", {
          signal: controller.signal,
        });

        const data = await response.json();

        if (!response.ok) {
          throw new Error(
            getErrorMessage(
              data,
              "Unable to load your bookings."
            )
          );
        }

        if (
          !controller.signal.aborted &&
          generation === accountGeneration.current
        ) {
          setBookings(data as Booking[]);
        }
      } catch (error) {
        if (
          controller.signal.aborted ||
          generation !== accountGeneration.current
        ) {
          return;
        }

        setBookingsError(
          error instanceof Error
            ? error.message
            : "Unable to load your bookings."
        );
      } finally {
        if (
          !controller.signal.aborted &&
          generation === accountGeneration.current
        ) {
          setBookingsLoading(false);
        }
      }
    }

    loadBookings();

    return () => controller.abort();
  }, [showBookings, user, bookingsVersion]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    setBusy(true);
    setError("");
    setMessage("");

    try {
      const path =
        mode === "register"
          ? "/auth/register"
          : "/auth/login";

      const body =
        mode === "register"
          ? {
              full_name: fullName.trim(),
              email: email.trim(),
              password,
            }
          : {
              email: email.trim(),
              password,
            };

      const response = await apiFetch(path, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          getErrorMessage(
            data,
            "Unable to complete your request."
          )
        );
      }

      setPassword("");

      if (mode === "register") {
        setMode("login");
        setMessage(
          "Account created. Log in to start booking."
        );
      } else {
        setToken(data.access_token);
      }
    } catch (error) {
      setError(
        error instanceof Error
          ? error.message
          : "Unable to connect to the server."
      );
    } finally {
      setBusy(false);
    }
  }

  function switchMode(nextMode: Mode) {
    setMode(nextMode);
    setError("");
    setMessage("");
    setPassword("");
  }

  async function cancelBooking(booking: Booking) {
    if (
      cancellationInProgress.current ||
      bookingsLoading ||
      booking.status !== "confirmed"
    ) {
      return;
    }

    const confirmed = window.confirm(
      `Cancel booking for seats ${booking.seat_labels.join(", ")}?`
    );

    if (!confirmed) return;

    const generation = accountGeneration.current;

    cancellationInProgress.current = true;
    setCancellingId(booking.booking_id);
    setBookingsError("");
    setBookingsMessage("");

    try {
      const response = await apiFetch(
        `/bookings/${booking.booking_id}/cancel`,
        {
          method: "POST",
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          getErrorMessage(
            data,
            "Unable to cancel this booking."
          )
        );
      }

      if (generation !== accountGeneration.current) {
        return;
      }

      const updatedBooking: Booking = data;

      setBookings((current) =>
        current.map((item) =>
          item.booking_id === updatedBooking.booking_id
            ? updatedBooking
            : item
        )
      );

      setBookingsMessage(
        `Booking cancelled for seats ${
          updatedBooking.seat_labels.join(", ")
        }.`
      );
    } catch (error) {
      if (generation !== accountGeneration.current) {
        return;
      }

      setBookingsError(
        error instanceof TypeError ||
        error instanceof SyntaxError
          ? "The cancellation result could not be confirmed. " +
            "Refresh bookings to check its status before trying again."
          : error instanceof Error
            ? error.message
            : "Unable to confirm cancellation. Refresh bookings."
      );
    } finally {
      if (generation === accountGeneration.current) {
        cancellationInProgress.current = false;
        setCancellingId(null);
      }
    }
  }

  function formatMoney(amount: number, currency: string) {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency,
      maximumFractionDigits: 0,
    }).format(amount);
  }

  if (checking) {
    return (
      <section className="account-panel">
        <p role="status">Checking login…</p>
      </section>
    );
  }

  return (
    <section
      className="account-panel"
      aria-labelledby="account-heading"
    >
      {user ? (
        <>
          <div className="section-heading">
            <div>
              <p className="eyebrow">YOUR ACCOUNT</p>

              <h2 id="account-heading">
                Hello, {user.full_name}
              </h2>

              <p>{user.email}</p>
            </div>

            <div className="account-actions">
              <button
                type="button"
                className="secondary-button"
                disabled={cancellingId !== null}
                onClick={() => {
                  setBookingsMessage("");
                  setShowBookings((current) => !current);
                }}
              >
                {showBookings
                  ? "Hide bookings"
                  : "My bookings"}
              </button>

              <button
                type="button"
                className="secondary-button"
                disabled={cancellingId !== null}
                onClick={() => setToken(null)}
              >
                Log out
              </button>
            </div>
          </div>

          {showBookings && (
            <div>
              <div className="section-heading">
                <h3>Your bookings</h3>

                <button
                  type="button"
                  className="secondary-button"
                  disabled={
                    bookingsLoading ||
                    cancellingId !== null
                  }
                  onClick={() => {
                    setBookingsMessage("");
                    setBookingsVersion(
                      (current) => current + 1
                    );
                  }}
                >
                  Refresh bookings
                </button>
              </div>

              {bookingsLoading && (
                <p role="status">
                  Loading your bookings…
                </p>
              )}

              {bookingsError && (
                <p className="error" role="alert">
                  {bookingsError}
                </p>
              )}

              {bookingsMessage && (
                <p
                  className="account-success"
                  role="status"
                >
                  {bookingsMessage}
                </p>
              )}

              {!bookingsLoading &&
                !bookingsError &&
                bookings.length === 0 && (
                  <p>
                    No bookings yet. Explore an event
                    to get started.
                  </p>
                )}

              <div className="booking-list">
                {bookings.map((booking) => (
                  <article
                    className="booking-item"
                    key={booking.booking_id}
                  >
                    <div className="booking-card-heading">
                      <h3>
                        Event #{booking.event_id}
                      </h3>

                      <span
                        className={
                          `booking-status ${booking.status}`
                        }
                      >
                        {booking.status}
                      </span>
                    </div>

                    <p>
                      Seats:{" "}
                      <strong>
                        {booking.seat_labels.join(", ")}
                      </strong>
                    </p>

                    <p>
                      Booking total:{" "}
                      {formatMoney(
                        booking.total,
                        booking.currency
                      )}
                    </p>

                    <p>
                      Booked on:{" "}
                      {new Date(
                        booking.created_at
                      ).toLocaleString("en-IN")}
                    </p>

                    <p className="booking-reference">
                      Booking ID: {booking.booking_id}
                    </p>

                    <p>
                      Simulated payment — no real
                      money was charged.
                    </p>

                    {booking.status === "cancelled" &&
                      booking.cancelled_at && (
                        <p>
                          Cancelled on:{" "}
                          {new Date(
                            booking.cancelled_at
                          ).toLocaleString("en-IN")}
                        </p>
                      )}

                    {booking.status === "confirmed" && (
                      <button
                        type="button"
                        className="cancel-booking-button"
                        disabled={
                          cancellingId !== null ||
                          bookingsLoading
                        }
                        onClick={() =>
                          cancelBooking(booking)
                        }
                      >
                        {cancellingId ===
                        booking.booking_id
                          ? "Cancelling…"
                          : "Cancel booking"}
                      </button>
                    )}
                  </article>
                ))}
              </div>
            </div>
          )}
        </>
      ) : (
        <>
          <p className="eyebrow">YOUR ACCOUNT</p>

          <h2 id="account-heading">
            {mode === "login"
              ? "Welcome back"
              : "Create your account"}
          </h2>

          <p>
            Browse freely. Log in to reserve seats
            and book tickets.
          </p>

          <div className="account-actions">
            <button
              type="button"
              className="secondary-button"
              aria-pressed={mode === "login"}
              disabled={busy}
              onClick={() => switchMode("login")}
            >
              Log in
            </button>

            <button
              type="button"
              className="secondary-button"
              aria-pressed={mode === "register"}
              disabled={busy}
              onClick={() => switchMode("register")}
            >
              Register
            </button>
          </div>

          <form
            className="account-form"
            onSubmit={submit}
          >
            {mode === "register" && (
              <label>
                Full name
                <input
                  value={fullName}
                  onChange={(event) =>
                    setFullName(event.target.value)
                  }
                  autoComplete="name"
                  maxLength={100}
                  disabled={busy}
                  required
                />
              </label>
            )}

            <label>
              Email
              <input
                type="email"
                value={email}
                onChange={(event) =>
                  setEmail(event.target.value)
                }
                autoComplete="username"
                maxLength={254}
                disabled={busy}
                required
              />
            </label>

            <label>
              Password
              <input
                type="password"
                value={password}
                onChange={(event) =>
                  setPassword(event.target.value)
                }
                autoComplete={
                  mode === "register"
                    ? "new-password"
                    : "current-password"
                }
                minLength={
                  mode === "register" ? 12 : 1
                }
                maxLength={128}
                disabled={busy}
                required
              />
            </label>

            {mode === "register" && (
              <p>
                Use a password between 12 and
                128 characters.
              </p>
            )}

            <button
              className="view-seats-button"
              type="submit"
              disabled={busy}
            >
              {busy
                ? "Please wait…"
                : mode === "register"
                  ? "Create account"
                  : "Log in"}
            </button>
          </form>

          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}

          {message && (
            <p
              className="account-success"
              role="status"
            >
              {message}
            </p>
          )}
        </>
      )}
    </section>
  );
}