import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import {
  nightsBetween,
  startOfDay,
  startOfMonth,
} from "devignerui/date-range";
import {
  CalendarDays,
  CalendarRange,
  CheckCircle2,
  Clock3,
  Loader2,
  Mail,
  MessageSquare,
  Phone,
  RefreshCw,
  Trash2,
  Users,
  X,
} from "lucide-react";

import {
  acceptHostBooking,
  cancelHostBooking,
  createHostBlockedDate,
  deleteHostBlockedDate,
  getHostBlockedDates,
  getHostBookings,
  getHostListings,
  rejectHostBooking,
} from "../api";
import { useAuth } from "../auth";
import {
  getHostDateStatus,
  parseDateOnly,
  rangeHasUnavailableNights,
  toDateOnly,
} from "../bookingDates";
import ListingImage from "../components/ListingImage";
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
import { AvailabilityCalendar } from "../components/ui/date-range-picker";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "../components/ui/sheet";
import {
  formatAmount,
  formatDate,
  formatDateOnly,
  formatPrice,
  formatTimestamp,
} from "../format";

// The host API caps a booking response at 500. Loading the property's dataset
// once keeps metrics, the booking list and the calendar consistent, and month
// navigation never needs a second window request.
const BOOKING_LIMIT = 500;

const BOOKING_STATUS = {
  pending: {
    label: "Pending request",
    className: "border-amber-200 bg-amber-50 text-amber-800",
  },
  confirmed: {
    label: "Confirmed",
    className: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
  rejected: {
    label: "Rejected",
    className: "border-red-200 bg-red-50 text-red-700",
  },
  cancelled: {
    label: "Cancelled",
    className: "border-clay bg-clay/60 text-earth",
  },
};

const PAYMENT_STATUS = {
  unpaid: {
    label: "Payment unpaid",
    className: "border-amber-200 bg-amber-50 text-amber-800",
  },
  paid: {
    label: "Payment paid",
    className: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
};

const BLOCK_REASONS = [
  { value: "maintenance", label: "Maintenance" },
  { value: "personal", label: "Personal use" },
  { value: "external_booking", label: "External booking" },
  { value: "other", label: "Other" },
];

const REASON_LABELS = Object.fromEntries(
  BLOCK_REASONS.map((reason) => [reason.value, reason.label]),
);

const FILTERS = [
  { id: "all", label: "All", matches: () => true },
  { id: "pending", label: "Pending", matches: (booking) => booking.status === "pending" },
  {
    id: "confirmed",
    label: "Confirmed",
    matches: (booking) => booking.status === "confirmed",
  },
  {
    id: "closed",
    label: "Rejected & cancelled",
    matches: (booking) =>
      booking.status === "rejected" || booking.status === "cancelled",
  },
];

const EMPTY_COPY = {
  all: {
    title: "No bookings yet.",
    body: "When a guest requests these dates, the request will appear here.",
  },
  pending: {
    title: "No pending requests.",
    body: "New requests will appear here for you to review.",
  },
  confirmed: {
    title: "No confirmed bookings.",
    body: "Confirmed stays will appear here and on the calendar.",
  },
  closed: {
    title: "No rejected or cancelled bookings.",
    body: "Closed requests stay listed here for reference.",
  },
};

function formatNights(count) {
  return `${count} ${count === 1 ? "night" : "nights"}`;
}

function describeError(error, fallback) {
  if (error?.status === 401) {
    return "Your session has expired. Sign in again to manage your properties.";
  }
  if (error?.status === 403) {
    return "This request was blocked. Refresh the page and try again.";
  }
  if (error?.status === 404) {
    return "That property could not be found. It may have been removed.";
  }
  if (error?.status === 503) {
    return "The database is temporarily unavailable. Please try again.";
  }
  return error?.message || fallback;
}

// 409 means the booking moved on or its dates became unavailable; 503 can mean
// the availability guards are not ready. Never surface raw API detail here.
function describeBookingActionError(error) {
  if (error?.status === 401) {
    return "Your session has expired. Sign in again to manage bookings.";
  }
  if (error?.status === 403) {
    return "This request was blocked. Refresh the page and try again.";
  }
  if (error?.status === 404) {
    return "This booking could not be found. The booking list has been refreshed.";
  }
  if (error?.status === 409) {
    // A 409 can also mean the dates became unavailable (for example a manual
    // block was added while the request was pending). Surface the conflict
    // instead of implying the booking changed status.
    if (Array.isArray(error.conflicts) && error.conflicts.length > 0) {
      const ranges = error.conflicts
        .map(
          (conflict) =>
            `${formatDateOnly(conflict.start_date)} → ${formatDateOnly(conflict.end_date)}`,
        )
        .join(", ");
      const reason = (error.message || "Those dates are not available.").replace(
        /[.!?]+$/,
        "",
      );
      return `${reason}. Conflicting dates: ${ranges}. The booking is still pending.`;
    }
    return "This booking can no longer be updated. It may have already been accepted, rejected or cancelled. The latest booking data has been refreshed.";
  }
  if (error?.status === 503) {
    return "Booking actions are temporarily unavailable. Please try again later.";
  }
  if (!error?.status) {
    return "We couldn't reach the server. Check your connection and try again.";
  }
  return "We couldn't update this booking. Please try again.";
}


function StatusBadge({ kind, value }) {
  const source = kind === "payment" ? PAYMENT_STATUS : BOOKING_STATUS;
  const entry = source[value] || {
    label: value || "Unknown",
    className: "border-clay bg-linen text-earth",
  };
  return (
    <span
      className={`inline-flex rounded-full border px-3 py-1 text-[11px] font-semibold ${entry.className}`}
    >
      {entry.label}
    </span>
  );
}

function MetricCard({ icon: Icon, label, value, hint, tone }) {
  const tones = {
    amber: "border-amber-200/80 bg-amber-50/70 text-amber-900",
    emerald: "border-emerald-200/80 bg-emerald-50/70 text-emerald-900",
    red: "border-red-200/80 bg-red-50/70 text-red-900",
  };
  return (
    <div className={`rounded-3xl border p-5 ${tones[tone]}`}>
      <div className="flex items-center gap-2 text-[10px] font-bold tracking-[0.16em] uppercase">
        <Icon className="size-3.5" aria-hidden="true" />
        {label}
      </div>
      <p className="mt-2 font-display text-3xl font-bold">{value}</p>
      <p className="mt-1 text-xs opacity-80">{hint}</p>
    </div>
  );
}

function Detail({ label, children }) {
  return (
    <div>
      <dt className="text-[10px] font-bold tracking-[0.14em] text-sand uppercase">
        {label}
      </dt>
      <dd className="mt-0.5 font-semibold text-earth">{children}</dd>
    </div>
  );
}

function ListingsSkeleton() {
  return (
    <div className="mt-8 space-y-6">
      <div className="h-28 animate-pulse rounded-3xl border border-clay bg-white/60" />
      <div className="grid gap-4 sm:grid-cols-3">
        {Array.from({ length: 3 }, (_, index) => (
          <div
            key={index}
            className="h-28 animate-pulse rounded-3xl border border-clay bg-white/60"
          />
        ))}
      </div>
      <div className="h-96 animate-pulse rounded-3xl border border-clay bg-white/60" />
    </div>
  );
}

function PropertySkeleton() {
  return (
    <div className="mt-6 space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        {Array.from({ length: 3 }, (_, index) => (
          <div
            key={index}
            className="h-28 animate-pulse rounded-3xl border border-clay bg-white/60"
          />
        ))}
      </div>
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="h-[34rem] animate-pulse rounded-3xl border border-clay bg-white/60" />
        <div className="space-y-6">
          <div className="h-64 animate-pulse rounded-3xl border border-clay bg-white/60" />
          <div className="h-48 animate-pulse rounded-3xl border border-clay bg-white/60" />
        </div>
      </div>
    </div>
  );
}

