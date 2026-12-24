import { addMonths, startOfMonth } from "devignerui/date-range";

const DATE_ONLY_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;
const bookingDateFormatter = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Kolkata",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

export function bookingToday(now = new Date()) {
  const parts = bookingDateFormatter.formatToParts(now);
  const year = Number(parts.find(({ type }) => type === "year").value);
  const month = Number(parts.find(({ type }) => type === "month").value);
  const day = Number(parts.find(({ type }) => type === "day").value);
  return new Date(year, month - 1, day);
}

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

export function rangeHasUnavailableNights(start, end, ranges) {
  if (!start || !end) {
    return false;
  }

  const first = toDateOnly(start);
  const last = toDateOnly(end);
  return first < last && Boolean(ranges?.some((range) =>
    (range.status === "blocked" || range.status === "confirmed") &&
    range.start_date < last && range.end_date > first
  ));
}

// Always check the selected nights, even while browsing other months.
export function calendarWindow(month, range) {
  const first = startOfMonth(month);
  const start = toDateOnly(first);
  const end = toDateOnly(addMonths(first, 2));
  const checkIn = toDateOnly(range?.start);
  const checkOut = toDateOnly(range?.end);
  return {
    start: checkIn && checkIn < start ? checkIn : start,
    end: checkOut && checkOut > end ? checkOut : end,
  };
}

/** Whether a calendar day sits inside the loaded availability window. */
export function isDateInWindow(date, window) {
  const key = toDateOnly(date);
  if (!key || !window) {
    return false;
  }

  return window.start <= key && key < window.end;
}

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
