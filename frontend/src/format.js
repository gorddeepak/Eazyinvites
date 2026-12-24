import { parseDateOnly } from "./bookingDates.js";

export function formatPrice(price) {
  if (typeof price !== "number") {
    return "Price unavailable";
  }

  return `₹${price.toLocaleString("en-IN")} / night`;
}

export function formatAmount(amount) {
  if (typeof amount !== "number" || !Number.isFinite(amount)) {
    return "—";
  }

  return `₹${amount.toLocaleString("en-IN")}`;
}

export function formatDate(date, options = {}) {
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) {
    return "—";
  }

  return date.toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    ...options,
  });
}

export function formatDateOnly(value, options = {}) {
  return formatDate(parseDateOnly(value), options);
}

export function formatTimestamp(value) {
  if (!value) {
    return "—";
  }

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }

  return formatDate(date);
}
