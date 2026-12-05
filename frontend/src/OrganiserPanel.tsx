import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { apiFetch } from "./api";

type OrganiserEvent = {
  id: number;
  title: string;
  category: string;
  city: string;
  venue: string;
  date: string;
  price: number;
  currency: string;
  total_seats: number;
};

type Overview = {
  id: number;
  title: string;
  currency: string;
  total_seats: number;
  booked_seats: number;
  held_seats: number;
  available_seats: number;
  confirmed_bookings: number;
  cancelled_bookings: number;
  simulated_booking_total: number;
};

type EventDetails = {
  title: string;
  category: string;
  city: string;
  venue: string;
  date: string;
  price: number;
};

function errorMessage(data: unknown, fallback: string): string {
  if (typeof data !== "object" || data === null) {
    return fallback;
  }

  const detail = (data as { detail?: unknown }).detail;

  if (typeof detail === "string") return detail;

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

    if (messages.length) return messages.join(". ");
  }

  return fallback;
}

function formatMoney(amount: number, currency: string) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency,
    maximumFractionDigits: 0,
  }).format(amount);
}

function formatDate(value: string) {
  return new Date(`${value}T00:00:00`).toLocaleDateString(
    "en-IN",
    {
      day: "numeric",
      month: "long",
      year: "numeric",
    }
  );
}


// Shared form for creating and editing events.

type EventFormProps = {
  event?: OrganiserEvent;
  onSaved: (message: string) => void;
  onCancel?: () => void;
};

function EventForm({
  event,
  onSaved,
  onCancel,
}: EventFormProps) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const requestInProgress = useRef(false);
  const controllerRef = useRef<AbortController | null>(null);

  const editing = event !== undefined;

  useEffect(() => {
    return () => controllerRef.current?.abort();
  }, []);

  async function submit(formEvent: FormEvent<HTMLFormElement>) {
    formEvent.preventDefault();

    if (requestInProgress.current) return;

    const form = formEvent.currentTarget;
    const fields = new FormData(form);

    const details: EventDetails = {
      title: String(fields.get("title") ?? "").trim(),
      category: String(fields.get("category") ?? "").trim(),
      city: String(fields.get("city") ?? "").trim(),
      venue: String(fields.get("venue") ?? "").trim(),
      date: String(fields.get("date") ?? ""),
      price: Number(fields.get("price")),
    };

    if (
      !details.title ||
      !details.category ||
      !details.city ||
      !details.venue ||
      !details.date
    ) {
      setError("Complete all event details.");
      return;
    }

    if (
      !Number.isInteger(details.price) ||
      details.price < 0 ||
      details.price > 10_000_000
    ) {
      setError("Enter a whole-number price between 0 and 10000000.");
      return;
    }

    const rows = Number(fields.get("rows"));
    const seatsPerRow = Number(fields.get("seats_per_row"));

    if (
      !editing &&
      (
        !Number.isInteger(rows) ||
        rows < 1 ||
        rows > 26 ||
        !Number.isInteger(seatsPerRow) ||
        seatsPerRow < 1 ||
        seatsPerRow > 8
      )
    ) {
      setError("Use 1–26 rows and 1–8 seats per row.");
      return;
    }

    const payload = editing
      ? details
      : {
          ...details,
          rows,
          seats_per_row: seatsPerRow,
        };

    const path = editing
      ? `/organiser/events/${event.id}/update`
      : "/organiser/events";

    const controller = new AbortController();

    controllerRef.current = controller;
    requestInProgress.current = true;

    setSaving(true);
    setError("");

    try {
      const response = await apiFetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          errorMessage(data, "Unable to save this event.")
        );
      }

      if (controller.signal.aborted) return;

      if (!editing) form.reset();

      onSaved(
        editing
          ? `${data.title} updated. Refresh the main page to update Discover events.`
          : `${data.title} created with ${data.total_seats} seats. ` +
              "Refresh the main page to see it in Discover events."
      );
    } catch (error) {
      if (controller.signal.aborted) return;

      setError(
        error instanceof TypeError ||
        error instanceof SyntaxError
          ? "The save result could not be confirmed. " +
            "Refresh My events before submitting again."
          : error instanceof Error
            ? error.message
            : "Unable to save this event."
      );
    } finally {
      if (!controller.signal.aborted) {
        requestInProgress.current = false;
        controllerRef.current = null;
        setSaving(false);
      }
    }
  }

  const categories = [
    "Cultural",
    "Music",
    "Comedy",
    "Technology",
    "Workshop",
  ];

  if (event && !categories.includes(event.category)) {
    categories.push(event.category);
  }

  return (
    <form className="organiser-form" onSubmit={submit}>
      <fieldset disabled={saving}>
        <div className="organiser-form-grid">
          <label>
            Event title
            <input
              name="title"
              defaultValue={event?.title ?? ""}
              placeholder="College Cultural Evening"
              maxLength={200}
              required
            />
          </label>

          <label>
            Category
            <select
              name="category"
              defaultValue={event?.category ?? "Cultural"}
              required
            >
              {categories.map((category) => (
                <option value={category} key={category}>
                  {category}
                </option>
              ))}
            </select>
          </label>

          <label>
            City
            <input
              name="city"
              defaultValue={event?.city ?? ""}
              placeholder="Pune"
              maxLength={100}
              required
            />
          </label>

          <label>
            Venue
            <input
              name="venue"
              defaultValue={event?.venue ?? ""}
              placeholder="College Auditorium"
              maxLength={200}
              required
            />
          </label>

          <label>
            Event date
            <input
              name="date"
              type="date"
              defaultValue={event?.date ?? ""}
              required
            />
          </label>

          <label>
            Price per ticket in INR
            <input
              name="price"
              type="number"
              min={0}
              max={10000000}
              step={1}
              defaultValue={event?.price ?? 0}
              required
            />
          </label>

          {!editing && (
            <>
              <label>
                Seat rows
                <input
                  name="rows"
                  type="number"
                  min={1}
                  max={26}
                  step={1}
                  defaultValue={4}
                  required
                />
              </label>

              <label>
                Seats per row
                <input
                  name="seats_per_row"
                  type="number"
                  min={1}
                  max={8}
                  step={1}
                  defaultValue={8}
                  required
                />
              </label>
            </>
          )}
        </div>

        <p className="seat-help">
          {editing
            ? "The seat layout stays unchanged. Existing active holds " +
              "keep their reserved prices; new holds use the updated price."
            : "Set price to 0 for a free event. Four rows with eight " +
              "seats create 32 seats."}
        </p>

        <button
          type="submit"
          className="view-seats-button"
          disabled={saving}
        >
          {saving
            ? "Saving…"
            : editing
              ? "Save event changes"
              : "Create event"}
        </button>

        {onCancel && (
          <button
            type="button"
            className="secondary-button organiser-cancel-edit"
            onClick={onCancel}
            disabled={saving}
          >
            Cancel editing
          </button>
        )}
      </fieldset>

      {error && (
        <p className="error" role="alert">{error}</p>
      )}
    </form>
  );
}


