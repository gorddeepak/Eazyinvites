import { useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { Loader2, X } from "lucide-react";

import { cancelGuestBooking, getMyBookings } from "../api";
import { useAuth } from "../auth";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "../components/ui/alert-dialog";
import ListingImage from "../components/ListingImage";
import { formatAmount, formatDateOnly, formatTimestamp } from "../format";

const STATUS_LABELS = {
  pending: "Pending confirmation",
  confirmed: "Confirmed",
  rejected: "Rejected",
  cancelled: "Cancelled",
};

const STATUS_CLASSES = {
  pending: "border-amber-200 bg-amber-50 text-amber-800",
  confirmed: "border-emerald-200 bg-emerald-50 text-emerald-800",
  rejected: "border-red-200 bg-red-50 text-red-700",
  cancelled: "border-clay bg-clay/60 text-earth",
};

const PAYMENT_LABELS = {
  unpaid: "Payment unpaid",
  paid: "Payment paid",
};

const PAYMENT_CLASSES = {
  unpaid: "border-amber-200 bg-amber-50 text-amber-800",
  paid: "border-emerald-200 bg-emerald-50 text-emerald-800",
};

// Guest cancellation failures use their own copy so raw API details are never
// shown. A 409 means the booking changed while this page was open.
function describeCancelError(error) {
  if (error?.status === 401) {
    return "Your session has expired. Sign in again to manage your bookings.";
  }
  if (error?.status === 403) {
    return "This request was blocked. Refresh the page and try again.";
  }
  if (error?.status === 404) {
    return "This booking could not be found. Your bookings have been refreshed.";
  }
  if (error?.status === 409) {
    return "This booking can no longer be cancelled. It may have already been accepted, rejected or cancelled. Your bookings have been refreshed.";
  }
  if (error?.status === 503) {
    return "Booking actions are temporarily unavailable. Please try again later.";
  }
  if (!error?.status) {
    return "We couldn't reach the server. Check your connection and try again.";
  }
  return "We couldn't cancel this booking. Please try again.";
}

function MyBookingsSkeleton() {
  return (
    <div className="space-y-5">
      {Array.from({ length: 2 }, (_, index) => (
        <div
          key={index}
          className="overflow-hidden rounded-3xl border border-clay bg-white/60"
        >
          <div className="flex flex-col sm:flex-row">
            <div className="aspect-[4/3] animate-pulse bg-clay sm:aspect-auto sm:w-56" />
            <div className="flex-1 space-y-3 p-5">
              <div className="h-2.5 w-28 animate-pulse rounded bg-clay" />
              <div className="h-5 w-2/3 animate-pulse rounded bg-clay" />
              <div className="h-16 w-full animate-pulse rounded-2xl bg-clay" />
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

function BookingCard({ booking, onCancel, cancelling, actionsDisabled }) {
  const title = booking.listing_title || "Stay no longer available";
  const statusLabel = STATUS_LABELS[booking.status] || booking.status;
  const statusClass =
    STATUS_CLASSES[booking.status] || "border-clay bg-clay/60 text-earth";
  const paymentLabel =
    PAYMENT_LABELS[booking.payment_status] || booking.payment_status;
  const paymentClass =
    PAYMENT_CLASSES[booking.payment_status] ||
    "border-clay bg-linen text-earth";
  const pending = booking.status === "pending";
  const canCancel = pending || booking.status === "confirmed";

  return (
    <article className="overflow-hidden rounded-3xl border border-clay bg-white/70 shadow-sm">
      <div className="flex flex-col sm:flex-row">
        <div className="shrink-0 bg-clay sm:w-56">
          <div className="aspect-[4/3] sm:h-full sm:aspect-auto">
            <ListingImage
              src={booking.listing_image_url}
              alt={title}
              className="h-full w-full object-cover"
            />
          </div>
        </div>

        <div className="min-w-0 flex-1 p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-sand">
                Booking request
              </p>
              <h2 className="mt-1 truncate font-display text-lg font-bold text-ink">
                {title}
              </h2>
            </div>
            <div className="flex flex-wrap gap-2">
              <span
                className={`inline-flex rounded-full border px-3 py-1 text-[11px] font-semibold ${statusClass}`}
              >
                {statusLabel}
              </span>
              <span
                className={`inline-flex rounded-full border px-3 py-1 text-[11px] font-semibold ${paymentClass}`}
              >
                {paymentLabel}
              </span>
            </div>
          </div>

          <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                Check-in
              </dt>
              <dd className="mt-0.5 font-semibold text-earth">
                {formatDateOnly(booking.check_in)}
              </dd>
            </div>
            <div>
              <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                Check-out
              </dt>
              <dd className="mt-0.5 font-semibold text-earth">
                {formatDateOnly(booking.check_out)}
              </dd>
            </div>
            <div>
              <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                Nights
              </dt>
              <dd className="mt-0.5 font-semibold text-earth">
                {typeof booking.total_nights === "number"
                  ? booking.total_nights
                  : "—"}
              </dd>
            </div>
            <div>
              <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                Guests
              </dt>
              <dd className="mt-0.5 font-semibold text-earth">
                {typeof booking.guests === "number" ? booking.guests : "—"}
              </dd>
            </div>
            <div>
              <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                Price per night
              </dt>
              <dd className="mt-0.5 font-semibold text-earth">
                {formatAmount(booking.price_per_night)}
              </dd>
            </div>
            <div>
              <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                Total
              </dt>
              <dd className="mt-0.5 font-display text-base font-bold text-ink">
                {formatAmount(booking.total_amount)}
              </dd>
            </div>
          </dl>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-sand">
              Requested {formatTimestamp(booking.created_at)}
            </p>
            {booking.listing_title && (
              <Link
                to={`/listings/${booking.listing_id}`}
                className="text-xs font-semibold text-earth underline-offset-4 transition hover:text-ink hover:underline"
              >
                View stay
              </Link>
            )}
          </div>

          {canCancel && (
            <div className="mt-4 border-t border-clay pt-4">
              <button
                type="button"
                onClick={() => onCancel(booking)}
                disabled={actionsDisabled}
                className="inline-flex items-center gap-1.5 rounded-full border border-red-200 px-4 py-2 text-xs font-semibold text-red-700 transition hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {cancelling && (
                  <Loader2
                    className="size-3.5 animate-spin"
                    aria-hidden="true"
                  />
                )}
                {cancelling
                  ? pending
                    ? "Cancelling request…"
                    : "Cancelling booking…"
                  : pending
                    ? "Cancel request"
                    : "Cancel booking"}
              </button>
            </div>
          )}
        </div>
      </div>
    </article>
  );
}

export default function MyBookingsPage() {
  const { user, status: authStatus } = useAuth();
  const [bookings, setBookings] = useState([]);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");
  const [errorStatus, setErrorStatus] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [actionError, setActionError] = useState("");
  const [actionErrorStatus, setActionErrorStatus] = useState(null);
  const [notice, setNotice] = useState("");
  const [cancellingId, setCancellingId] = useState(null);
  const [bookingToCancel, setBookingToCancel] = useState(null);

  useEffect(() => {
    if (!user) {
      return undefined;
    }

    let active = true;
    setStatus("loading");
    setError("");
    setErrorStatus(null);

    getMyBookings()
      .then((data) => {
        if (!active) return;
        setBookings(Array.isArray(data) ? data : []);
        setStatus("ready");
      })
      .catch((requestError) => {
        if (!active) return;
        setError(requestError.message);
        setErrorStatus(requestError.status || null);
        setStatus("error");
      });

    return () => {
      active = false;
    };
  }, [user, reloadKey]);

  useEffect(() => {
    if (!notice) {
      return undefined;
    }
    const timer = setTimeout(() => setNotice(""), 6000);
    return () => clearTimeout(timer);
  }, [notice]);

  function handleCancelClick(booking) {
    if (booking.status === "pending") {
      handleCancelBooking(booking);
    } else {
      setBookingToCancel(booking);
    }
  }

  async function handleCancelBooking(booking) {
    if (!booking || cancellingId) return;

    setCancellingId(booking.id);
    setActionError("");
    setActionErrorStatus(null);
    setNotice("");

    try {
      const updated = await cancelGuestBooking(booking.id);

      // Only reflect the cancellation after the backend confirms it. Payment
      // status is copied from the response and stays independent.
      setBookings((current) =>
        current.map((entry) =>
          entry.id === booking.id
            ? { ...entry, ...(updated || {}), status: "cancelled" }
            : entry,
        ),
      );
      setNotice(
        booking.status === "pending"
          ? "Booking request cancelled. The host will no longer review it."
          : "Booking cancelled. Those dates are available to other guests again.",
      );
      setReloadKey((key) => key + 1);
    } catch (requestError) {
      setActionError(describeCancelError(requestError));
      setActionErrorStatus(requestError.status || null);

      // 404 and 409 mean this page is out of date; pull the latest list.
      if (requestError.status === 404 || requestError.status === 409) {
        setReloadKey((key) => key + 1);
      }
    } finally {
      setCancellingId(null);
      setBookingToCancel(null);
    }
  }

  if (authStatus === "loading") {
    return (
      <p className="mx-auto max-w-md px-4 py-24 text-center text-sm text-sand">
        Checking your session…
      </p>
    );
  }

  if (!user) {
    return <Navigate to="/login?next=%2Fmy-bookings" replace />;
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-sand">
            Guest stays
          </p>
          <h1 className="mt-1 font-display text-3xl font-bold text-ink sm:text-4xl">
            My bookings
          </h1>
          <p className="mt-2 text-sm text-sand">
            Requests you have sent to hosts, with the price saved when you
            booked.
          </p>
        </div>
        <Link
          to="/"
          className="rounded-full border border-clay px-5 py-3 text-sm font-semibold text-earth transition hover:border-sand"
        >
          Browse stays
        </Link>
      </div>

      {notice && (
        <div
          role="status"
          className="mt-4 flex items-start justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          <span>{notice}</span>
          <button
            type="button"
            onClick={() => setNotice("")}
            aria-label="Dismiss notification"
            className="rounded-full p-1 transition hover:bg-emerald-100"
          >
            <X className="size-3.5" aria-hidden="true" />
          </button>
        </div>
      )}

      {actionError && (
        <div
          role="alert"
          className="mt-4 flex items-start justify-between gap-3 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
        >
          <span className="flex flex-col gap-1">
            <span>{actionError}</span>
            {actionErrorStatus === 401 && (
              <Link
                to="/login?next=%2Fmy-bookings"
                className="text-xs font-semibold underline underline-offset-4"
              >
                Sign in again
              </Link>
            )}
          </span>
          <button
            type="button"
            onClick={() => {
              setActionError("");
              setActionErrorStatus(null);
            }}
            aria-label="Dismiss error"
            className="rounded-full p-1 transition hover:bg-red-100"
          >
            <X className="size-3.5" aria-hidden="true" />
          </button>
        </div>
      )}

      <div className="mt-8">
        {status === "loading" && <MyBookingsSkeleton />}

        {status === "error" && (
          <div className="rounded-3xl border border-clay bg-white/60 px-6 py-14 text-center">
            <p className="font-display text-xl font-semibold text-ink">
              We couldn't load your bookings
            </p>
            <p className="mx-auto mt-2 max-w-md text-sm text-sand">
              {error || "The bookings API is unavailable."}
            </p>
            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <button
                type="button"
                onClick={() => setReloadKey((key) => key + 1)}
                className="rounded-full bg-earth px-6 py-3 text-sm font-semibold text-linen transition hover:bg-ink"
              >
                Try again
              </button>
              {errorStatus === 401 && (
                <Link
                  to="/login?next=%2Fmy-bookings"
                  className="rounded-full border border-clay px-6 py-3 text-sm font-semibold text-earth transition hover:border-sand"
                >
                  Sign in again
                </Link>
              )}
            </div>
          </div>
        )}

        {status === "ready" &&
          (bookings.length === 0 ? (
            <div className="rounded-3xl border border-clay bg-white/60 px-6 py-14 text-center">
              <p className="font-display text-xl font-semibold text-ink">
                No booking requests yet.
              </p>
              <p className="mx-auto mt-2 max-w-md text-sm text-sand">
                When you request a stay, it will appear here while the host
                reviews it.
              </p>
              <Link
                to="/"
                className="mt-6 inline-block rounded-full bg-earth px-6 py-3 text-sm font-semibold text-linen transition hover:bg-ink"
              >
                Browse stays
              </Link>
            </div>
          ) : (
            <div className="space-y-5">
              {bookings.map((booking) => (
                <BookingCard
                  key={booking.id}
                  booking={booking}
                  onCancel={handleCancelClick}
                  cancelling={cancellingId === booking.id}
                  actionsDisabled={Boolean(cancellingId)}
                />
              ))}
            </div>
          ))}
      </div>

      <AlertDialog
        open={Boolean(bookingToCancel)}
        onOpenChange={(open) => {
          if (!open && !cancellingId) setBookingToCancel(null);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Cancel this confirmed booking?</AlertDialogTitle>
            <AlertDialogDescription>
              {bookingToCancel
                ? `Your stay at ${
                    bookingToCancel.listing_title || "this property"
                  } from ${formatDateOnly(
                    bookingToCancel.check_in,
                  )} to ${formatDateOnly(
                    bookingToCancel.check_out,
                  )} will be cancelled, and those dates will become available again. EazyInvites does not process online payments or refunds. Please contact the host directly to arrange any payment or refund.`
                : ""}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={Boolean(cancellingId)}>
              Keep booking
            </AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              disabled={Boolean(cancellingId)}
              onClick={(event) => {
                // Keep the dialog open until the request finishes so the
                // spinner and any failure message stay visible.
                event.preventDefault();
                handleCancelBooking(bookingToCancel);
              }}
            >
              {cancellingId && (
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              )}
              {cancellingId ? "Cancelling…" : "Cancel booking"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
