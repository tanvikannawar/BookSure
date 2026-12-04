import { useEffect, useState } from "react";
import SeatPicker from "./SeatPicker";
import "./App.css";
import AccountPanel from "./AccountPanel";
import { AUTH_EVENT } from "./api";

type BookSureEvent = {
  id: number;
  title: string;
  category: string;
  city: string;
  venue: string;
  date: string;
  price: number;
  currency: string;
};

export default function App() {
  const [events, setEvents] = useState<BookSureEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [selectedEvent, setSelectedEvent] =
    useState<BookSureEvent | null>(null);
    useEffect(() => {
  function clearSeatSelection() {
    setSelectedEvent(null);
  }

  window.addEventListener(AUTH_EVENT, clearSeatSelection);

  return () => {
    window.removeEventListener(AUTH_EVENT, clearSeatSelection);
  };
}, []);

  useEffect(() => {
    const controller = new AbortController();

    async function loadEvents() {
      try {
        const response = await fetch(
          "http://127.0.0.1:8000/events",
          { signal: controller.signal }
        );

        if (!response.ok) {
          throw new Error("Unable to load events.");
        }

        const data: BookSureEvent[] = await response.json();
        setEvents(data);
      } catch (error) {
        if (controller.signal.aborted) return;

        setError(
          error instanceof Error
            ? error.message
            : "Something went wrong."
        );
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    loadEvents();

    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (selectedEvent) {
      document.getElementById("seat-selection")?.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
    }
  }, [selectedEvent]);

  const query = search.trim().toLowerCase();

  const filteredEvents = events.filter((event) =>
    `${event.title} ${event.city} ${event.category}`
      .toLowerCase()
      .includes(query)
  );

  return (
    <div className="app">
      <header className="header">
        <a className="brand" href="/">
          BookSure<span>.</span>
        </a>
        <span className="header-label">
          Discover your next experience
        </span>
      </header>

      <main>
        <AccountPanel />
        <section className="hero">
          <p className="eyebrow">MUSIC · COMEDY · TECHNOLOGY</p>

          <h1>
            Great experiences.
            <br />
            One booking away.
          </h1>

          <p className="hero-description">
            Explore events in Pune and Mumbai. Find something worth
            stepping out for.
          </p>

          <a className="explore-link" href="#events">
            Explore events
          </a>
        </section>

        <section id="events" className="events-section">
          <div className="section-heading">
            <div>
              <p className="eyebrow">MAKE A PLAN</p>
              <h2>Discover events</h2>
            </div>

            <div className="search-field">
              <label htmlFor="event-search">Search events</label>
              <input
                id="event-search"
                type="search"
                placeholder="Event, city or category"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
          </div>

          {loading && <p role="status">Loading events…</p>}

          {error && (
            <p className="error" role="alert">
              {error} Check that your backend is running on port 8000.
            </p>
          )}

          {!loading && !error && filteredEvents.length === 0 && (
            <p role="status">
              No events found. Try another search.
            </p>
          )}

          <div className="event-grid">
            {filteredEvents.map((event) => (
              <article className="event-card" key={event.id}>
                <div
                  className={`event-art ${event.category.toLowerCase()}`}
                >
                  <span className="category">{event.category}</span>

                  <span className="art-title" aria-hidden="true">
                    {event.category === "Music"
                      ? "LIVE."
                      : event.category === "Comedy"
                        ? "LAUGH."
                        : "CONNECT."}
                  </span>

                  <span className="art-city">{event.city}</span>
                </div>

                <div className="event-content">
                  <p className="event-date">
                    {new Date(
                      `${event.date}T00:00:00`
                    ).toLocaleDateString("en-IN", {
                      day: "numeric",
                      month: "short",
                      year: "numeric",
                    })}
                  </p>

                  <h3>{event.title}</h3>

                  <p className="venue">
                    {event.venue}, {event.city}
                  </p>

                  <div className="event-footer">
                    <strong>
                      {new Intl.NumberFormat("en-IN", {
                        style: "currency",
                        currency: event.currency,
                        maximumFractionDigits: 0,
                      }).format(event.price)}
                    </strong>
                    <span>per ticket</span>
                  </div>

                  <button
                    type="button"
                    className="view-seats-button"
                    aria-label={`View seats for ${event.title}`}
                    onClick={() => setSelectedEvent(event)}
                  >
                    View seats
                  </button>
                </div>
              </article>
            ))}
          </div>
        </section>

        {selectedEvent && (
          <div id="seat-selection">
            <SeatPicker
              key={selectedEvent.id}
              eventId={selectedEvent.id}
              title={selectedEvent.title}
              price={selectedEvent.price}
              currency={selectedEvent.currency}
              onClose={() => setSelectedEvent(null)}
            />
          </div>
        )}
      </main>

      <footer className="footer">
        BookSure · Demo events · Booking features coming next
      </footer>
    </div>
  );
}