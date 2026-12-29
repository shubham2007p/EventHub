const API_BASE = "https://eventhub-c84y.onrender.com";

// --- Helper: Update UI based on whether JWT exists in localStorage ---
function updateAuthUI() {
  const token = localStorage.getItem("jwt_token");
  const statusEl = document.getElementById("auth-status");
  const logoutBtn = document.getElementById("logout-btn");

  if (token) {
    statusEl.textContent = "Logged in (JWT stored)";
    logoutBtn.classList.remove("hidden");
  } else {
    statusEl.textContent = "Not logged in";
    logoutBtn.classList.add("hidden");
  }
}

function setMessage(elementId, text, type = "") {
  const el = document.getElementById(elementId);
  el.textContent = text;
  el.className = `msg ${type}`.trim();
}

// Log out handler
document.getElementById("logout-btn").addEventListener("click", () => {
  localStorage.removeItem("jwt_token");
  updateAuthUI();
});

updateAuthUI();

// ==========================================
// 1. ORGANIZER FLOW: SIGNUP -> LOGIN -> EVENT
// ==========================================

document.getElementById("signup-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  setMessage("signup-msg", "Signing up (server may take ~40s to wake up)...");

  const payload = {
    name: document.getElementById("signup-name").value.trim(),
    email: document.getElementById("signup-email").value.trim(),
    password: document.getElementById("signup-password").value,
  };

  try {
    const res = await fetch(`${API_BASE}/auth/signup`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();

    if (res.ok) {
      setMessage("signup-msg", "Account created! Now log in below.", "ok");
      e.target.reset();
    } else {
      setMessage("signup-msg", data.detail || "Signup failed", "err");
    }
  } catch (err) {
    setMessage("signup-msg", "Network/CORS error reaching server.", "err");
  }
});

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  setMessage("login-msg", "Logging in...");

  const payload = {
    email: document.getElementById("login-email").value.trim(),
    password: document.getElementById("login-password").value,
  };

  try {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();

    if (res.ok) {
      // Save JWT token for protected endpoints
      localStorage.setItem("jwt_token", data.access_token);
      updateAuthUI();
      setMessage("login-msg", "Logged in successfully!", "ok");
      e.target.reset();
    } else {
      setMessage("login-msg", data.detail || "Invalid credentials", "err");
    }
  } catch (err) {
    setMessage("login-msg", "Network/CORS error reaching server.", "err");
  }
});

document.getElementById("create-event-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const token = localStorage.getItem("jwt_token");
  if (!token) {
    setMessage("create-event-msg", "Please log in first to create an event.", "err");
    return;
  }

  setMessage("create-event-msg", "Creating event...");

  const rawDate = document.getElementById("event-starts").value;
  const payload = {
    name: document.getElementById("event-name").value.trim(),
    starts_at: new Date(rawDate).toISOString(),
    venue: document.getElementById("event-venue").value.trim(),
    capacity: Number(document.getElementById("event-capacity").value),
  };

  try {
    const res = await fetch(`${API_BASE}/events`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        // Attach Bearer JWT token
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(payload),
    });
    const data = await res.json();

    if (res.status === 201) {
      setMessage("create-event-msg", `Event created! Event ID: ${data.id}`, "ok");
      // Auto-fill Event ID in Guest & Check-in sections for convenience
      document.getElementById("view-event-id").value = data.id;
      document.getElementById("reg-event-id").value = data.id;
      document.getElementById("checkin-event-id").value = data.id;
      e.target.reset();
    } else if (res.status === 401) {
      localStorage.removeItem("jwt_token");
      updateAuthUI();
      setMessage("create-event-msg", "Session expired. Please log in again.", "err");
    } else {
      setMessage("create-event-msg", data.detail || "Could not create event", "err");
    }
  } catch (err) {
    setMessage("create-event-msg", "Network/CORS error reaching server.", "err");
  }
});

// ==========================================
// 2. GUEST FLOW: VIEW EVENT -> REGISTER -> QR
// ==========================================

