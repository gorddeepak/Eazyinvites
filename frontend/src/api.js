import { apiUrl } from "./apiUrl";

function fieldLabel(location) {
  if (!Array.isArray(location)) {
    return "This field";
  }

  const field = [...location]
    .reverse()
    .find((part) => typeof part === "string" && part !== "body");

  return field ? field.replace(/_/g, " ") : "This field";
}

function errorMessage(body, status) {
  if (body && typeof body.detail === "string") {
    return body.detail;
  }

  // Booking conflicts arrive as {detail: {message, conflicts}}.
  if (
    body &&
    body.detail &&
    typeof body.detail === "object" &&
    typeof body.detail.message === "string"
  ) {
    return body.detail.message;
  }

  // FastAPI validation errors arrive as a list of {loc, msg, type}.
  if (body && Array.isArray(body.detail)) {
    const messages = body.detail
      .filter((item) => item && typeof item.msg === "string")
      .map((item) => `${fieldLabel(item.loc)}: ${item.msg}`);

    if (messages.length > 0) {
      return messages.join(" ");
    }
  }

  if (status === 401) {
    return "Please sign in to continue.";
  }
  if (status === 403) {
    return "This request was blocked. Please refresh the page and try again.";
  }
  if (status === 404) {
    return "That listing could not be found.";
  }
  if (status === 413) {
    return "That file is too large.";
  }
  if (status === 422) {
    return "Please check the form and try again.";
  }
  return "Something went wrong. Please try again.";
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(apiUrl(`/api${path}`), {
      credentials: "include",
      ...options,
    });
  } catch {
    throw new Error("The API is unavailable. Is FastAPI running?");
  }

  if (!response.ok) {
    let body = null;
    try {
      body = await response.json();
    } catch {
      // Keep the status-based message when the response is not JSON.
    }

    const error = new Error(errorMessage(body, response.status));
    error.status = response.status;
    error.detail = body?.detail;
    error.conflicts = body?.detail?.conflicts;
    throw error;
  }

  return response.json();
}

