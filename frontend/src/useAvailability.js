import { useEffect, useState } from "react";
import { getListingAvailability } from "./api";
import { calendarWindow } from "./bookingDates";

export function useAvailability(listingId, month, range) {
  const { start, end } = calendarWindow(month, range);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState(null);
  const key = [listingId, start, end, revision].join("|");

  function refreshAvailability() {
    setRevision((current) => current + 1);
  }

  useEffect(() => {
    if (!listingId) return;
    const controller = new AbortController();
    getListingAvailability(listingId, start, end, controller.signal)
      .then(({ unavailable_ranges }) => {
        setResult({
          key,
          status: "ready",
          window: { start, end },
          ranges: unavailable_ranges,
        });
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          setResult({ key, status: "error", error: error.message, ranges: [] });
        }
      });
    window.addEventListener("focus", refreshAvailability);
    return () => {
      controller.abort();
      window.removeEventListener("focus", refreshAvailability);
    };
  }, [listingId, start, end, key]);

  const availability =
    result?.key === key ? result : { status: "loading", ranges: [] };
  return {
    availability,
    availabilityReady: availability.status === "ready",
    refreshAvailability,
  };
}
