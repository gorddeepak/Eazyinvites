import { addDays, compareDays, startOfDay } from "devignerui/date-range";

// Availability and booking dates are date-only values. They are deliberately
// never routed through a UTC timestamp: `new Date("2026-11-03")` is UTC
// midnight, which is the previous day in some timezones.
const DATE_ONLY_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;

export function toDateOnly(date) {
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) {
    return null;
  }

  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function parseDateOnly(value) {
  if (typeof value !== "string") {
    return null;
  }

  const match = DATE_ONLY_PATTERN.exec(value);
  if (!match) {
    return null;
  }

  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const date = new Date(year, month - 1, day);

  // Reject values such as 2026-02-31 that Date would silently roll over.
  if (
    date.getFullYear() !== year ||
    date.getMonth() !== month - 1 ||
    date.getDate() !== day
  ) {
    return null;
  }

  return date;
}

/** The unavailable status for a calendar day, or null when it is available.
 *  Ranges are half-open `[start_date, end_date)`, so the end date itself is
 *  free. Both confirmed bookings and manual blocks are unavailable. */
export function getUnavailableStatus(date, ranges) {
  const key = toDateOnly(date);
  if (!key || !Array.isArray(ranges)) {
    return null;
  }

  let blocked = null;
  for (const range of ranges) {
    if (
      typeof range?.start_date === "string" &&
      typeof range?.end_date === "string" &&
      range.start_date <= key &&
      key < range.end_date
    ) {
      if (range.status === "confirmed") {
        return "confirmed";
      }
      if (range.status === "blocked") {
        blocked = "blocked";
      }
    }
  }

  return blocked;
}

/** The host calendar status for a day. Confirmed bookings and manual blocks
 *  are unavailable, while pending requests are shown but stay selectable.
 *  Rejected and cancelled bookings must be filtered out by the caller.
 *
 *  The half-open rule is shared with the guest calendar: a range occupies
 *  `[start_date, end_date)`, so its end date is never marked. */
export function getHostDateStatus(date, ranges) {
  const unavailable = getUnavailableStatus(date, ranges);
  if (unavailable) {
    return unavailable;
  }

  const key = toDateOnly(date);
  if (!key || !Array.isArray(ranges)) {
    return null;
  }

  for (const range of ranges) {
    if (
      range?.status === "pending" &&
      typeof range.start_date === "string" &&
      typeof range.end_date === "string" &&
      range.start_date <= key &&
      key < range.end_date
    ) {
      return "pending";
    }
  }

  return null;
}

/** Whether any occupied night in `[start, end)` is unavailable. The checkout
 *  date is exclusive and is never inspected. */
export function rangeHasUnavailableNights(start, end, ranges) {
  if (!start || !end) {
    return false;
  }

  const limit = startOfDay(end);
  let cursor = startOfDay(start);
  while (compareDays(cursor, limit) < 0) {
    if (getUnavailableStatus(cursor, ranges)) {
      return true;
    }
    cursor = addDays(cursor, 1);
  }

  return false;
}

/** Whether a calendar day sits inside the loaded availability window. */
export function isDateInWindow(date, window) {
  const key = toDateOnly(date);
  if (!key || !window) {
    return false;
  }

  return window.start <= key && key < window.end;
}

/** Whether every occupied night of `[start, end)` is inside the loaded window.
 *  The exclusive checkout date may equal `window.end`. */
export function isRangeInWindow(start, end, window) {
  if (!start || !end || !window) {
    return false;
  }

  const startKey = toDateOnly(start);
  const endKey = toDateOnly(end);
  if (!startKey || !endKey) {
    return false;
  }

  return window.start <= startKey && endKey <= window.end;
}