// Individual event card with editing and statistics.

type EventCardProps = {
  event: OrganiserEvent;
  onUpdated: (message: string) => void;
};

function EventCard({ event, onUpdated }: EventCardProps) {
  const [editing, setEditing] = useState(false);
  const [showOverview, setShowOverview] = useState(false);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (!showOverview) return;

    const controller = new AbortController();

    async function loadOverview() {
      setLoading(true);
      setError("");
      setOverview(null);

      try {
        const response = await apiFetch(
          `/organiser/events/${event.id}/overview`,
          {
            signal: controller.signal,
            cache: "no-store",
          }
        );

        const data = await response.json();

        if (!response.ok) {
          throw new Error(
            errorMessage(data, "Unable to load event statistics.")
          );
        }

        if (!controller.signal.aborted) {
          setOverview(data as Overview);
        }
      } catch (error) {
        if (controller.signal.aborted) return;

        setError(
          error instanceof Error
            ? error.message
            : "Unable to load event statistics."
        );
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    loadOverview();

    return () => controller.abort();
  }, [event.id, showOverview, revision]);

  return (
    <article className="booking-item">
      <h3>{event.title}</h3>

      <p>{formatDate(event.date)}</p>
      <p>{event.venue}, {event.city}</p>

      <p>
        {formatMoney(event.price, event.currency)} per ticket
      </p>

      <p>
        Category: {event.category} · Seats: {event.total_seats}
      </p>

      {!editing && (
        <div className="account-actions">
          <button
            type="button"
            className="secondary-button"
            onClick={() => setEditing(true)}
          >
            Edit event
          </button>

          <button
            type="button"
            className="secondary-button"
            onClick={() => setShowOverview((current) => !current)}
          >
            {showOverview ? "Hide overview" : "View overview"}
          </button>
        </div>
      )}

      {editing && (
        <div className="organiser-edit-section">
          <h3>Edit event</h3>

          <EventForm
            event={event}
            onCancel={() => setEditing(false)}
            onSaved={(message) => {
              setEditing(false);
              setRevision((current) => current + 1);
              onUpdated(message);
            }}
          />
        </div>
      )}

      {showOverview && (
        <section
          className="organiser-overview"
          aria-label={`Booking overview for ${event.title}`}
        >
          <div className="section-heading">
            <h3>Booking overview</h3>

            <button
              type="button"
              className="secondary-button"
              disabled={loading}
              onClick={() => setRevision((current) => current + 1)}
            >
              Refresh overview
            </button>
          </div>

          {loading && (
            <p role="status">Loading statistics…</p>
          )}

          {error && (
            <p className="error" role="alert">{error}</p>
          )}

          {overview && !loading && (
            <>
              <dl className="organiser-stats">
                <div>
                  <dt>Total seats</dt>
                  <dd>{overview.total_seats}</dd>
                </div>

                <div>
                  <dt>Available seats</dt>
                  <dd>{overview.available_seats}</dd>
                </div>

                <div>
                  <dt>Held seats</dt>
                  <dd>{overview.held_seats}</dd>
                </div>

                <div>
                  <dt>Booked seats</dt>
                  <dd>{overview.booked_seats}</dd>
                </div>

                <div>
                  <dt>Confirmed bookings</dt>
                  <dd>{overview.confirmed_bookings}</dd>
                </div>

                <div>
                  <dt>Cancelled bookings</dt>
                  <dd>{overview.cancelled_bookings}</dd>
                </div>
              </dl>

              <p className="organiser-total">
                <strong>Simulated booking total: </strong>
                {formatMoney(
                  overview.simulated_booking_total,
                  overview.currency
                )}
              </p>

              <p className="seat-help">
                This total includes confirmed bookings only.
                No real payments are processed. Click Refresh overview
                after bookings, cancellations, or hold expiry.
              </p>
            </>
          )}
        </section>
      )}
    </article>
  );
}