document.getElementById("view-event-btn").addEventListener("click", async () => {
  const eventId = document.getElementById("view-event-id").value;
  const detailsBox = document.getElementById("event-details");
  detailsBox.classList.add("hidden");

  if (!eventId) {
    setMessage("view-event-msg", "Enter an Event ID first.", "err");
    return;
  }

  setMessage("view-event-msg", "Fetching event...");

  try {
    const res = await fetch(`${API_BASE}/events/${eventId}`);
    const data = await res.json();

    if (res.ok) {
      setMessage("view-event-msg", "");
      detailsBox.innerHTML = `
        <strong>${data.name}</strong><br />
        Venue: ${data.venue}<br />
        Starts: ${new Date(data.starts_at).toLocaleString()}<br />
        Seats Left: <strong>${data.seats_left}</strong> / ${data.capacity}
      `;
      detailsBox.classList.remove("hidden");
    } else if (res.status === 404) {
      setMessage("view-event-msg", "Event not found (404).", "err");
    } else {
      setMessage("view-event-msg", data.detail || "Error loading event.", "err");
    }
  } catch (err) {
    setMessage("view-event-msg", "Network/CORS error reaching server.", "err");
  }
});

document.getElementById("register-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const eventId = document.getElementById("reg-event-id").value;
  const qrContainer = document.getElementById("qr-container");
  qrContainer.classList.add("hidden");

  setMessage("register-msg", "Registering...");

  const payload = {
    name: document.getElementById("reg-name").value.trim(),
    email: document.getElementById("reg-email").value.trim(),
  };

  try {
    const res = await fetch(`${API_BASE}/events/${eventId}/registrations`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();

    if (res.status === 201) {
      setMessage("register-msg", "Registered! Your ticket QR is ready below.", "ok");
      // Automatically render the QR code image from the backend endpoint
      document.getElementById("qr-image").src = `${API_BASE}/tickets/${data.ticket_token}/qr`;
      document.getElementById("ticket-token-display").textContent = data.ticket_token;
      qrContainer.classList.remove("hidden");
      e.target.reset();
    } else if (res.status === 409) {
      // Full event or duplicate email
      setMessage("register-msg", `Cannot register (409): ${data.detail}`, "err");
    } else if (res.status === 404) {
      setMessage("register-msg", "Event not found (404).", "err");
    } else {
      setMessage("register-msg", data.detail || "Registration failed.", "err");
    }
  } catch (err) {
    setMessage("register-msg", "Network/CORS error reaching server.", "err");
  }
});

// ==========================================
// 3. OWNER CHECK-IN FLOW (200 / 409 / 404)
// ==========================================

document.getElementById("checkin-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const token = localStorage.getItem("jwt_token");
  if (!token) {
    setMessage("checkin-result", "Please log in as the event owner first (401).", "err");
    return;
  }

  const eventId = document.getElementById("checkin-event-id").value;
  const ticketToken = document.getElementById("checkin-token").value.trim();
  setMessage("checkin-result", "Checking in...");

  try {
    const res = await fetch(`${API_BASE}/events/${eventId}/check-ins`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ ticket_token: ticketToken }),
    });
    const data = await res.json();

    if (res.status === 200) {
      setMessage(
        "checkin-result",
        `200 OK — Checked in ${data.name} at ${new Date(data.checked_in_at).toLocaleTimeString()}`,
        "ok"
      );
    } else if (res.status === 409) {
      setMessage("checkin-result", `409 Conflict — Ticket already used!`, "warn");
    } else if (res.status === 404) {
      setMessage("checkin-result", `404 Not Found — Invalid token or wrong event.`, "err");
    } else if (res.status === 403) {
      setMessage("checkin-result", `403 Forbidden — You do not own this event.`, "err");
    } else if (res.status === 401) {
      setMessage("checkin-result", `401 Unauthorized — Invalid or expired login.`, "err");
    } else {
      setMessage("checkin-result", data.detail || "Check-in failed.", "err");
    }
  } catch (err) {
    setMessage("checkin-result", "Network/CORS error reaching server.", "err");
  }
});
