"use strict";

const state = {
  movies: [],
  genres: [],
  languages: [],
  filters: { q: "", genre: "", language: "" },
  activeMovie: null,
  showtimes: [],
  activeShowtime: null,
  selectedSeats: [],
  adminKey: sessionStorage.getItem("cinebook_admin_key") || "",
  lastLookupEmail: "",
};

const MAX_SEATS = 10;

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "className") {
      node.className = value;
    } else if (key === "textContent") {
      node.textContent = value;
    } else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (key === "style" && typeof value === "object") {
      for (const [prop, val] of Object.entries(value)) {
        if (prop.startsWith("--")) {
          node.style.setProperty(prop, String(val));
        } else {
          node.style[prop] = val;
        }
      }
    } else {
      node.setAttribute(key, value === true ? "" : String(value));
    }
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

function formatMoney(amount) {
  const num = Number(amount || 0);
  return `₹${num.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function formatDate(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
}

function formatTime(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
}

function formatDateTime(iso) {
  return `${formatDate(iso)}, ${formatTime(iso)}`;
}

function showToast(message, kind = "info") {
  const toast = document.getElementById("toast");
  toast.textContent = message;
  toast.className = "toast";
  if (kind === "error") toast.classList.add("is-error");
  if (kind === "success") toast.classList.add("is-success");
  toast.hidden = false;
}

function clearToast() {
  const toast = document.getElementById("toast");
  toast.hidden = true;
  toast.textContent = "";
}

async function apiFetch(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  const response = await fetch(path, { ...options, headers });
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    const detail = data && data.detail ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)) : `Request failed (${response.status})`;
    throw new Error(detail);
  }
  return data;
}

function switchView(name) {
  clearToast();
  const views = ["movies", "booking", "bookings", "admin"];
  for (const v of views) {
    document.getElementById(`view-${v}`).hidden = v !== name;
  }
  for (const btn of document.querySelectorAll(".nav-tab")) {
    const active = btn.dataset.tab === name || (name === "booking" && btn.dataset.tab === "movies");
    btn.classList.toggle("is-active", active);
  }
  if (name === "admin") {
    syncAdminView();
  }
}

async function checkDatabaseStatus() {
  const pill = document.getElementById("db-status");
  try {
    await apiFetch("/api/ready");
    pill.textContent = "MongoDB connected";
    pill.className = "db-pill is-online";
  } catch {
    pill.textContent = "Database offline";
    pill.className = "db-pill is-offline";
  }
}

/* ---- Movies View ---- */

async function loadMovies() {
  const params = new URLSearchParams();
  if (state.filters.q) params.set("q", state.filters.q);
  if (state.filters.genre) params.set("genre", state.filters.genre);
  if (state.filters.language) params.set("language", state.filters.language);
  const query = params.toString() ? `?${params.toString()}` : "";

  try {
    const data = await apiFetch(`/api/movies${query}`);
    state.movies = data.movies || [];
    state.genres = data.genres || [];
    state.languages = data.languages || [];
    renderFilters();
    renderMovieGrid();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderFilters() {
  const genreWrap = document.getElementById("genre-filters");
  genreWrap.innerHTML = "";
  const allBtn = el("button", {
    type: "button",
    className: `chip${state.filters.genre === "" ? " is-active" : ""}`,
    textContent: "All genres",
    onClick: () => {
      state.filters.genre = "";
      loadMovies();
    },
  });
  genreWrap.appendChild(allBtn);

  for (const genre of state.genres) {
    genreWrap.appendChild(
      el("button", {
        type: "button",
        className: `chip${state.filters.genre === genre ? " is-active" : ""}`,
        textContent: genre,
        onClick: () => {
          state.filters.genre = genre;
          loadMovies();
        },
      })
    );
  }

  const langSelect = document.getElementById("language-filter");
  const currentLang = state.filters.language;
  langSelect.innerHTML = "";
  langSelect.appendChild(el("option", { value: "", textContent: "All languages" }));
  for (const lang of state.languages) {
    langSelect.appendChild(
      el("option", { value: lang, textContent: lang, selected: lang === currentLang })
    );
  }
}

function renderMovieGrid() {
  const grid = document.getElementById("movie-grid");
  const empty = document.getElementById("movies-empty");
  grid.innerHTML = "";
  empty.hidden = state.movies.length > 0;

  for (const movie of state.movies) {
    const poster = el(
      "div",
      { className: "poster-frame", style: { "--poster-color": movie.poster_color || "#374151" } },
      movie.poster_url
        ? el("img", { src: movie.poster_url, alt: `${movie.title} poster`, loading: "lazy" })
        : null,
      el("div", { className: "poster-scrim" }),
      el(
        "div",
        { className: "poster-overlay" },
        el("h3", { className: "poster-title", textContent: movie.title }),
        el(
          "div",
          { className: "poster-tags" },
          el("span", { className: "tag", textContent: movie.genre }),
          el("span", { className: "tag", textContent: movie.language }),
          el("span", { className: "tag", textContent: movie.certificate })
        )
      )
    );

    const card = el(
      "article",
      { className: "movie-card" },
      poster,
      el(
        "div",
        { className: "movie-body" },
        el(
          "div",
          { className: "movie-meta" },
          el("span", { textContent: `${movie.duration_mins} min` }),
          el("span", { textContent: movie.rating > 0 ? `Rating ${movie.rating}/10` : "New release" })
        ),
        el("p", { className: "movie-synopsis", textContent: movie.synopsis }),
        el(
          "div",
          { className: "movie-footer" },
          el("span", {
            className: "next-show",
            textContent: movie.next_showtime
              ? `Next: ${formatDateTime(movie.next_showtime)}`
              : "No upcoming shows",
          }),
          el("button", {
            type: "button",
            className: "btn btn-primary btn-sm",
            textContent: "Book tickets",
            onClick: () => openMovieBooking(movie.id),
          })
        )
      )
    );
    grid.appendChild(card);
  }
}

/* ---- Booking & Seat Picker ---- */

async function openMovieBooking(movieId) {
  switchView("booking");
  document.getElementById("confirmation-card").hidden = true;
  state.selectedSeats = [];
  state.activeShowtime = null;

  try {
    const data = await apiFetch(`/api/movies/${encodeURIComponent(movieId)}`);
    state.activeMovie = data.movie;
    state.showtimes = data.showtimes || [];
    renderBookingHeader();
    renderShowtimes();
    const firstUpcoming = state.showtimes.find((s) => new Date(s.starts_at) > new Date() && s.available_seats > 0);
    if (firstUpcoming) {
      selectShowtime(firstUpcoming);
    } else {
      document.getElementById("seat-section").hidden = true;
      updateSummary();
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderBookingHeader() {
  const m = state.activeMovie;
  const header = document.getElementById("booking-header");
  header.innerHTML = "";
  header.appendChild(
    el(
      "div",
      {},
      el("h1", { textContent: m.title }),
      el("p", {
        className: "booking-header-meta",
        textContent: `${m.genre} | ${m.language} | ${m.certificate} | ${m.duration_mins} min`,
      }),
      el("p", { className: "section-sub", textContent: m.synopsis })
    )
  );
}

function renderShowtimes() {
  const list = document.getElementById("showtime-list");
  list.innerHTML = "";
  if (state.showtimes.length === 0) {
    list.appendChild(el("p", { className: "empty-state", textContent: "No showtimes scheduled for this movie yet." }));
    return;
  }

  const now = new Date();
  for (const slot of state.showtimes) {
    const isPast = new Date(slot.starts_at) <= now;
    const isFull = slot.available_seats <= 0;
    const isSelected = state.activeShowtime && state.activeShowtime.id === slot.id;
    const btn = el(
      "button",
      {
        type: "button",
        className: `showtime-btn${isSelected ? " is-selected" : ""}`,
        disabled: isPast || isFull,
        onClick: () => selectShowtime(slot),
      },
      el("span", { className: "showtime-date", textContent: formatDate(slot.starts_at) }),
      el("span", { className: "showtime-time", textContent: formatTime(slot.starts_at) }),
      el("span", {
        className: "showtime-meta",
        textContent: `${slot.screen} ${slot.format} | ${formatMoney(slot.price)}`,
      }),
      el("span", {
        className: "showtime-meta",
        textContent: isPast ? "Ended" : isFull ? "Sold out" : `${slot.available_seats} left`,
      })
    );
    list.appendChild(btn);
  }
}

async function selectShowtime(slot) {
  state.selectedSeats = [];
  try {
    const fresh = await apiFetch(`/api/showtimes/${encodeURIComponent(slot.id)}`);
    state.activeShowtime = fresh.showtime;
    const idx = state.showtimes.findIndex((s) => s.id === slot.id);
    if (idx >= 0) state.showtimes[idx] = fresh.showtime;
  } catch (err) {
    showToast(err.message, "error");
    return;
  }
  renderShowtimes();
  renderSeatGrid();
  updateSummary();
}

function renderSeatGrid() {
  const section = document.getElementById("seat-section");
  const grid = document.getElementById("seat-grid");
  section.hidden = false;
  grid.innerHTML = "";

  const slot = state.activeShowtime;
  const booked = new Set(slot.booked_seats || []);
  const selected = new Set(state.selectedSeats);

  for (let r = 0; r < slot.rows; r += 1) {
    const rowLetter = String.fromCharCode(65 + r);
    const rowEl = el("div", { className: "seat-row" });
    rowEl.appendChild(el("span", { className: "row-label", textContent: rowLetter }));

    for (let c = 1; c <= slot.cols; c += 1) {
      const seatId = `${rowLetter}${c}`;
      const isBooked = booked.has(seatId);
      const isSelected = selected.has(seatId);
      const btn = el("button", {
        type: "button",
        className: `seat-btn${isSelected ? " is-selected" : ""}`,
        disabled: isBooked,
        "aria-pressed": String(isSelected),
        "aria-label": `Seat ${seatId}, ${isBooked ? "Booked" : isSelected ? "Selected" : "Available"}, ${formatMoney(slot.price)}`,
        textContent: String(c),
        onClick: () => toggleSeat(seatId),
      });
      rowEl.appendChild(btn);
    }
    rowEl.appendChild(el("span", { className: "row-label", textContent: rowLetter }));
    grid.appendChild(rowEl);
  }
}

function toggleSeat(seatId) {
  const idx = state.selectedSeats.indexOf(seatId);
  if (idx >= 0) {
    state.selectedSeats.splice(idx, 1);
  } else {
    if (state.selectedSeats.length >= MAX_SEATS) {
      showToast(`You can book up to ${MAX_SEATS} seats per order.`, "error");
      return;
    }
    state.selectedSeats.push(seatId);
    state.selectedSeats.sort((a, b) => a[0].localeCompare(b[0]) || Number(a.slice(1)) - Number(b.slice(1)));
  }
  renderSeatGrid();
  updateSummary();
}

function updateSummary() {
  const slot = state.activeShowtime;
  document.getElementById("sum-showtime").textContent = slot
    ? `${formatDateTime(slot.starts_at)} (${slot.screen})`
    : "Select a slot";
  document.getElementById("sum-seats").textContent =
    state.selectedSeats.length > 0 ? state.selectedSeats.join(", ") : "None selected";
  document.getElementById("sum-price").textContent = slot ? formatMoney(slot.price) : "—";
  document.getElementById("sum-total").textContent = slot
    ? formatMoney(slot.price * state.selectedSeats.length)
    : "₹0";
  document.getElementById("confirm-booking-btn").disabled = !(slot && state.selectedSeats.length > 0);
}

async function submitBooking(event) {
  event.preventDefault();
  if (!state.activeShowtime || state.selectedSeats.length === 0) return;

  const btn = document.getElementById("confirm-booking-btn");
  btn.disabled = true;
  clearToast();

  const payload = {
    showtime_id: state.activeShowtime.id,
    seats: state.selectedSeats,
    customer_name: document.getElementById("customer-name").value.trim(),
    customer_email: document.getElementById("customer-email").value.trim(),
  };

  try {
    const data = await apiFetch("/api/bookings", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    state.activeShowtime = data.showtime;
    state.selectedSeats = [];
    const idx = state.showtimes.findIndex((s) => s.id === data.showtime.id);
    if (idx >= 0) state.showtimes[idx] = data.showtime;
    renderShowtimes();
    renderSeatGrid();
    updateSummary();
    document.getElementById("checkout-form").reset();
    renderConfirmation(data.booking);
    showToast(`Booking confirmed! Code: ${data.booking.booking_code}`, "success");
  } catch (err) {
    showToast(err.message, "error");
    // Refresh showtime so conflicting seats update right away.
    if (state.activeShowtime) {
      await selectShowtime(state.activeShowtime);
    }
  } finally {
    btn.disabled = !(state.activeShowtime && state.selectedSeats.length > 0);
  }
}

function renderConfirmation(booking) {
  const card = document.getElementById("confirmation-card");
  card.innerHTML = "";
  card.appendChild(
    el(
      "div",
      {},
      el(
        "div",
        { className: "ticket-head" },
        el("h2", { textContent: "Booking confirmed" }),
        el("span", { className: "ticket-code", textContent: booking.booking_code })
      ),
      el(
        "div",
        { className: "ticket-details" },
        el("div", {}, el("span", { className: "ticket-label", textContent: "Movie" }), booking.movie_title),
        el("div", {}, el("span", { className: "ticket-label", textContent: "Showtime" }), formatDateTime(booking.starts_at)),
        el("div", {}, el("span", { className: "ticket-label", textContent: "Screen" }), `${booking.screen} (${booking.format})`),
        el("div", {}, el("span", { className: "ticket-label", textContent: "Seats" }), booking.seats.join(", ")),
        el("div", {}, el("span", { className: "ticket-label", textContent: "Total paid" }), formatMoney(booking.total_amount)),
        el("div", {}, el("span", { className: "ticket-label", textContent: "Booked for" }), `${booking.customer_name} (${booking.customer_email})`)
      ),
      el(
        "div",
        { className: "ticket-actions" },
        el("button", { type: "button", className: "btn btn-secondary btn-sm", textContent: "Print ticket", onClick: () => window.print() }),
        el("button", {
          type: "button",
          className: "btn btn-ghost btn-sm",
          textContent: "Manage in My bookings",
          onClick: () => {
            document.getElementById("lookup-code-input").value = booking.booking_code;
            switchView("bookings");
            renderBookingCards([booking]);
          },
        })
      )
    )
  );
  card.hidden = false;
  card.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

/* ---- My Bookings View ---- */

async function lookupByCode(event) {
  event.preventDefault();
  clearToast();
  const code = document.getElementById("lookup-code-input").value.trim().toUpperCase();
  if (!code) return;
  state.lastLookupEmail = "";
  try {
    const data = await apiFetch(`/api/bookings/${encodeURIComponent(code)}`);
    renderBookingCards([data.booking]);
  } catch (err) {
    document.getElementById("bookings-results").innerHTML = "";
    showToast(err.message, "error");
  }
}

async function lookupByEmail(event) {
  event.preventDefault();
  clearToast();
  const email = document.getElementById("lookup-email-input").value.trim().toLowerCase();
  if (!email) return;
  state.lastLookupEmail = email;
  try {
    const data = await apiFetch(`/api/bookings?email=${encodeURIComponent(email)}`);
    renderBookingCards(data.bookings || []);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderBookingCards(bookings) {
  const container = document.getElementById("bookings-results");
  container.innerHTML = "";
  if (bookings.length === 0) {
    container.appendChild(el("p", { className: "empty-state", textContent: "No bookings found." }));
    return;
  }

  for (const b of bookings) {
    const actionsWrap = el("div", { className: "ticket-actions" });
    if (b.status === "confirmed") {
      const emailInput = el("input", {
        type: "email",
        placeholder: "Confirm email to cancel",
        value: state.lastLookupEmail || "",
        "aria-label": `Booking email for ${b.booking_code}`,
      });
      const confirmCancelBtn = el("button", {
        type: "button",
        className: "btn btn-danger btn-sm",
        textContent: "Confirm cancel",
        onClick: async () => {
          try {
            const data = await apiFetch(`/api/bookings/${encodeURIComponent(b.booking_code)}/cancel`, {
              method: "POST",
              body: JSON.stringify({ customer_email: emailInput.value.trim() }),
            });
            showToast(`Cancelled booking ${b.booking_code}. Seats released.`, "success");
            const nextList = bookings.map((item) =>
              item.booking_code === b.booking_code ? data.booking : item
            );
            renderBookingCards(nextList);
          } catch (err) {
            showToast(err.message, "error");
          }
        },
      });
      actionsWrap.appendChild(el("div", { className: "inline-cancel" }, emailInput, confirmCancelBtn));
    } else {
      actionsWrap.appendChild(el("span", { className: "form-note", textContent: `Cancelled at ${formatDateTime(b.cancelled_at)}` }));
    }

    container.appendChild(
      el(
        "article",
        { className: "ticket-card" },
        el(
          "div",
          { className: "ticket-head" },
          el("span", { className: "ticket-code", textContent: b.booking_code }),
          el("span", {
            className: `status-badge status-${b.status}`,
            textContent: b.status === "confirmed" ? "Confirmed" : "Cancelled",
          })
        ),
        el(
          "div",
          { className: "ticket-details" },
          el("div", {}, el("span", { className: "ticket-label", textContent: "Movie" }), b.movie_title),
          el("div", {}, el("span", { className: "ticket-label", textContent: "Showtime" }), formatDateTime(b.starts_at)),
          el("div", {}, el("span", { className: "ticket-label", textContent: "Screen" }), `${b.screen} (${b.format})`),
          el("div", {}, el("span", { className: "ticket-label", textContent: "Seats" }), b.seats.join(", ")),
          el("div", {}, el("span", { className: "ticket-label", textContent: "Total" }), formatMoney(b.total_amount))
        ),
        actionsWrap
      )
    );
  }
}

/* ---- Admin View ---- */

function adminHeaders() {
  return { "X-Admin-Key": state.adminKey };
}

function syncAdminView() {
  const unlocked = Boolean(state.adminKey);
  document.getElementById("admin-auth-form").hidden = unlocked;
  document.getElementById("admin-dashboard").hidden = !unlocked;
  if (unlocked) {
    loadAdminOverview();
  }
}

async function unlockAdmin(event) {
  event.preventDefault();
  clearToast();
  const key = document.getElementById("admin-key-input").value.trim();
  if (!key) return;
  state.adminKey = key;
  const ok = await loadAdminOverview();
  if (ok) {
    sessionStorage.setItem("cinebook_admin_key", key);
    document.getElementById("admin-key-input").value = "";
    syncAdminView();
  } else {
    state.adminKey = "";
    sessionStorage.removeItem("cinebook_admin_key");
  }
}

function lockAdmin() {
  state.adminKey = "";
  sessionStorage.removeItem("cinebook_admin_key");
  syncAdminView();
}

async function loadAdminOverview() {
  try {
    const data = await apiFetch("/api/admin/overview", { headers: adminHeaders() });
    renderAdminStats(data.stats);
    renderAdminMovieSelect(data.movies);
    renderAdminMoviesTable(data.movies);
    renderAdminShowtimesTable(data.showtimes);
    renderAdminBookingsTable(data.bookings);
    return true;
  } catch (err) {
    showToast(err.message, "error");
    return false;
  }
}

function renderAdminStats(stats) {
  const wrap = document.getElementById("admin-stats");
  wrap.innerHTML = "";
  const cards = [
    ["Movies", String(stats.total_movies)],
    ["Showtimes", String(stats.total_showtimes)],
    ["Tickets sold", String(stats.tickets_sold)],
    ["Revenue", formatMoney(stats.total_revenue)],
  ];
  for (const [label, value] of cards) {
    wrap.appendChild(
      el(
        "div",
        { className: "stat-card" },
        el("div", { className: "stat-label", textContent: label }),
        el("div", { className: "stat-value", textContent: value })
      )
    );
  }
}

function renderAdminMovieSelect(movies) {
  const select = document.getElementById("s-movie");
  const prev = select.value;
  select.innerHTML = "";
  for (const m of movies) {
    select.appendChild(el("option", { value: m.id, textContent: `${m.title} (${m.language})`, selected: m.id === prev }));
  }
}

function renderAdminMoviesTable(movies) {
  const wrap = document.getElementById("admin-movies-table");
  wrap.innerHTML = "";
  if (movies.length === 0) {
    wrap.appendChild(el("p", { className: "empty-state", textContent: "No movies added yet." }));
    return;
  }
  const tbody = el("tbody");
  for (const m of movies) {
    tbody.appendChild(
      el(
        "tr",
        {},
        el("td", { textContent: m.title }),
        el("td", { textContent: m.genre }),
        el("td", { textContent: m.language }),
        el("td", { textContent: `${m.duration_mins} min` }),
        el(
          "td",
          {},
          el("button", {
            type: "button",
            className: "btn btn-danger btn-sm",
            textContent: "Delete",
            onClick: async () => {
              try {
                await apiFetch(`/api/admin/movies/${encodeURIComponent(m.id)}`, {
                  method: "DELETE",
                  headers: adminHeaders(),
                });
                showToast(`Deleted "${m.title}".`, "success");
                await Promise.all([loadAdminOverview(), loadMovies()]);
              } catch (err) {
                showToast(err.message, "error");
              }
            },
          })
        )
      )
    );
  }
  wrap.appendChild(
    el(
      "table",
      {},
      el(
        "thead",
        {},
        el("tr", {}, el("th", { textContent: "Title" }), el("th", { textContent: "Genre" }), el("th", { textContent: "Language" }), el("th", { textContent: "Duration" }), el("th", { textContent: "Action" }))
      ),
      tbody
    )
  );
}

function renderAdminShowtimesTable(showtimes) {
  const wrap = document.getElementById("admin-showtimes-table");
  wrap.innerHTML = "";
  if (showtimes.length === 0) {
    wrap.appendChild(el("p", { className: "empty-state", textContent: "No showtimes scheduled." }));
    return;
  }
  const tbody = el("tbody");
  for (const s of showtimes) {
    tbody.appendChild(
      el(
        "tr",
        {},
        el("td", { textContent: s.movie_title }),
        el("td", { textContent: formatDateTime(s.starts_at) }),
        el("td", { textContent: `${s.screen} (${s.format})` }),
        el("td", { textContent: formatMoney(s.price) }),
        el("td", { textContent: `${s.booked_seats.length}/${s.total_seats}` }),
        el(
          "td",
          {},
          el("button", {
            type: "button",
            className: "btn btn-danger btn-sm",
            textContent: "Delete",
            onClick: async () => {
              try {
                await apiFetch(`/api/admin/showtimes/${encodeURIComponent(s.id)}`, {
                  method: "DELETE",
                  headers: adminHeaders(),
                });
                showToast("Showtime deleted.", "success");
                await Promise.all([loadAdminOverview(), loadMovies()]);
              } catch (err) {
                showToast(err.message, "error");
              }
            },
          })
        )
      )
    );
  }
  wrap.appendChild(
    el(
      "table",
      {},
      el(
        "thead",
        {},
        el("tr", {}, el("th", { textContent: "Movie" }), el("th", { textContent: "Starts" }), el("th", { textContent: "Screen" }), el("th", { textContent: "Price" }), el("th", { textContent: "Booked" }), el("th", { textContent: "Action" }))
      ),
      tbody
    )
  );
}

function renderAdminBookingsTable(bookings) {
  const wrap = document.getElementById("admin-bookings-table");
  wrap.innerHTML = "";
  if (bookings.length === 0) {
    wrap.appendChild(el("p", { className: "empty-state", textContent: "No bookings recorded yet." }));
    return;
  }
  const tbody = el("tbody");
  for (const b of bookings) {
    tbody.appendChild(
      el(
        "tr",
        {},
        el("td", {}, el("code", { textContent: b.booking_code })),
        el("td", { textContent: b.movie_title }),
        el("td", { textContent: `${b.customer_name} (${b.customer_email})` }),
        el("td", { textContent: b.seats.join(", ") }),
        el("td", { textContent: formatMoney(b.total_amount) }),
        el("td", {}, el("span", { className: `status-badge status-${b.status}`, textContent: b.status })),
        el(
          "td",
          {},
          b.status === "confirmed"
            ? el("button", {
                type: "button",
                className: "btn btn-danger btn-sm",
                textContent: "Cancel",
                onClick: async () => {
                  try {
                    await apiFetch(`/api/bookings/${encodeURIComponent(b.booking_code)}/cancel`, {
                      method: "POST",
                      headers: adminHeaders(),
                      body: JSON.stringify({}),
                    });
                    showToast(`Cancelled ${b.booking_code}.`, "success");
                    await loadAdminOverview();
                  } catch (err) {
                    showToast(err.message, "error");
                  }
                },
              })
            : el("span", { className: "form-note", textContent: "—" })
        )
      )
    );
  }
  wrap.appendChild(
    el(
      "table",
      {},
      el(
        "thead",
        {},
        el("tr", {}, el("th", { textContent: "Code" }), el("th", { textContent: "Movie" }), el("th", { textContent: "Customer" }), el("th", { textContent: "Seats" }), el("th", { textContent: "Amount" }), el("th", { textContent: "Status" }), el("th", { textContent: "Action" }))
      ),
      tbody
    )
  );
}

async function addMovie(event) {
  event.preventDefault();
  clearToast();
  const payload = {
    title: document.getElementById("m-title").value.trim(),
    genre: document.getElementById("m-genre").value.trim(),
    language: document.getElementById("m-language").value.trim(),
    duration_mins: Number(document.getElementById("m-duration").value),
    rating: Number(document.getElementById("m-rating").value || 0),
    certificate: document.getElementById("m-cert").value,
    poster_color: document.getElementById("m-color").value,
    poster_url: document.getElementById("m-poster-url").value.trim() || null,
    synopsis: document.getElementById("m-synopsis").value.trim(),
  };

  try {
    const data = await apiFetch("/api/admin/movies", {
      method: "POST",
      headers: adminHeaders(),
      body: JSON.stringify(payload),
    });
    document.getElementById("add-movie-form").reset();
    document.getElementById("m-duration").value = "130";
    document.getElementById("m-rating").value = "8.0";
    document.getElementById("m-color").value = "#b45309";
    showToast(`Added "${data.movie.title}".`, "success");
    await Promise.all([loadAdminOverview(), loadMovies()]);
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function addShowtime(event) {
  event.preventDefault();
  clearToast();
  const rawDate = document.getElementById("s-starts").value;
  if (!rawDate) return;
  const isoUtc = new Date(rawDate).toISOString();

  const payload = {
    movie_id: document.getElementById("s-movie").value,
    screen: document.getElementById("s-screen").value.trim(),
    format: document.getElementById("s-format").value,
    starts_at: isoUtc,
    price: Number(document.getElementById("s-price").value),
    rows: Number(document.getElementById("s-rows").value),
    cols: Number(document.getElementById("s-cols").value),
  };

  try {
    await apiFetch("/api/admin/showtimes", {
      method: "POST",
      headers: adminHeaders(),
      body: JSON.stringify(payload),
    });
    showToast("Showtime scheduled.", "success");
    await Promise.all([loadAdminOverview(), loadMovies()]);
  } catch (err) {
    showToast(err.message, "error");
  }
}

/* ---- Boot ---- */

function setDefaultShowtimeInput() {
  const tomorrow = new Date(Date.now() + 24 * 60 * 60 * 1000);
  tomorrow.setMinutes(0, 0, 0);
  const pad = (n) => String(n).padStart(2, "0");
  const local = `${tomorrow.getFullYear()}-${pad(tomorrow.getMonth() + 1)}-${pad(tomorrow.getDate())}T${pad(tomorrow.getHours())}:00`;
  document.getElementById("s-starts").value = local;
}

document.addEventListener("DOMContentLoaded", () => {
  for (const btn of document.querySelectorAll(".nav-tab")) {
    btn.addEventListener("click", () => switchView(btn.dataset.tab));
  }
  document.querySelector(".brand").addEventListener("click", (e) => {
    e.preventDefault();
    switchView("movies");
  });
  document.getElementById("back-to-movies").addEventListener("click", () => {
    switchView("movies");
    loadMovies();
  });

  document.getElementById("search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    state.filters.q = document.getElementById("search-input").value.trim();
    loadMovies();
  });
  document.getElementById("language-filter").addEventListener("change", (e) => {
    state.filters.language = e.target.value;
    loadMovies();
  });

  document.getElementById("checkout-form").addEventListener("submit", submitBooking);
  document.getElementById("lookup-code-form").addEventListener("submit", lookupByCode);
  document.getElementById("lookup-email-form").addEventListener("submit", lookupByEmail);
  document.getElementById("admin-auth-form").addEventListener("submit", unlockAdmin);
  document.getElementById("admin-refresh-btn").addEventListener("click", loadAdminOverview);
  document.getElementById("admin-lock-btn").addEventListener("click", lockAdmin);
  document.getElementById("add-movie-form").addEventListener("submit", addMovie);
  document.getElementById("add-showtime-form").addEventListener("submit", addShowtime);

  setDefaultShowtimeInput();
  checkDatabaseStatus();
  loadMovies();
});
