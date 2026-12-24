import test from "node:test";
import assert from "node:assert/strict";
import {
  bookingToday,
  calendarWindow,
  parseDateOnly,
  rangeHasUnavailableNights,
  toDateOnly,
} from "../src/bookingDates.js";
import { returnPath } from "../src/returnPath.js";
import { formatDateOnly } from "../src/format.js";

test("India midnight is independent of browser time", () => {
  assert.equal(
    toDateOnly(bookingToday(new Date("2026-10-31T18:29:59Z"))),
    "2026-10-31",
  );
  assert.equal(
    toDateOnly(bookingToday(new Date("2026-10-31T18:30:00Z"))),
    "2026-11-01",
  );
  assert.equal(formatDateOnly("2027-02-29"), "—");
});

test("selected stay remains covered as the calendar moves", () => {
  const stay = {
    start: parseDateOnly("2027-05-01"),
    end: parseDateOnly("2027-05-05"),
  };
  assert.deepEqual(calendarWindow(parseDateOnly("2026-12-01"), stay), {
    start: "2026-12-01",
    end: "2027-05-05",
  });
  assert.deepEqual(calendarWindow(parseDateOnly("2027-07-01"), stay), {
    start: "2027-05-01",
    end: "2027-09-01",
  });
});

test("checkout is exclusive and pending stays remain free", () => {
  const stay = [parseDateOnly("2027-05-01"), parseDateOnly("2027-05-05")];
  const range = {
    start_date: "2027-05-05",
    end_date: "2027-05-06",
    status: "blocked",
  };
  assert.equal(rangeHasUnavailableNights(...stay, [range]), false);
  range.start_date = "2027-05-03";
  assert.equal(rangeHasUnavailableNights(...stay, [range]), true);
  assert.equal(
    rangeHasUnavailableNights(...stay, [{ ...range, status: "pending" }]),
    false,
  );
});

test("only a local sign-in destination is retained", () => {
  const next = "/listings/abc?guests=4&check_in=2027-05-01";
  assert.equal(returnPath(new URLSearchParams({ next })), next);
  for (const path of [
    "//example.com",
    "/\\example.com",
    "https://example.com",
  ]) {
    assert.equal(returnPath(new URLSearchParams({ next: path })), "/");
  }
});
