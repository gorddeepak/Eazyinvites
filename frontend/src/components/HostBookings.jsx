import { Link } from "react-router-dom";
import { Loader2, Mail, MessageSquare, Phone } from "lucide-react";
import { bookingToday, toDateOnly } from "../bookingDates";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "./ui/sheet";
import { formatAmount, formatDateOnly, formatTimestamp } from "../format";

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

function Detail({ label, children }) {
  return (
    <div>
      <dt className="text-[10px] font-bold tracking-[0.14em] text-umber uppercase">
        {label}
      </dt>
      <dd className="mt-0.5 font-semibold text-earth">{children}</dd>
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
  const today = toDateOnly(bookingToday());
  if (!pending && booking.check_out <= today) return null;
  const baseClass =
    "inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-semibold transition disabled:cursor-not-allowed disabled:opacity-60";

  return (
    <div className="flex flex-wrap gap-2">
      {pending ? (
        <>
          <button
            type="button"
            onClick={() => onAccept(booking)}
            disabled={disabled || booking.check_in < today}
            title={booking.check_in < today ? "Check-in has passed" : undefined}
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

export function BookingCard({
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
          <p className="text-[10px] font-bold tracking-[0.16em] text-umber uppercase">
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
          <p className="text-[10px] font-bold tracking-[0.14em] text-umber uppercase">
            Total at booking
          </p>
          <p className="mt-0.5 font-display text-xl font-bold text-ink">
            {formatAmount(booking.total_amount)}
          </p>
          <p className="text-[11px] text-umber">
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

export function BookingDetailsSheet({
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
      <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-lg">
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
                <h3 className="text-[10px] font-bold tracking-[0.16em] text-umber uppercase">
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
                    {typeof booking.guests === "number" ? booking.guests : "—"}
                  </Detail>
                </dl>
              </section>

              <section>
                <h3 className="text-[10px] font-bold tracking-[0.16em] text-umber uppercase">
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
                    <p className="flex items-center gap-2 text-umber">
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
                    <p className="flex items-center gap-2 text-umber">
                      <Phone className="size-4" aria-hidden="true" />
                      Phone not provided
                    </p>
                  )}
                </div>
                {booking.guest_message ? (
                  <blockquote className="mt-4 rounded-2xl border border-clay bg-linen/70 px-4 py-3 text-sm text-earth">
                    <MessageSquare
                      className="mb-1 size-4 text-umber"
                      aria-hidden="true"
                    />
                    {booking.guest_message}
                  </blockquote>
                ) : (
                  <p className="mt-4 text-xs text-umber">
                    The guest did not include a message.
                  </p>
                )}
              </section>

              <section>
                <h3 className="text-[10px] font-bold tracking-[0.16em] text-umber uppercase">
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
                <p className="mt-2 text-[11px] text-umber">
                  This is the snapshot saved when the request was created. Later
                  listing price changes do not affect it.
                </p>
              </section>

              <section>
                <h3 className="text-[10px] font-bold tracking-[0.16em] text-umber uppercase">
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
                  <h3 className="text-[10px] font-bold tracking-[0.16em] text-umber uppercase">
                    {booking.status === "pending"
                      ? "Respond to this request"
                      : "Manage this booking"}
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-umber">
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