function BookingActions({
  booking,
  action,
  disabled,
  onAccept,
  onReject,
  onCancel,
}) {
  if (booking.status !== "pending" && booking.status !== "confirmed") {
    return null;
  }

  const pending = booking.status === "pending";
  const baseClass =
    "inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-semibold transition disabled:cursor-not-allowed disabled:opacity-60";

  return (
    <div className="flex flex-wrap gap-2">
      {pending ? (
        <>
          <button
            type="button"
            onClick={() => onAccept(booking)}
            disabled={disabled}
            className={`${baseClass} bg-earth text-linen hover:bg-ink`}
          >
            {action === "accept" && (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            )}
            {action === "accept" ? "Accepting…" : "Accept"}
          </button>
          <button
            type="button"
            onClick={() => onReject(booking)}
            disabled={disabled}
            className={`${baseClass} border border-red-200 text-red-700 hover:bg-red-50`}
          >
            {action === "reject" && (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            )}
            {action === "reject" ? "Rejecting…" : "Reject"}
          </button>
        </>
      ) : (
        <button
          type="button"
          onClick={() => onCancel(booking)}
          disabled={disabled}
          className={`${baseClass} border border-red-200 text-red-700 hover:bg-red-50`}
        >
          {action === "cancel" && (
            <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
          )}
          {action === "cancel" ? "Cancelling…" : "Cancel booking"}
        </button>
      )}
    </div>
  );
}

function BookingCard({
  booking,
  onOpen,
  onAccept,
  onReject,
  onCancel,
  action,
  actionsDisabled,
}) {
  const guest = booking.guest_name || "Guest";
  const hasActions =
    booking.status === "pending" || booking.status === "confirmed";
  return (
    <article className="rounded-3xl border border-clay bg-white/70 p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[10px] font-bold tracking-[0.16em] text-sand uppercase">
            Guest
          </p>
          <h3 className="mt-1 truncate font-display text-lg font-bold text-ink">
            {guest}
          </h3>
        </div>
        <div className="flex flex-wrap gap-2">
          <StatusBadge kind="booking" value={booking.status} />
          <StatusBadge kind="payment" value={booking.payment_status} />
        </div>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-4">
        <Detail label="Check-in">{formatDateOnly(booking.check_in)}</Detail>
        <Detail label="Check-out">{formatDateOnly(booking.check_out)}</Detail>
        <Detail label="Nights">
          {typeof booking.total_nights === "number"
            ? booking.total_nights
            : "—"}
        </Detail>
        <Detail label="Guests">
          {typeof booking.guests === "number" ? booking.guests : "—"}
        </Detail>
      </dl>

      {booking.guest_message && (
        <p className="mt-4 line-clamp-2 rounded-2xl border border-clay bg-linen/70 px-4 py-3 text-sm text-earth">
          {booking.guest_message}
        </p>
      )}

      <div className="mt-4 flex flex-wrap items-end justify-between gap-3 border-t border-clay pt-4">
        <div>
          <p className="text-[10px] font-bold tracking-[0.14em] text-sand uppercase">
            Total at booking
          </p>
          <p className="mt-0.5 font-display text-xl font-bold text-ink">
            {formatAmount(booking.total_amount)}
          </p>
          <p className="text-[11px] text-sand">
            {formatAmount(booking.price_per_night)} per night ·{" "}
            {booking.currency || "INR"}
          </p>
        </div>
        <button
          type="button"
          onClick={() => onOpen(booking)}
          className="rounded-full border border-clay px-4 py-2 text-xs font-semibold text-earth transition hover:border-sand focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sand"
        >
          View details
        </button>
      </div>

      {hasActions && (
        <div className="mt-4 border-t border-clay pt-4">
          <BookingActions
            booking={booking}
            action={action}
            disabled={actionsDisabled}
            onAccept={onAccept}
            onReject={onReject}
            onCancel={onCancel}
          />
        </div>
      )}
    </article>
  );
}