// Main organiser workspace.

export default function OrganiserPanel() {
  const [events, setEvents] = useState<OrganiserEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function loadEvents() {
      setLoading(true);
      setError("");

      try {
        const response = await apiFetch("/organiser/events", {
          signal: controller.signal,
          cache: "no-store",
        });

        const data = await response.json();

        if (!response.ok) {
          throw new Error(
            errorMessage(data, "Unable to load your events.")
          );
        }

        if (!Array.isArray(data)) {
          throw new Error("Unexpected event response from the server.");
        }

        if (!controller.signal.aborted) {
          setEvents(data as OrganiserEvent[]);
        }
      } catch (error) {
        if (controller.signal.aborted) return;

        setError(
          error instanceof Error
            ? error.message
            : "Unable to load your events."
        );
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    loadEvents();

    return () => controller.abort();
  }, [revision]);

  function refreshAfterSave(savedMessage: string) {
    setMessage(savedMessage);
    setRevision((current) => current + 1);
  }

  return (
    <section
      className="organiser-panel"
      aria-labelledby="organiser-heading"
    >
      <p className="eyebrow">ORGANISER WORKSPACE</p>
      <h2 id="organiser-heading">Manage your events</h2>

      <p>
        Create events, edit their details, and inspect booking statistics.
        Only events you own appear in this workspace.
      </p>

      <h3>Create an event</h3>

      <EventForm onSaved={refreshAfterSave} />

      {message && (
        <p className="account-success" role="status">{message}</p>
      )}

      <div className="section-heading organiser-events-heading">
        <h3>My events</h3>

        <button
          type="button"
          className="secondary-button"
          disabled={loading}
          onClick={() => setRevision((current) => current + 1)}
        >
          Refresh my events
        </button>
      </div>

      {loading && (
        <p role="status">Loading your events…</p>
      )}

      {error && (
        <p className="error" role="alert">{error}</p>
      )}

      {!loading && !error && events.length === 0 && (
        <p>No events yet. Create your first event above.</p>
      )}

      <div className="booking-list">
        {events.map((event) => (
          <EventCard
            key={event.id}
            event={event}
            onUpdated={refreshAfterSave}
          />
        ))}
      </div>
    </section>
  );
}