function send(path, method, body) {
  return request(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function post(path, body) {
  return send(path, "POST", body);
}

export function getListings() {
  return request("/listings");
}

export function searchListings(filters) {
  return request(`/listings/search${queryString(filters)}`);
}

export function getListing(listingId) {
  return request(`/listings/${encodeURIComponent(listingId)}`);
}

export function getListingAvailability(listingId, startDate, endDate) {
  const params = new URLSearchParams({
    start_date: startDate,
    end_date: endDate,
  });
  return request(
    `/listings/${encodeURIComponent(listingId)}/availability?${params.toString()}`,
  );
}

export function createBooking(listingId, booking) {
  return post(`/listings/${encodeURIComponent(listingId)}/bookings`, booking);
}

// Lifecycle endpoints take no body; ownership and the new status come from the
// session and the stored record.
export function acceptHostBooking(listingId, bookingId) {
  return request(
    `/host/listings/${encodeURIComponent(listingId)}/bookings/${encodeURIComponent(bookingId)}/accept`,
    { method: "POST" },
  );
}

export function rejectHostBooking(listingId, bookingId) {
  return request(
    `/host/listings/${encodeURIComponent(listingId)}/bookings/${encodeURIComponent(bookingId)}/reject`,
    { method: "POST" },
  );
}

export function cancelHostBooking(listingId, bookingId) {
  return request(
    `/host/listings/${encodeURIComponent(listingId)}/bookings/${encodeURIComponent(bookingId)}/cancel`,
    { method: "POST" },
  );
}

export function cancelGuestBooking(bookingId) {
  return request(`/bookings/${encodeURIComponent(bookingId)}/cancel`, {
    method: "POST",
  });
}

export function getMyBookings() {
  return request("/bookings/me");
}

function queryString(params) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    query.set(key, String(value));
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}

// Host dashboard. The browser supplies the auth cookie and Origin header;
// ownership is always enforced by the backend.
export function getHostListings() {
  return request("/host/listings");
}

export function getHostBookings(
  listingId,
  { startDate, endDate, status, limit } = {},
) {
  if (Boolean(startDate) !== Boolean(endDate)) {
    return Promise.reject(
      new Error("Provide both startDate and endDate, or neither."),
    );
  }
  const query = queryString({
    start_date: startDate,
    end_date: endDate,
    status,
    limit,
  });
  return request(
    `/host/listings/${encodeURIComponent(listingId)}/bookings${query}`,
  );
}

export function getHostBlockedDates(listingId, { startDate, endDate } = {}) {
  if (Boolean(startDate) !== Boolean(endDate)) {
    return Promise.reject(
      new Error("Provide both startDate and endDate, or neither."),
    );
  }
  const query = queryString({ start_date: startDate, end_date: endDate });
  return request(
    `/host/listings/${encodeURIComponent(listingId)}/blocked-dates${query}`,
  );
}

export function createHostBlockedDate(listingId, block) {
  return post(
    `/host/listings/${encodeURIComponent(listingId)}/blocked-dates`,
    block,
  );
}

export function deleteHostBlockedDate(listingId, blockId) {
  return request(
    `/host/listings/${encodeURIComponent(listingId)}/blocked-dates/${encodeURIComponent(blockId)}`,
    { method: "DELETE" },
  );
}

export function getMyListings() {
  return request("/listings/mine");
}

export function createListing(listing) {
  return post("/listings", listing);
}

export function updateListing(listingId, changes) {
  return send(`/listings/${encodeURIComponent(listingId)}`, "PATCH", changes);
}

export function deleteListing(listingId) {
  return request(`/listings/${encodeURIComponent(listingId)}`, {
    method: "DELETE",
  });
}

export function deleteListingImage(listingId) {
  return request(`/listings/${encodeURIComponent(listingId)}/image`, {
    method: "DELETE",
  });
}

export function uploadListingImage(listingId, file) {
  const body = new FormData();
  body.append("file", file);

  // Do not set Content-Type: the browser adds the multipart boundary.
  return request(`/listings/${encodeURIComponent(listingId)}/images`, {
    method: "POST",
    body,
  });
}

export function deleteListingPhoto(listingId, imageId) {
  return request(
    `/listings/${encodeURIComponent(listingId)}/images/${encodeURIComponent(imageId)}`,
    { method: "DELETE" },
  );
}

export function reorderListingImages(listingId, imageIds) {
  return send(`/listings/${encodeURIComponent(listingId)}/images`, "PATCH", {
    image_ids: imageIds,
  });
}

export function getReviews(listingId) {
  return request(`/listings/${encodeURIComponent(listingId)}/reviews`);
}

export function createReview(listingId, review) {
  return post(`/listings/${encodeURIComponent(listingId)}/reviews`, review);
}

export function updateReview(listingId, reviewId, changes) {
  return send(
    `/listings/${encodeURIComponent(listingId)}/reviews/${encodeURIComponent(reviewId)}`,
    "PATCH",
    changes
  );
}

export function deleteReview(listingId, reviewId) {
  return request(
    `/listings/${encodeURIComponent(listingId)}/reviews/${encodeURIComponent(reviewId)}`,
    { method: "DELETE" }
  );
}

export function uploadImage(file) {
  const body = new FormData();
  body.append("file", file);

  // Do not set Content-Type: the browser adds the multipart boundary.
  return request("/uploads", { method: "POST", body });
}

export function getConfig() {
  return request("/config");
}

export function generateDescription(details) {
  return post("/ai/generate-description", details);
}

export function aiSearch(query) {
  return post("/listings/ai-search", { query });
}

export function getMe() {
  return request("/auth/me");
}

export function login(credentials) {
  return post("/auth/login", credentials);
}

export function signup(details) {
  return post("/auth/signup", details);
}

export function logout() {
  return post("/auth/logout", {});
}