function BookingDetailsSheet({
  booking,
  onOpenChange,
  onAccept,
  onReject,
  onCancel,
  action,
  actionsDisabled,
  actionError,
  actionErrorStatus,
}) {
  const open = Boolean(booking);
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="right"
        className="w-full overflow-y-auto sm:max-w-lg"
      >
        {booking && (
          <>
            <SheetHeader className="border-b border-clay">
              <SheetDescription>Booking details</SheetDescription>
              <SheetTitle className="font-display text-xl font-bold">
                {booking.guest_name || "Guest"}
              </SheetTitle>
              <div className="flex flex-wrap gap-2 pt-1">
                <StatusBadge kind="booking" value={booking.status} />
                <StatusBadge kind="payment" value={booking.payment_status} />
              </div>
            </SheetHeader>

            <div className="space-y-6 px-4 pb-8">
              {actionError && (
                <div
                  role="alert"
                  className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700"
                >
                  <p>{actionError}</p>
                  {actionErrorStatus === 401 && (
                    <Link
                      to="/login?next=%2Fhost%2Fdashboard"
                      className="mt-1 inline-block font-semibold underline underline-offset-4"
                    >
                      Sign in again
                    </Link>
                  )}
                </div>
              )}
              <section>
                <h3 className="text-[10px] font-bold tracking-[0.16em] text-sand uppercase">
                  Stay
                </h3>
                <dl className="mt-3 grid grid-cols-2 gap-4 text-sm">
                  <Detail label="Check-in">
                    {formatDateOnly(booking.check_in)}
                  </Detail>
                  <Detail label="Check-out">
                    {formatDateOnly(booking.check_out)}
                  </Detail>
                  <Detail label="Nights">
                    {typeof booking.total_nights === "number"
                      ? booking.total_nights
                      : "—"}
                  </Detail>
                  <Detail label="Guests">
                    {typeof booking.guests === "number"
                      ? booking.guests
                      : "—"}
                  </Detail>
                </dl>
              </section>

              <section>
                <h3 className="text-[10px] font-bold tracking-[0.16em] text-sand uppercase">
                  Guest contact
                </h3>
                <div className="mt-3 space-y-2 text-sm text-earth">
                  {booking.guest_email ? (
                    <a
                      href={`mailto:${booking.guest_email}`}
                      className="flex items-center gap-2 font-semibold underline-offset-4 hover:text-ink hover:underline"
                    >
                      <Mail className="size-4 shrink-0" aria-hidden="true" />
                      <span className="truncate">{booking.guest_email}</span>
                    </a>
                  ) : (
                    <p className="flex items-center gap-2 text-sand">
                      <Mail className="size-4" aria-hidden="true" />
                      Email not provided
                    </p>
                  )}
                  {booking.guest_phone ? (
                    <a
                      href={`tel:${booking.guest_phone}`}
                      className="flex items-center gap-2 font-semibold underline-offset-4 hover:text-ink hover:underline"
                    >
                      <Phone className="size-4 shrink-0" aria-hidden="true" />
                      {booking.guest_phone}
                    </a>
                  ) : (
                    <p className="flex items-center gap-2 text-sand">
                      <Phone className="size-4" aria-hidden="true" />
                      Phone not provided
                    </p>
                  )}
                </div>
                {booking.guest_message ? (
                  <blockquote className="mt-4 rounded-2xl border border-clay bg-linen/70 px-4 py-3 text-sm text-earth">
                    <MessageSquare
                      className="mb-1 size-4 text-sand"
                      aria-hidden="true"
                    />
                    {booking.guest_message}
                  </blockquote>
                ) : (
                  <p className="mt-4 text-xs text-sand">
                    The guest did not include a message.
                  </p>
                )}
              </section>

              <section>
                <h3 className="text-[10px] font-bold tracking-[0.16em] text-sand uppercase">
                  Price at booking
                </h3>
                <dl className="mt-3 grid grid-cols-2 gap-4 text-sm">
                  <Detail label="Per night">
                    {formatAmount(booking.price_per_night)}
                  </Detail>
                  <Detail label="Total">
                    {formatAmount(booking.total_amount)}
                  </Detail>
                  <Detail label="Currency">{booking.currency || "INR"}</Detail>
                  <Detail label="Payment">
                    {PAYMENT_STATUS[booking.payment_status]?.label ||
                      booking.payment_status ||
                      "—"}
                  </Detail>
                </dl>
                <p className="mt-2 text-[11px] text-sand">
                  This is the snapshot saved when the request was created. Later
                  listing price changes do not affect it.
                </p>
              </section>

              <section>
                <h3 className="text-[10px] font-bold tracking-[0.16em] text-sand uppercase">
                  Timeline
                </h3>
                <dl className="mt-3 grid gap-3 text-sm">
                  <Detail label="Requested">
                    {formatTimestamp(booking.created_at)}
                  </Detail>
                  {booking.responded_at && (
                    <Detail label="Responded">
                      {formatTimestamp(booking.responded_at)}
                    </Detail>
                  )}
                </dl>
              </section>

              {(booking.status === "pending" ||
                booking.status === "confirmed") && (
                <section className="border-t border-clay pt-5">
                  <h3 className="text-[10px] font-bold tracking-[0.16em] text-sand uppercase">
                    {booking.status === "pending"
                      ? "Respond to this request"
                      : "Manage this booking"}
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-sand">
                    {booking.status === "pending"
                      ? "Accepting confirms these nights and automatically rejects overlapping pending requests. Rejecting leaves the dates available."
                      : "Cancelling releases these dates so other guests can book them. EazyInvites does not process payments or refunds."}
                  </p>
                  <div className="mt-3">
                    <BookingActions
                      booking={booking}
                      action={action}
                      disabled={actionsDisabled}
                      onAccept={onAccept}
                      onReject={onReject}
                      onCancel={onCancel}
                    />
                  </div>
                </section>
              )}
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}

function BlockForm({
  range,
  reason,
  note,
  onReasonChange,
  onNoteChange,
  onSubmit,
  onClear,
  submitting,
  error,
  conflicts,
}) {
  const nights = range ? nightsBetween(range.start, range.end) : 0;

  return (
    <section className="rounded-3xl border border-clay bg-white/70 p-5">
      <div className="flex items-center gap-2">
        <CalendarRange className="size-4 text-earth" aria-hidden="true" />
        <h2 className="font-display text-lg font-bold text-ink">Block dates</h2>
      </div>

      {error && (
        <div
          role="alert"
          className="mt-3 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700"
        >
          <p>{error}</p>
          {conflicts.length > 0 && (
            <ul className="mt-1.5 list-disc space-y-0.5 pl-4">
              {conflicts.map((conflict, index) => (
                <li key={`${conflict.start_date}-${conflict.end_date}-${index}`}>
                  {formatDateOnly(conflict.start_date)} →{" "}
                  {formatDateOnly(conflict.end_date)} (
                  {conflict.status === "blocked"
                    ? "manual block"
                    : "confirmed booking"}
                  )
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {!range ? (
        <p className="mt-3 text-sm leading-relaxed text-sand">
          Select an available check-in and check-out range on the calendar.
          Confirmed bookings and existing blocks cannot be included, and the
          checkout day stays available for the next guest.
        </p>
      ) : (
        <form onSubmit={onSubmit} className="mt-3 space-y-4">
          <div className="rounded-2xl border border-clay bg-linen px-4 py-3">
            <p className="text-[10px] font-bold tracking-[0.14em] text-sand uppercase">
              Selected range
            </p>
            <p className="mt-1 text-sm font-semibold text-ink">
              {formatDate(range.start)} → {formatDate(range.end)}
            </p>
            <p className="mt-0.5 text-xs text-sand">
              {formatNights(nights)} · checkout day remains available
            </p>
          </div>

          <label className="block">
            <span className="text-[10px] font-bold tracking-[0.14em] text-sand uppercase">
              Reason
            </span>
            <select
              value={reason}
              onChange={(event) => onReasonChange(event.target.value)}
              className="mt-1 w-full rounded-xl border border-clay bg-linen px-3 py-2.5 text-sm text-ink outline-none transition focus:border-earth"
            >
              {BLOCK_REASONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="text-[10px] font-bold tracking-[0.14em] text-sand uppercase">
              Note (optional)
            </span>
            <textarea
              value={note}
              onChange={(event) => onNoteChange(event.target.value)}
              maxLength={1000}
              rows={3}
              placeholder="Bathroom renovation, family visit, another platform…"
              className="mt-1 w-full resize-y rounded-xl border border-clay bg-linen px-3 py-2.5 text-sm text-ink outline-none transition focus:border-earth"
            />
            <span className="mt-1 block text-right text-[10px] text-sand">
              {note.length}/1000
            </span>
          </label>

          <div className="flex flex-wrap gap-2">
            <button
              type="submit"
              disabled={submitting}
              className="flex-1 rounded-full bg-earth px-4 py-2.5 text-sm font-semibold text-linen transition hover:bg-ink disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? "Blocking…" : "Block these dates"}
            </button>
            <button
              type="button"
              onClick={onClear}
              disabled={submitting}
              className="rounded-full border border-clay px-4 py-2.5 text-sm font-semibold text-earth transition hover:border-sand disabled:opacity-60"
            >
              Clear
            </button>
          </div>
        </form>
      )}
    </section>
  );
}

function BlockedDatesList({
  blocks,
  focusedBlockId,
  onShow,
  onRemove,
  deletingId,
}) {
  return (
    <section className="rounded-3xl border border-clay bg-white/70 p-5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-display text-lg font-bold text-ink">
          Manual blocks
        </h2>
        <span className="rounded-full bg-clay px-2.5 py-0.5 text-[11px] font-semibold text-earth">
          {blocks.length}
        </span>
      </div>

      {blocks.length === 0 ? (
        <p className="mt-3 text-sm leading-relaxed text-sand">
          No manual blocks yet. Select dates on the calendar to close them for
          guests without changing any booking.
        </p>
      ) : (
        <ul className="mt-3 space-y-3">
          {blocks.map((block) => {
            const start = parseDateOnly(block.start_date);
            const end = parseDateOnly(block.end_date);
            const nights = start && end ? nightsBetween(start, end) : null;
            const focused = focusedBlockId === block.id;

            return (
              <li
                key={block.id}
                className={`rounded-2xl border p-3 transition ${
                  focused
                    ? "border-earth bg-linen"
                    : "border-clay bg-linen/60"
                }`}
              >
                <p className="text-sm font-semibold text-ink">
                  {formatDateOnly(block.start_date)} →{" "}
                  {formatDateOnly(block.end_date)}
                </p>
                <p className="mt-0.5 text-xs text-sand">
                  {REASON_LABELS[block.reason] || block.reason}
                  {nights !== null ? ` · ${formatNights(nights)}` : ""}
                </p>
                {block.note && (
                  <p className="mt-1 text-xs text-earth">{block.note}</p>
                )}
                <p className="mt-1 text-[10px] tracking-[0.12em] text-sand uppercase">
                  Added {formatTimestamp(block.created_at)}
                </p>
                <div className="mt-2 flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => onShow(block)}
                    className="rounded-full border border-clay px-3 py-1.5 text-[11px] font-semibold text-earth transition hover:border-sand"
                  >
                    Show on calendar
                  </button>
                  <button
                    type="button"
                    onClick={() => onRemove(block)}
                    disabled={deletingId === block.id}
                    className="inline-flex items-center gap-1 rounded-full border border-red-200 px-3 py-1.5 text-[11px] font-semibold text-red-700 transition hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    <Trash2 className="size-3" aria-hidden="true" />
                    {deletingId === block.id ? "Removing…" : "Remove"}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

export default function HostDashboardPage() {
  const { user, status: authStatus } = useAuth();

  const [listingsState, setListingsState] = useState({
    status: "loading",
    data: [],
    error: "",
    errorStatus: null,
  });
  const [listingsReload, setListingsReload] = useState(0);
  const [selectedId, setSelectedId] = useState(null);

  const [property, setProperty] = useState({
    status: "idle",
    bookings: [],
    blocks: [],
    error: "",
    errorStatus: null,
  });
  const loadToken = useRef(0);
  // Tracks the property currently shown so a slow refresh for a previously
  // selected property can never overwrite the new property's data.
  const selectedIdRef = useRef(selectedId);
  selectedIdRef.current = selectedId;

  const [section, setSection] = useState("calendar");
  const [filter, setFilter] = useState("all");
  const [calendarMonth, setCalendarMonth] = useState(() =>
    startOfMonth(new Date()),
  );
  const [selectedRange, setSelectedRange] = useState(null);
  const [focusedBlockId, setFocusedBlockId] = useState(null);

  const [blockReason, setBlockReason] = useState("maintenance");
  const [blockNote, setBlockNote] = useState("");
  const [blockSubmitting, setBlockSubmitting] = useState(false);
  const [blockError, setBlockError] = useState("");
  const [blockConflicts, setBlockConflicts] = useState([]);

  const [selectedBooking, setSelectedBooking] = useState(null);
  const [blockToDelete, setBlockToDelete] = useState(null);
  const [deletingBlockId, setDeletingBlockId] = useState(null);
  const [actionError, setActionError] = useState("");
  const [actionErrorStatus, setActionErrorStatus] = useState(null);
  const [actionErrorBookingId, setActionErrorBookingId] = useState(null);
  const [notice, setNotice] = useState("");
  const [bookingAction, setBookingAction] = useState(null);
  const [bookingToCancel, setBookingToCancel] = useState(null);

  const today = useMemo(() => startOfDay(new Date()), []);

  useEffect(() => {
    if (!user) {
      return undefined;
    }

    let active = true;
    setListingsState((current) => ({
      ...current,
      status: "loading",
      error: "",
      errorStatus: null,
    }));

    getHostListings()
      .then((data) => {
        if (!active) return;
        const list = Array.isArray(data) ? data : [];
        setListingsState({
          status: "ready",
          data: list,
          error: "",
          errorStatus: null,
        });
        setSelectedId((current) => {
          if (current && list.some((item) => item.id === current)) {
            return current;
          }
          return list[0]?.id ?? null;
        });
      })
      .catch((error) => {
        if (!active) return;
        setListingsState({
          status: "error",
          data: [],
          error: describeError(error, "We couldn't load your properties."),
          errorStatus: error.status ?? null,
        });
      });

    return () => {
      active = false;
    };
  }, [user, listingsReload]);

  const loadProperty = useCallback(async (id, { silent = false } = {}) => {
    if (selectedIdRef.current !== id) {
      return null;
    }

    const token = loadToken.current + 1;
    loadToken.current = token;

    if (!silent) {
      setProperty({
        status: "loading",
        bookings: [],
        blocks: [],
        error: "",
        errorStatus: null,
      });
    }

    try {
      const [bookings, blocks] = await Promise.all([
        getHostBookings(id, { limit: BOOKING_LIMIT }),
        getHostBlockedDates(id),
      ]);
      if (loadToken.current !== token || selectedIdRef.current !== id) {
        return null;
      }
      const data = {
        bookings: Array.isArray(bookings) ? bookings : [],
        blocks: Array.isArray(blocks) ? blocks : [],
      };
      setProperty({
        status: "ready",
        ...data,
        error: "",
        errorStatus: null,
      });
      return data;
    } catch (error) {
      if (loadToken.current !== token || selectedIdRef.current !== id) {
        return null;
      }
      setProperty((current) => ({
        status: "error",
        bookings: silent ? current.bookings : [],
        blocks: silent ? current.blocks : [],
        error: describeError(
          error,
          "We couldn't load this property's availability.",
        ),
        errorStatus: error.status ?? null,
      }));
      return null;
    }
  }, []);

  useEffect(() => {
    if (!selectedId) {
      setProperty({
        status: "idle",
        bookings: [],
        blocks: [],
        error: "",
        errorStatus: null,
      });
      return;
    }
    loadProperty(selectedId);
  }, [selectedId, loadProperty]);

  // A different property must never inherit the previous one's selected dates,
  // focused block, open booking details or action errors.
  useEffect(() => {
    setSelectedRange(null);
    setFocusedBlockId(null);
    setBlockReason("maintenance");
    setBlockNote("");
    setBlockError("");
    setBlockConflicts([]);
    setSelectedBooking(null);
    setBlockToDelete(null);
    setDeletingBlockId(null);
    setActionError("");
    setActionErrorStatus(null);
    setActionErrorBookingId(null);
    setBookingAction(null);
    setBookingToCancel(null);
    setNotice("");
  }, [selectedId]);

  useEffect(() => {
    if (!notice) {
      return undefined;
    }
    const timer = setTimeout(() => setNotice(""), 6000);
    return () => clearTimeout(timer);
  }, [notice]);

  const listings = listingsState.data;
  const selectedListing =
    listings.find((listing) => listing.id === selectedId) || null;
  const bookings = property.bookings;
  const blocks = property.blocks;
  const hasData = bookings.length > 0 || blocks.length > 0;
  const propertyLoading =
    property.status === "loading" || property.status === "idle";
  const showPropertyErrorPanel = property.status === "error" && !hasData;
  const showStaleBanner = property.status === "error" && hasData;
  const propertyLoaded = property.status === "ready" || hasData;

  const pendingBookings = useMemo(
    () => bookings.filter((booking) => booking.status === "pending"),
    [bookings],
  );
  const confirmedBookings = useMemo(
    () => bookings.filter((booking) => booking.status === "confirmed"),
    [bookings],
  );

  const filterCounts = useMemo(
    () => ({
      all: bookings.length,
      pending: bookings.filter((booking) => booking.status === "pending")
        .length,
      confirmed: bookings.filter((booking) => booking.status === "confirmed")
        .length,
      closed: bookings.filter(
        (booking) =>
          booking.status === "rejected" || booking.status === "cancelled",
      ).length,
    }),
    [bookings],
  );

  const activeFilter =
    FILTERS.find((entry) => entry.id === filter) || FILTERS[0];
  const visibleBookings = useMemo(
    () => bookings.filter(activeFilter.matches),
    [bookings, activeFilter],
  );

  // Only confirmed stays and manual blocks occupy nights. Pending requests are
  // shown so the host can plan, but they stay selectable. Rejected and
  // cancelled bookings never reach the calendar.
  const calendarRanges = useMemo(() => {
    const ranges = [];
    for (const booking of bookings) {
      if (booking.status === "confirmed") {
        ranges.push({
          start_date: booking.check_in,
          end_date: booking.check_out,
          status: "confirmed",
        });
      } else if (booking.status === "pending") {
        ranges.push({
          start_date: booking.check_in,
          end_date: booking.check_out,
          status: "pending",
        });
      }
    }
    for (const block of blocks) {
      ranges.push({
        start_date: block.start_date,
        end_date: block.end_date,
        status: "blocked",
      });
    }
    return ranges;
  }, [bookings, blocks]);

  const blockingRanges = useMemo(
    () =>
      calendarRanges.filter(
        (range) => range.status === "confirmed" || range.status === "blocked",
      ),
    [calendarRanges],
  );

  const getDateStatus = useCallback(
    (date) => getHostDateStatus(date, calendarRanges),
    [calendarRanges],
  );

  const blockIdAt = useCallback(
    (date) => {
      const key = toDateOnly(date);
      if (!key) return null;
      const match = blocks.find(
        (block) => block.start_date <= key && key < block.end_date,
      );
      return match?.id ?? null;
    },
    [blocks],
  );

  const getDateClassName = useCallback(
    (date, status) => {
      const classes = [];
      if (status === "confirmed") classes.push("bg-earth/10");
      if (status === "blocked") classes.push("bg-red-50");
      if (status === "pending") {
        classes.push("bg-amber-50 ring-1 ring-inset ring-amber-200");
      }
      if (focusedBlockId && blockIdAt(date) === focusedBlockId) {
        classes.push("ring-2 ring-inset ring-earth/60");
      }
      return classes.join(" ") || undefined;
    },
    [blockIdAt, focusedBlockId],
  );

  const selectedNights = selectedRange
    ? nightsBetween(selectedRange.start, selectedRange.end)
    : 0;
  const selectedConflict = selectedRange
    ? rangeHasUnavailableNights(
        selectedRange.start,
        selectedRange.end,
        blockingRanges,
      )
    : false;

  function handlePropertyChange(event) {
    const next = event.target.value;
    if (!next || next === selectedId) return;
    setSelectedId(next);
    setProperty({
      status: "loading",
      bookings: [],
      blocks: [],
      error: "",
      errorStatus: null,
    });
  }

  function handleRangeChange(next) {
    setSelectedRange(next);
    setBlockError("");
    setBlockConflicts([]);
  }

  function clearSelectedRange() {
    setSelectedRange(null);
    setBlockError("");
    setBlockConflicts([]);
  }

  async function handleCreateBlock(event) {
    event.preventDefault();
    if (!selectedId || !selectedRange || blockSubmitting) return;

    if (selectedNights < 1) {
      setBlockError("Choose a check-out date after the check-in date.");
      return;
    }
    if (selectedConflict) {
      setBlockError(
        "Confirmed bookings or existing blocks overlap this range. Choose different dates.",
      );
      return;
    }

    setBlockSubmitting(true);
    setBlockError("");
    setBlockConflicts([]);

    try {
      await createHostBlockedDate(selectedId, {
        start_date: toDateOnly(selectedRange.start),
        end_date: toDateOnly(selectedRange.end),
        reason: blockReason,
        note: blockNote.trim() || undefined,
      });
      setSelectedRange(null);
      setBlockNote("");
      setBlockReason("maintenance");
      setNotice("Dates blocked. Guest availability has been updated.");
      await loadProperty(selectedId, { silent: true });
    } catch (error) {
      if (error.status === 409) {
        setBlockError(error.message || "Those dates cannot be blocked.");
        setBlockConflicts(
          Array.isArray(error.conflicts) ? error.conflicts : [],
        );
        setSelectedRange(null);
        await loadProperty(selectedId, { silent: true });
      } else if (error.status === 404) {
        setBlockError(
          "This property is no longer available. Refresh your properties.",
        );
        await loadProperty(selectedId, { silent: true });
      } else {
        setBlockError(describeError(error, "We couldn't block those dates."));
      }
    } finally {
      setBlockSubmitting(false);
    }
  }

  async function handleDeleteBlock(block) {
    if (!block || !selectedId) return;

    setDeletingBlockId(block.id);
    setActionError("");

    try {
      await deleteHostBlockedDate(selectedId, block.id);
      setNotice("Block removed. Those nights are available again.");
      setBlockError("");
      setBlockConflicts([]);
      if (focusedBlockId === block.id) setFocusedBlockId(null);
      await loadProperty(selectedId, { silent: true });
    } catch (error) {
      if (error.status === 404) {
        setActionError(
          "This block no longer exists. The list has been refreshed.",
        );
        await loadProperty(selectedId, { silent: true });
      } else {
        setActionError(
          describeError(error, "We couldn't remove that block."),
        );
      }
    } finally {
      setDeletingBlockId(null);
      setBlockToDelete(null);
    }
  }

  async function handleBookingLifecycle(booking, type) {
    if (!selectedId || !booking || bookingAction) return;

    const id = selectedId;
    setBookingAction({ id: booking.id, type });
    setActionError("");
    setActionErrorStatus(null);
    setActionErrorBookingId(null);
    setNotice("");

    try {
      if (type === "accept") {
        await acceptHostBooking(id, booking.id);
      } else if (type === "reject") {
        await rejectHostBooking(id, booking.id);
      } else {
        await cancelHostBooking(id, booking.id);
      }

      // Refetch so statistics, the calendar and any bookings the backend
      // changed (for example auto-rejected overlaps) stay in sync.
      if (selectedIdRef.current !== id) return;
      const data = await loadProperty(id, { silent: true });
      if (selectedIdRef.current !== id) return;

      setNotice(
        type === "accept"
          ? "Booking accepted. Those nights are now blocked, and any overlapping pending requests were rejected."
          : type === "reject"
            ? "Booking request rejected. Those dates remain available."
            : "Booking cancelled. Those dates are available again.",
      );

      if (selectedBooking && selectedBooking.id === booking.id) {
        const fresh = data?.bookings.find((entry) => entry.id === booking.id);
        if (fresh) setSelectedBooking(fresh);
      }
    } catch (error) {
      if (selectedIdRef.current !== id) return;
      setActionError(describeBookingActionError(error));
      setActionErrorStatus(error.status ?? null);
      setActionErrorBookingId(booking.id);

      // The booking or listing may have changed elsewhere; pull the latest
      // state so the UI stops showing a stale action.
      if (error.status === 404 || error.status === 409) {
        const data = await loadProperty(id, { silent: true });
        if (selectedIdRef.current !== id) return;
        if (selectedBooking && selectedBooking.id === booking.id) {
          const fresh = data?.bookings.find(
            (entry) => entry.id === booking.id,
          );
          if (fresh) setSelectedBooking(fresh);
        }
      }
    } finally {
      setBookingAction(null);
      setBookingToCancel(null);
    }
  }

  function showBlockOnCalendar(block) {
    const start = parseDateOnly(block.start_date);
    if (start) {
      setCalendarMonth(startOfMonth(start));
    }
    setFocusedBlockId(block.id);
    setSection("calendar");
  }

  if (authStatus === "loading") {
    return (
      <p className="mx-auto max-w-md px-4 py-24 text-center text-sm text-sand">
        Checking your session…
      </p>
    );
  }

  if (!user) {
    return <Navigate to="/login?next=%2Fhost%2Fdashboard" replace />;
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[10px] font-bold tracking-[0.2em] text-sand uppercase">
            Hosting
          </p>
          <h1 className="mt-1 font-display text-3xl font-bold text-ink sm:text-4xl">
            Host dashboard
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-sand">
            Review booking requests and manage the availability of the stays you
            own.
          </p>
        </div>
        <Link
          to="/my-listings"
          className="rounded-full border border-clay px-5 py-3 text-sm font-semibold text-earth transition hover:border-sand"
        >
          My listings
        </Link>
      </div>

      {notice && (
        <div
          role="status"
          className="mt-4 flex items-start justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"
        >
          <span className="flex items-start gap-2">
            <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {notice}
          </span>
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
                to="/login?next=%2Fhost%2Fdashboard"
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
              setActionErrorBookingId(null);
            }}
            aria-label="Dismiss error"
            className="rounded-full p-1 transition hover:bg-red-100"
          >
            <X className="size-3.5" aria-hidden="true" />
          </button>
        </div>
      )}

      {listingsState.status === "loading" && <ListingsSkeleton />}

      {listingsState.status === "error" && (
        <div className="mt-8 rounded-3xl border border-clay bg-white/60 px-6 py-14 text-center">
          <p className="font-display text-xl font-semibold text-ink">
            We couldn't load your properties
          </p>
          <p className="mx-auto mt-2 max-w-md text-sm text-sand">
            {listingsState.error}
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <button
              type="button"
              onClick={() => setListingsReload((key) => key + 1)}
              className="rounded-full bg-earth px-6 py-3 text-sm font-semibold text-linen transition hover:bg-ink"
            >
              Try again
            </button>
            {listingsState.errorStatus === 401 && (
              <Link
                to="/login?next=%2Fhost%2Fdashboard"
                className="rounded-full border border-clay px-6 py-3 text-sm font-semibold text-earth transition hover:border-sand"
              >
                Sign in again
              </Link>
            )}
          </div>
        </div>
      )}

      {listingsState.status === "ready" && listings.length === 0 && (
        <div className="mt-8 rounded-3xl border border-clay bg-white/60 px-6 py-14 text-center">
          <CalendarRange
            className="mx-auto size-8 text-sand"
            aria-hidden="true"
          />
          <p className="mt-4 font-display text-xl font-semibold text-ink">
            You don't have any properties yet.
          </p>
          <p className="mx-auto mt-2 max-w-md text-sm text-sand">
            Create a property first, then come back here to manage its
            availability and review booking requests.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Link
              to="/listings/new"
              className="rounded-full bg-earth px-6 py-3 text-sm font-semibold text-linen transition hover:bg-ink"
            >
              Create a listing
            </Link>
            <Link
              to="/my-listings"
              className="rounded-full border border-clay px-6 py-3 text-sm font-semibold text-earth transition hover:border-sand"
            >
              My listings
            </Link>
          </div>
        </div>
      )}

      {listingsState.status === "ready" && selectedListing && (
        <>
          <section className="mt-8 rounded-3xl border border-clay bg-white/70 p-5">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex min-w-0 items-center gap-4">
                <div className="h-16 w-20 shrink-0 overflow-hidden rounded-2xl bg-clay sm:h-20 sm:w-28">
                  <ListingImage
                    src={selectedListing.image_url}
                    alt={selectedListing.title || "Property"}
                    className="h-full w-full object-cover"
                  />
                </div>
                <div className="min-w-0">
                  <p className="text-[10px] font-bold tracking-[0.16em] text-sand uppercase">
                    Selected property
                  </p>
                  <h2 className="mt-0.5 truncate font-display text-xl font-bold text-ink">
                    {selectedListing.title || "Untitled stay"}
                  </h2>
                  <p className="truncate text-xs text-sand">
                    {[selectedListing.location, selectedListing.country]
                      .filter(Boolean)
                      .join(", ") || "Location unavailable"}
                  </p>
                  <p className="mt-1 text-sm font-semibold text-earth">
                    {formatPrice(selectedListing.price)}
                  </p>
                </div>
              </div>

              {listings.length > 1 && (
                <label className="block w-full sm:w-72">
                  <span className="text-[10px] font-bold tracking-[0.14em] text-sand uppercase">
                    Switch property
                  </span>
                  <select
                    value={selectedId ?? ""}
                    onChange={handlePropertyChange}
                    className="mt-1 w-full rounded-xl border border-clay bg-linen px-3 py-2.5 text-sm text-ink outline-none transition focus:border-earth"
                  >
                    {listings.map((listing) => (
                      <option key={listing.id} value={listing.id}>
                        {listing.title || "Untitled stay"}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
          </section>

          {propertyLoading && <PropertySkeleton />}

          {showPropertyErrorPanel && (
            <div
              role="alert"
              className="mt-6 rounded-3xl border border-red-200 bg-red-50 px-6 py-12 text-center"
            >
              <p className="font-display text-xl font-semibold text-ink">
                We couldn't load this property
              </p>
              <p className="mx-auto mt-2 max-w-md text-sm text-red-700">
                {property.error}
              </p>
              <div className="mt-6 flex flex-wrap justify-center gap-3">
                <button
                  type="button"
                  onClick={() => loadProperty(selectedId)}
                  className="inline-flex items-center gap-2 rounded-full bg-earth px-6 py-3 text-sm font-semibold text-linen transition hover:bg-ink"
                >
                  <RefreshCw className="size-4" aria-hidden="true" />
                  Try again
                </button>
                {property.errorStatus === 404 && (
                  <button
                    type="button"
                    onClick={() => setListingsReload((key) => key + 1)}
                    className="rounded-full border border-clay px-6 py-3 text-sm font-semibold text-earth transition hover:border-sand"
                  >
                    Refresh properties
                  </button>
                )}
                {property.errorStatus === 401 && (
                  <Link
                    to="/login?next=%2Fhost%2Fdashboard"
                    className="rounded-full border border-clay px-6 py-3 text-sm font-semibold text-earth transition hover:border-sand"
                  >
                    Sign in again
                  </Link>
                )}
              </div>
            </div>
          )}

          {propertyLoaded && (
            <>
              {showStaleBanner && (
                <div
                  role="alert"
                  className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900"
                >
                  <span>{property.error}</span>
                  <button
                    type="button"
                    onClick={() => loadProperty(selectedId)}
                    className="rounded-full border border-amber-300 px-4 py-1.5 text-xs font-semibold transition hover:bg-amber-100"
                  >
                    Refresh
                  </button>
                </div>
              )}

              <div className="mt-6 grid gap-4 sm:grid-cols-3">
                <MetricCard
                  icon={Clock3}
                  label="Pending requests"
                  value={pendingBookings.length}
                  hint="Awaiting your review"
                  tone="amber"
                />
                <MetricCard
                  icon={CheckCircle2}
                  label="Confirmed bookings"
                  value={confirmedBookings.length}
                  hint="Occupied nights on the calendar"
                  tone="emerald"
                />
                <MetricCard
                  icon={CalendarRange}
                  label="Manual blocks"
                  value={blocks.length}
                  hint="Host-blocked ranges"
                  tone="red"
                />
              </div>
              <p className="mt-2 text-xs text-sand">
                Metrics are for {selectedListing.title || "this property"} only.
                Payment and revenue reporting are not part of this phase.
              </p>

              <div className="mt-8 flex flex-wrap items-center justify-between gap-3">
                <div
                  role="tablist"
                  aria-label="Host dashboard sections"
                  className="inline-flex rounded-full border border-clay bg-white/70 p-1"
                >
                  <button
                    type="button"
                    role="tab"
                    aria-selected={section === "calendar"}
                    onClick={() => setSection("calendar")}
                    className={`inline-flex items-center gap-2 rounded-full px-4 py-2 text-sm font-semibold transition ${
                      section === "calendar"
                        ? "bg-earth text-linen"
                        : "text-earth hover:bg-clay/60"
                    }`}
                  >
                    <CalendarDays className="size-4" aria-hidden="true" />
                    Calendar
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={section === "bookings"}
                    onClick={() => setSection("bookings")}
                    className={`inline-flex items-center gap-2 rounded-full px-4 py-2 text-sm font-semibold transition ${
                      section === "bookings"
                        ? "bg-earth text-linen"
                        : "text-earth hover:bg-clay/60"
                    }`}
                  >
                    <Users className="size-4" aria-hidden="true" />
                    Bookings
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] ${
                        section === "bookings"
                          ? "bg-linen/20 text-linen"
                          : "bg-clay text-earth"
                      }`}
                    >
                      {bookings.length}
                    </span>
                  </button>
                </div>

                {property.status === "loading" && (
                  <span className="text-xs text-sand">
                    Refreshing property data…
                  </span>
                )}
              </div>

              {section === "calendar" ? (
                <div
                  role="tabpanel"
                  aria-label="Availability calendar"
                  className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_22rem] xl:items-start"
                >
                  <div className="min-w-0 rounded-3xl border border-clay bg-white/60 p-3 sm:p-5">
                    <div className="flex flex-wrap items-end justify-between gap-2 px-1">
                      <div>
                        <h2 className="font-display text-xl font-bold text-ink">
                          Availability calendar
                        </h2>
                        <p className="mt-1 text-xs text-sand">
                          Confirmed bookings and manual blocks cannot be
                          selected. Pending requests stay selectable.
                        </p>
                      </div>
                      <Link
                        to={`/listings/${selectedListing.id}`}
                        className="text-xs font-semibold text-earth underline-offset-4 transition hover:text-ink hover:underline"
                      >
                        View public page
                      </Link>
                    </div>

                    <AvailabilityCalendar
                      className="mx-auto mt-4"
                      value={selectedRange}
                      onValueChange={handleRangeChange}
                      month={calendarMonth}
                      onMonthChange={setCalendarMonth}
                      minDate={today}
                      title="Host availability"
                      startLabel="Block from"
                      endLabel="Block until"
                      getDateStatus={getDateStatus}
                      getDateClassName={getDateClassName}
                    />

                    <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 px-1 text-[11px] text-sand">
                      <span className="inline-flex items-center gap-1.5">
                        <span className="size-2 rounded-full bg-earth" />
                        Confirmed booking
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="size-2 rounded-full bg-sand" />
                        Pending request
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="size-2 rounded-full bg-red-500" />
                        Manual block
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="size-2 rounded-full border border-clay bg-white" />
                        Available
                      </span>
                      <span className="w-full text-[10px] tracking-[0.12em] uppercase">
                        Checkout dates stay available for the next check-in.
                      </span>
                    </div>
                  </div>

                  <aside className="space-y-6">
                    <BlockForm
                      range={selectedRange}
                      reason={blockReason}
                      note={blockNote}
                      onReasonChange={setBlockReason}
                      onNoteChange={setBlockNote}
                      onSubmit={handleCreateBlock}
                      onClear={clearSelectedRange}
                      submitting={blockSubmitting}
                      error={blockError}
                      conflicts={blockConflicts}
                    />
                    <BlockedDatesList
                      blocks={blocks}
                      focusedBlockId={focusedBlockId}
                      onShow={showBlockOnCalendar}
                      onRemove={setBlockToDelete}
                      deletingId={deletingBlockId}
                    />
                  </aside>
                </div>
              ) : (
                <div role="tabpanel" aria-label="Bookings" className="mt-6">
                  <div className="flex flex-wrap items-center gap-2">
                    {FILTERS.map((entry) => (
                      <button
                        key={entry.id}
                        type="button"
                        onClick={() => setFilter(entry.id)}
                        aria-pressed={filter === entry.id}
                        className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-2 text-xs font-semibold transition ${
                          filter === entry.id
                            ? "border-earth bg-earth text-linen"
                            : "border-clay bg-white/70 text-earth hover:border-sand"
                        }`}
                      >
                        {entry.label}
                        <span
                          className={`rounded-full px-1.5 py-0.5 text-[10px] ${
                            filter === entry.id
                              ? "bg-linen/20 text-linen"
                              : "bg-clay text-earth"
                          }`}
                        >
                          {filterCounts[entry.id]}
                        </span>
                      </button>
                    ))}
                  </div>

                  <p className="mt-2 text-xs text-sand">
                    Guest contact details are visible only to you as the
                    property owner. Payment status is shown separately from the
                    booking status.
                  </p>

                  {bookings.length >= BOOKING_LIMIT && (
                    <p className="mt-2 text-xs text-sand">
                      Showing the {BOOKING_LIMIT} most recent bookings.
                    </p>
                  )}

                  {visibleBookings.length === 0 ? (
                    <div className="mt-5 rounded-3xl border border-clay bg-white/60 px-6 py-12 text-center">
                      <p className="font-display text-lg font-semibold text-ink">
                        {EMPTY_COPY[filter]?.title || EMPTY_COPY.all.title}
                      </p>
                      <p className="mx-auto mt-2 max-w-md text-sm text-sand">
                        {EMPTY_COPY[filter]?.body || EMPTY_COPY.all.body}
                      </p>
                    </div>
                  ) : (
                    <div className="mt-5 space-y-4">
                      {visibleBookings.map((booking) => (
                        <BookingCard
                          key={booking.id}
                          booking={booking}
                          onOpen={setSelectedBooking}
                          onAccept={(entry) =>
                            handleBookingLifecycle(entry, "accept")
                          }
                          onReject={(entry) =>
                            handleBookingLifecycle(entry, "reject")
                          }
                          onCancel={setBookingToCancel}
                          action={
                            bookingAction?.id === booking.id
                              ? bookingAction.type
                              : null
                          }
                          actionsDisabled={Boolean(bookingAction)}
                        />
                      ))}
                    </div>
                  )}

                  <p className="mt-6 rounded-2xl border border-dashed border-clay bg-white/40 px-4 py-3 text-xs text-sand">
                    Accepting a request confirms those nights and automatically
                    rejects overlapping pending requests. Rejecting or
                    cancelling leaves the dates available again. Payment status
                    is tracked separately and is never changed by these
                    actions.
                  </p>
                </div>
              )}
            </>
          )}
        </>
      )}

      <BookingDetailsSheet
        booking={selectedBooking}
        onOpenChange={(open) => {
          if (!open) setSelectedBooking(null);
        }}
        onAccept={(entry) => handleBookingLifecycle(entry, "accept")}
        onReject={(entry) => handleBookingLifecycle(entry, "reject")}
        onCancel={setBookingToCancel}
        action={
          selectedBooking && bookingAction?.id === selectedBooking.id
            ? bookingAction.type
            : null
        }
        actionsDisabled={Boolean(bookingAction)}
        actionError={
          selectedBooking && actionErrorBookingId === selectedBooking.id
            ? actionError
            : ""
        }
        actionErrorStatus={
          selectedBooking && actionErrorBookingId === selectedBooking.id
            ? actionErrorStatus
            : null
        }
      />

      <AlertDialog
        open={Boolean(blockToDelete)}
        onOpenChange={(open) => {
          if (!open && !deletingBlockId) setBlockToDelete(null);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Remove this manual block?</AlertDialogTitle>
            <AlertDialogDescription>
              {blockToDelete
                ? `${formatDateOnly(blockToDelete.start_date)} → ${formatDateOnly(
                    blockToDelete.end_date,
                  )} will become bookable again. Confirmed bookings are never changed.`
                : ""}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={Boolean(deletingBlockId)}>
              Keep block
            </AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              disabled={Boolean(deletingBlockId)}
              onClick={() => handleDeleteBlock(blockToDelete)}
            >
              {deletingBlockId ? "Removing…" : "Remove block"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog
        open={Boolean(bookingToCancel)}
        onOpenChange={(open) => {
          if (!open && !bookingAction) setBookingToCancel(null);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Cancel this confirmed booking?</AlertDialogTitle>
            <AlertDialogDescription>
              {bookingToCancel
                ? `${bookingToCancel.guest_name || "This guest"}'s stay from ${formatDateOnly(
                    bookingToCancel.check_in,
                  )} to ${formatDateOnly(
                    bookingToCancel.check_out,
                  )} will be cancelled, and those dates will become available to other guests again. EazyInvites does not process payments or refunds. Any payment or refund arrangement must be handled directly between you and the guest.`
                : ""}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={Boolean(bookingAction)}>
              Keep booking
            </AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              disabled={Boolean(bookingAction)}
              onClick={(event) => {
                // Keep the dialog open until the request finishes so the
                // spinner and the failure message stay visible.
                event.preventDefault();
                handleBookingLifecycle(bookingToCancel, "cancel");
              }}
            >
              {bookingAction?.type === "cancel" && (
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              )}
              {bookingAction?.type === "cancel"
                ? "Cancelling…"
                : "Cancel booking"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
