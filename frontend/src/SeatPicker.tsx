import { useEffect, useRef, useState } from "react";
import { apiFetch } from "./api";

type Seat = {
  id: number;
  event_id: number;
  row_label: string;
  seat_number: number;
  status: "available" | "held" | "booked";
};

type Hold = {
  hold_token: string;
  event_id: number;
  seat_ids: number[];
  seat_labels: string[];
  expires_at: string;
  total: number;
  currency: string;
};

type Booking = {
  booking_id: string;
  event_id: number;
  event_title?: string;
  status: "confirmed" | "cancelled";
  payment_mode: string;
  total: number;
  currency: string;
  created_at: string;
  seat_ids: number[];
  seat_labels: string[];
};

type Props = {
  eventId: number;
  title: string;
  price: number;
  currency: string;
  onClose: () => void;
};

export default function SeatPicker({
  eventId,
  title,
  price,
  currency,
  onClose,
}: Props) {
  const [seats, setSeats] = useState<Seat[]>([]);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [mapError, setMapError] = useState("");
  const [hold, setHold] = useState<Hold | null>(null);
  const [booking, setBooking] = useState<Booking | null>(null);
  const [checkoutUncertain, setCheckoutUncertain] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [refreshVersion, setRefreshVersion] = useState(0);

  const writeInProgress = useRef(false);

  useEffect(() => {
    if (busy) return;

    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function refreshSeats() {
      try {
        const response = await apiFetch(
          `/events/${eventId}/seats`,
          {
            signal: controller.signal,
            cache: "no-store",
          }
        );

        if (!response.ok) {
          throw new Error("Unable to refresh seat availability.");
        }

        const data: Seat[] = await response.json();

        if (
          controller.signal.aborted ||
          writeInProgress.current
        ) {
          return;
        }

        setSeats(data);
        setMapError("");

        setSelectedIds((current) =>
          current.filter((id) =>
            data.some(
              (seat) =>
                seat.id === id && seat.status === "available"
            )
          )
        );
      } catch (error) {
        if (controller.signal.aborted) return;

        setMapError(
          error instanceof Error
            ? error.message
            : "Unable to load seats."
        );
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
          timer = setTimeout(refreshSeats, 5000);
        }
      }
    }

    refreshSeats();

    return () => {
      controller.abort();
      if (timer !== undefined) clearTimeout(timer);
    };
  }, [eventId, refreshVersion, busy]);

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  const holdActive =
    hold !== null &&
    new Date(hold.expires_at).getTime() > now;

  const remainingSeconds = hold
    ? Math.max(
        0,
        Math.ceil(
          (new Date(hold.expires_at).getTime() - now) / 1000
        )
      )
    : 0;

  const countdown =
    `${Math.floor(remainingSeconds / 60)}:` +
    `${remainingSeconds % 60}`.padStart(2, "0");

  const selectedSeats = seats.filter((seat) =>
    selectedIds.includes(seat.id)
  );

  const rows = [...new Set(seats.map((seat) => seat.row_label))];

  function formatMoney(amount: number, unit = currency) {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: unit,
      maximumFractionDigits: 0,
    }).format(amount);
  }

  function toggleSeat(seat: Seat) {
    if (
      writeInProgress.current ||
      holdActive ||
      checkoutUncertain ||
      booking !== null ||
      seat.status !== "available"
    ) {
      return;
    }

    setError("");

    setSelectedIds((current) => {
      if (current.includes(seat.id)) {
        return current.filter((id) => id !== seat.id);
      }

      if (current.length >= 8) return current;

      return [...current, seat.id];
    });
  }

  async function reserveSeats() {
    if (
      selectedIds.length === 0 ||
      writeInProgress.current ||
      holdActive ||
      checkoutUncertain ||
      booking !== null
    ) {
      return;
    }

    const requestedIds = [...selectedIds];

    writeInProgress.current = true;
    setBusy(true);
    setError("");
    setHold(null);

    try {
      const response = await apiFetch(
        `/events/${eventId}/holds`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            seat_ids: requestedIds,
          }),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        if (response.status === 409) setSelectedIds([]);

        throw new Error(
          response.status === 401
            ? "Please log in before reserving seats."
            : typeof data.detail === "string"
              ? data.detail
              : "Unable to reserve seats."
        );
      }

      const confirmedHold: Hold = data;

      setHold(confirmedHold);
      setNow(Date.now());
      setSelectedIds([]);

      setSeats((current) =>
        current.map((seat) =>
          confirmedHold.seat_ids.includes(seat.id)
            ? { ...seat, status: "held" }
            : seat
        )
      );
    } catch (error) {
      setError(
        error instanceof TypeError ||
        error instanceof SyntaxError
          ? "The reservation result could not be confirmed. " +
            "Check availability before trying again."
          : error instanceof Error
            ? error.message
            : "Unable to reserve seats."
      );
    } finally {
      writeInProgress.current = false;
      setBusy(false);
      setRefreshVersion((current) => current + 1);
    }
  }

  async function checkout() {
    if (
      hold === null ||
      writeInProgress.current ||
      booking !== null ||
      (!holdActive && !checkoutUncertain)
    ) {
      return;
    }

    writeInProgress.current = true;
    setBusy(true);
    setError("");

    try {
      const response = await apiFetch(
        `/events/${eventId}/checkout`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            hold_token: hold.hold_token,
          }),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        setCheckoutUncertain(response.status >= 500);

        if (response.status === 409) {
          setHold(null);
          setSelectedIds([]);
        }

        setError(
          response.status === 401
            ? "Your login has expired. Please log in again."
            : typeof data.detail === "string"
              ? data.detail
              : "Checkout failed. Please try again."
        );

        return;
      }

      const confirmedBooking: Booking = data;

      setCheckoutUncertain(false);
      setSelectedIds([]);

      if (confirmedBooking.status === "cancelled") {
        setBooking(null);
        setHold(null);
        setError(
          "This booking was already cancelled. " +
            "Choose available seats to create a new reservation."
        );
        return;
      }

      setBooking(confirmedBooking);

      setSeats((current) =>
        current.map((seat) =>
          confirmedBooking.seat_ids.includes(seat.id)
            ? { ...seat, status: "booked" }
            : seat
        )
      );
    } catch {
      setCheckoutUncertain(true);
      setError(
        "The checkout result could not be confirmed. " +
          "Keep this panel open and click Retry checkout. " +
          "It will reuse the same reservation token."
      );
    } finally {
      writeInProgress.current = false;
      setBusy(false);
      setRefreshVersion((current) => current + 1);
    }
  }

  return (
    <section className="seat-panel" aria-labelledby="seat-heading">
      <div className="section-heading">
        <div>
          <p className="eyebrow">CHOOSE YOUR SPOT</p>
          <h2 id="seat-heading">{title}</h2>
        </div>

        <button
          type="button"
          className="secondary-button"
          onClick={onClose}
          disabled={busy}
        >
          Close seat selection
        </button>
      </div>

      {loading && <p role="status">Loading seats…</p>}

      {mapError && (
        <p className="error" role="alert">{mapError}</p>
      )}

      {error && (
        <p className="error" role="alert">{error}</p>
      )}

      {!loading && seats.length === 0 && !mapError && (
        <p>No seats have been added for this event.</p>
      )}

      {!loading && seats.length > 0 && (
        <>
          <div className="stage">STAGE</div>

          <div className="seat-map">
            {rows.map((row) => (
              <div className="seat-row" key={row}>
                {seats
                  .filter((seat) => seat.row_label === row)
                  .map((seat) => {
                    const selected = selectedIds.includes(seat.id);

                    const mine =
                      holdActive &&
                      hold !== null &&
                      seat.status !== "booked" &&
                      hold.seat_ids.includes(seat.id);

                    const label =
                      `${seat.row_label}${seat.seat_number}`;

                    const state =
                      seat.status === "booked"
                        ? "booked"
                        : mine
                          ? "your-hold"
                          : seat.status === "held"
                            ? "held"
                            : selected
                              ? "selected"
                              : "";

                    const description =
                      seat.status === "booked"
                        ? "booked"
                        : mine
                          ? "reserved for you"
                          : seat.status === "held"
                            ? "temporarily unavailable"
                            : "available";

                    return (
                      <button
                        type="button"
                        key={seat.id}
                        className={`seat ${state}`}
                        disabled={
                          seat.status !== "available" ||
                          busy ||
                          holdActive ||
                          checkoutUncertain ||
                          booking !== null
                        }
                        aria-label={`Seat ${label}, ${description}`}
                        aria-pressed={selected || mine}
                        onClick={() => toggleSeat(seat)}
                      >
                        {label}
                      </button>
                    );
                  })}
              </div>
            ))}
          </div>

          <p className="seat-help">
            Purple: selected · Grey: held · Green: your hold ·
            Dark: booked
          </p>

          {booking ? (
            <div className="hold-success" role="status">
              <h3>Booking confirmed!</h3>
              <p>{booking.event_title || title}</p>
              <p>Seats: {booking.seat_labels.join(", ")}</p>
              <p>
                Total: {formatMoney(booking.total, booking.currency)}
              </p>
              <p className="booking-reference">
                Booking ID: {booking.booking_id}
              </p>
              <p>Simulated payment only. No money was charged.</p>
            </div>
          ) : hold && (holdActive || checkoutUncertain) ? (
            <div className="hold-success">
              <h3>
                {checkoutUncertain
                  ? "Confirm your checkout result"
                  : "Seats reserved for you"}
              </h3>

              <p>Seats: {hold.seat_labels.join(", ")}</p>

              <p>
                Reservation total:{" "}
                {formatMoney(hold.total, hold.currency)}
              </p>

              <p>
                Hold time remaining: <strong>{countdown}</strong>
              </p>

              <button
                type="button"
                className="view-seats-button"
                onClick={checkout}
                disabled={busy}
              >
                {busy
                  ? "Processing…"
                  : checkoutUncertain
                    ? "Retry checkout"
                    : "Complete simulated payment"}
              </button>

              <p>
                No real payment is processed. Your reservation total
                is fixed until this hold expires.
              </p>

              <p>
                Keep this panel open until checkout is confirmed.
              </p>
            </div>
          ) : (
            <>
              {hold && (
                <p role="status">
                  Your hold has expired. Select available seats
                  to start again.
                </p>
              )}

              <div
                className="selection-summary"
                aria-live="polite"
              >
                <p>
                  <strong>Selected seats: </strong>
                  {selectedSeats.length
                    ? selectedSeats
                        .map(
                          (seat) =>
                            `${seat.row_label}${seat.seat_number}`
                        )
                        .join(", ")
                    : "None"}
                </p>

                <p>
                  <strong>
                    Estimated total:{" "}
                    {formatMoney(selectedSeats.length * price)}
                  </strong>
                </p>
              </div>

              {selectedIds.length >= 8 && (
                <p className="seat-help">
                  Maximum 8 seats per reservation.
                </p>
              )}

              <button
                type="button"
                className="view-seats-button"
                onClick={reserveSeats}
                disabled={
                  busy ||
                  selectedIds.length === 0 ||
                  Boolean(mapError)
                }
              >
                {busy ? "Reserving…" : "Reserve selected seats"}
              </button>

              <p className="seat-help">
                Select up to 8 seats. Reservations last 5 minutes.
                The final reservation total comes from the server.
              </p>
            </>
          )}
        </>
      )}
    </section>
  );
}