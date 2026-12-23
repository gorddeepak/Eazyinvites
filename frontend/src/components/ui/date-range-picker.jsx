import * as React from "react";
import { AnimatePresence, LayoutGroup, motion } from "motion/react";
import { cn } from "cn";
import { ChevronLeft, ChevronRight } from "lucide-react";
import {
  SPRING_LAYOUT,
  SPRING_PRESS,
  SPRING_SWAP,
  TWEEN_FOLLOW,
  defaultTransition,
} from "devignerui/motion";
import {
  useControllableState,
  useHoverCapable,
  useReducedMotionPreference,
} from "devignerui/hooks";
import {
  addDays,
  addMonths,
  compareDays,
  getMonthGrid,
  isSameDay,
  isWithinRange,
  nightsBetween,
  startOfDay,
  startOfMonth,
} from "devignerui/date-range";

const WEEKDAYS = [
  ["M", "Monday"],
  ["T", "Tuesday"],
  ["W", "Wednesday"],
  ["T", "Thursday"],
  ["F", "Friday"],
  ["S", "Saturday"],
  ["S", "Sunday"],
];

const HOVER_REACH = 0.75;

const FILL_RADIUS = 21.5;

const INSTANT = { duration: 0 };

/** How long the badge sits on a new value before showing it, the way a
 *  tooltip waits before opening. Sweeping across days then reads as one
 *  settled change instead of a counter flickering through every number. */
const BADGE_DELAY_MS = 120;

/** Presentational statuses for future availability data. UNAVAILABLE,
 *  CONFIRMED and BLOCKED block selection; PENDING stays bookable. */
export const DATE_STATUS = Object.freeze({
  AVAILABLE: "available",
  UNAVAILABLE: "unavailable",
  CONFIRMED: "confirmed",
  BLOCKED: "blocked",
  PENDING: "pending",
});

const BLOCKING_STATUS = new Set([
  DATE_STATUS.UNAVAILABLE,
  DATE_STATUS.CONFIRMED,
  DATE_STATUS.BLOCKED,
]);

const STATUS_LABEL = {
  [DATE_STATUS.AVAILABLE]: "Available",
  [DATE_STATUS.UNAVAILABLE]: "Unavailable",
  [DATE_STATUS.CONFIRMED]: "Confirmed booking",
  [DATE_STATUS.BLOCKED]: "Manually blocked",
  [DATE_STATUS.PENDING]: "Pending request",
};

const STATUS_DOT_CLASS = {
  [DATE_STATUS.CONFIRMED]: "bg-primary",
  [DATE_STATUS.BLOCKED]: "bg-destructive",
  [DATE_STATUS.PENDING]: "bg-sand",
};

function useMediaQuery(query) {
  const [matches, setMatches] = React.useState(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return false;
    }
    return window.matchMedia(query).matches;
  });

  React.useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return undefined;
    }

    const mediaQuery = window.matchMedia(query);
    const onChange = (event) => setMatches(event.matches);
    setMatches(mediaQuery.matches);
    mediaQuery.addEventListener("change", onChange);
    return () => mediaQuery.removeEventListener("change", onChange);
  }, [query]);

  return matches;
}

/** `value` and its `key`, held back by `delay` ms whenever `key` changes. */
function useLazyValue(value, valueKey, delay) {
  const [shown, setShown] = React.useState({ key: valueKey, value });
  const latest = React.useRef(value);
  latest.current = value;

  React.useEffect(() => {
    if (valueKey === shown.key) return;
    if (delay <= 0) {
      setShown({ key: valueKey, value: latest.current });
      return;
    }
    const timer = setTimeout(() => {
      setShown({ key: valueKey, value: latest.current });
    }, delay);
    return () => clearTimeout(timer);
  }, [valueKey, shown.key, delay]);

  return valueKey === shown.key || delay <= 0 ? { key: valueKey, value } : shown;
}

const formatMonthName = (date) =>
  date.toLocaleDateString("en-US", { month: "long" });

const formatMonthLabel = (date) =>
  date.toLocaleDateString("en-US", { month: "long", year: "numeric" });

const formatShortDate = (date) =>
  date.toLocaleDateString("en-US", { month: "short", day: "numeric" });

const formatFullDate = (date) =>
  date.toLocaleDateString("en-US", { month: "long", day: "numeric" });

const formatDateLabel = (date) =>
  date.toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });

const formatNights = (nights) =>
  `${nights} ${nights === 1 ? "night" : "nights"}`;

/** First non-disabled day of the month containing `monthAnchor`, or null if
 *  every day in that month is disabled. Used both for the roving-tabindex
 *  fallback and for PageUp/PageDown landing on a disabled same-day-of-month. */
function firstEnabledDayInMonth(monthAnchor, isDisabled) {
  const first = startOfMonth(monthAnchor);
  const daysInMonth = new Date(
    first.getFullYear(),
    first.getMonth() + 1,
    0,
  ).getDate();
  for (let i = 0; i < daysInMonth; i++) {
    const candidate = addDays(first, i);
    if (!isDisabled(candidate)) return candidate;
  }
  return null;
}

/** A preset's intended range from `anchor`, normalized to local days and
 *  ordered. It is never clamped: callers decide whether it is bookable. */
function getPresetRange(preset, anchor) {
  const raw = preset.getRange(anchor);
  let start = startOfDay(raw.start);
  let end = startOfDay(raw.end);
  if (compareDays(start, end) > 0) [start, end] = [end, start];
  return { start, end };
}

/** First disabled night in `[start, end)`, or null when every occupied night
 *  is bookable. The check-out date is exclusive, so it is never inspected:
 *  a stay may end on a date that is unavailable as a night. */
function findFirstBlockedNight(start, end, isDisabled) {
  let cursor = startOfDay(start);
  while (compareDays(cursor, end) < 0) {
    if (isDisabled(cursor)) return cursor;
    cursor = addDays(cursor, 1);
  }
  return null;
}

/** Latest check-out at or before `end` for a stay starting on `start`.
 *  Nights are `[start, end)`, so the first disabled night can still be the
 *  check-out: the guest leaves that morning. `start` must be before `end`. */
function clampCheckout(start, end, isDisabled) {
  const limit = startOfDay(end);
  let cursor = addDays(startOfDay(start), 1);
  while (compareDays(cursor, limit) <= 0) {
    if (isDisabled(cursor)) return cursor;
    cursor = addDays(cursor, 1);
  }
  return limit;
}

/** Weekend snaps to the next Friday (or the anchor itself on a Friday); the
 *  rest count forward from the anchor. */
export const DEFAULT_DATE_RANGE_PRESETS = [
  {
    id: "weekend",
    label: "Weekend",
    getRange: (anchor) => {
      const friday = addDays(anchor, (5 - anchor.getDay() + 7) % 7);
      return { start: friday, end: addDays(friday, 2) };
    },
  },
  {
    id: "3-nights",
    label: "3 nights",
    getRange: (anchor) => ({ start: anchor, end: addDays(anchor, 3) }),
  },
  {
    id: "1-week",
    label: "1 week",
    getRange: (anchor) => ({ start: anchor, end: addDays(anchor, 7) }),
  },
  {
    id: "2-weeks",
    label: "2 weeks",
    getRange: (anchor) => ({ start: anchor, end: addDays(anchor, 14) }),
  },
];

/** Text that rolls up when it changes: the old value leaves upward while the
 *  new one rises in from below. */
function RollingText({
  id,
  reduced,
  transition = SPRING_SWAP,
  className,
  children,
}) {
  if (reduced) {
    return <span className={cn("block", className)}>{children}</span>;
  }
  return (
    <span className="relative block">
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.span
          key={id}
          className={cn("block whitespace-nowrap", className)}
          initial={{ y: "100%", opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          exit={{ y: "-100%", opacity: 0 }}
          transition={transition}
        >
          {children}
        </motion.span>
      </AnimatePresence>
    </span>
  );
}

function NavButton({ label, reduced, children, className, ...rest }) {
  return (
    <motion.button
      type="button"
      aria-label={label}
      whileTap={reduced ? undefined : { scale: 0.9 }}
      transition={SPRING_PRESS}
      className={cn(
        "inline-grid size-9 cursor-pointer place-items-center rounded-full text-muted-foreground transition-colors duration-150 ease-out outline-none hover:bg-muted hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card disabled:cursor-not-allowed disabled:opacity-35 disabled:hover:bg-transparent",
        className,
      )}
      {...rest}
    >
      {children}
    </motion.button>
  );
}

function Field({
  label,
  date,
  active,
  underlineId,
  reduced,
  labelClassName,
  onClick,
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="block w-full cursor-pointer rounded-lg text-left outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card"
    >
      <span
        className={cn(
          "block text-[10px] leading-4 font-semibold tracking-[0.12em] text-muted-foreground uppercase",
          labelClassName,
        )}
      >
        {label}
      </span>
      <RollingText
        id={date ? date.getTime() : "empty"}
        reduced={reduced}
        className={cn(
          "mt-1 text-base leading-6 tracking-[-0.01em]",
          date
            ? "font-semibold text-foreground"
            : "font-normal text-muted-foreground",
        )}
      >
        {date ? formatShortDate(date) : "Add date"}
      </RollingText>
      <span className="mt-1 block h-0.5 w-9">
        {active && (
          <motion.span
            layoutId={underlineId}
            transition={reduced ? INSTANT : SPRING_LAYOUT}
            className="block size-full rounded-full bg-primary"
          />
        )}
      </span>
    </button>
  );
}

/**
 * Inline availability calendar built on Devigner UI's Date Range Picker.
 * Ranges are half-open `[check-in, check-out)`; validation, availability and
 * pricing stay outside this component.
 */
export function DateRangePicker({
  value: controlledValue,
  defaultValue = null,
  onValueChange,
  onRangeChange,
  month: controlledMonth,
  defaultMonth,
  onMonthChange,
  minDate,
  maxDate,
  isDateDisabled,
  title = "Select your dates",
  presets = [],
  startLabel = "Check-in",
  endLabel = "Check-out",
  renderBadge,
  getDateStatus,
  getDateClassName,
  classNames,
  slotProps,
  className,
  singleMonth = false,
  actions,
  ...rest
}) {
  const handleValueChange = React.useCallback(
    (next) => {
      onValueChange?.(next);
      onRangeChange?.(next);
    },
    [onValueChange, onRangeChange],
  );

  const [value, setValue] = useControllableState({
    value: controlledValue,
    defaultValue,
    onValueChange: handleValueChange,
  });

  const today = React.useMemo(() => startOfDay(new Date()), []);

  const [month, setMonth] = useControllableState({
    value: controlledMonth,
    defaultValue: startOfMonth(
      defaultMonth ??
        value?.start ??
        (minDate && compareDays(minDate, today) > 0 ? minDate : today),
    ),
    onValueChange: onMonthChange,
  });

  const isDisabled = React.useCallback(
    (date) => {
      if (minDate && compareDays(date, minDate) < 0) return true;
      if (maxDate && compareDays(date, maxDate) > 0) return true;
      if (isDateDisabled?.(date)) return true;
      return BLOCKING_STATUS.has(getDateStatus?.(date));
    },
    [minDate, maxDate, isDateDisabled, getDateStatus],
  );

  const unavailableReason = (date) => {
    const status = getDateStatus?.(date);
    if (status === DATE_STATUS.CONFIRMED) return "has a confirmed booking";
    if (status === DATE_STATUS.BLOCKED) return "is manually blocked";
    return "is unavailable";
  };

  const [pendingStart, setPendingStart] = React.useState(null);
  const [hoverDate, setHoverDate] = React.useState(null);
  const [selectionNotice, setSelectionNotice] = React.useState("");
  const canHover = useHoverCapable();
  const reduced = !!useReducedMotionPreference();
  // Per-instance: shared layoutIds would make two pickers on one page trade
  // circles and underlines.
  const instanceId = React.useId();

  // A disabled date can still be chosen as the check-out of the pending stay
  // when every occupied night before it is free. Only the first blocked night
  // qualifies; later blocked dates lie beyond an invalid night.
  const isCheckoutCandidate = React.useCallback(
    (date) => {
      if (!pendingStart || compareDays(date, pendingStart) <= 0) return false;
      if (!isDisabled(date)) return true;
      return !findFirstBlockedNight(pendingStart, date, isDisabled);
    },
    [pendingStart, isDisabled],
  );

  const isSelectable = React.useCallback(
    (date) => !isDisabled(date) || isCheckoutCandidate(date),
    [isDisabled, isCheckoutCandidate],
  );

  const [focusedDate, setFocusedDate] = React.useState(
    () => value?.start ?? today,
  );
  const dayRefs = React.useRef(new Map());
  // Only keyboard navigation should steal DOM focus; mount and mouse/programmatic
  // focus just update state so roving tabindex stays in sync without yanking
  // focus around.
  const focusFromKeyboard = React.useRef(false);

  React.useEffect(() => {
    if (!focusFromKeyboard.current) return;
    focusFromKeyboard.current = false;
    dayRefs.current.get(startOfDay(focusedDate).getTime())?.focus();
  }, [focusedDate]);

  const showTwoMonths = useMediaQuery("(min-width: 1024px)");
  const twoMonths = showTwoMonths && !singleMonth;
  const visibleMonthCount = twoMonths ? 2 : 1;
  const visibleMonths = React.useMemo(
    () =>
      Array.from({ length: visibleMonthCount }, (_, index) =>
        addMonths(month, index),
      ),
    [month, visibleMonthCount],
  );
  const monthGrids = React.useMemo(
    () =>
      visibleMonths.map((visibleMonth) => ({
        month: visibleMonth,
        weeks: getMonthGrid(visibleMonth),
      })),
    [visibleMonths],
  );

  const isDateInVisibleMonths = React.useCallback(
    (date) =>
      visibleMonths.some(
        (visibleMonth) =>
          visibleMonth.getFullYear() === date.getFullYear() &&
          visibleMonth.getMonth() === date.getMonth(),
      ),
    [visibleMonths],
  );

  const moveFocus = (from, days) => {
    const direction = days < 0 ? -1 : 1;
    let next = addDays(from, days);
    let attempts = 0;
    while (!isSelectable(next) && attempts < 42) {
      next = addDays(next, direction);
      attempts++;
    }
    if (!isSelectable(next)) return;

    if (!isDateInVisibleMonths(next)) {
      const nextMonth = startOfMonth(next);
      if (compareDays(next, visibleMonths[0]) < 0) {
        setMonth(nextMonth);
      } else {
        setMonth(addMonths(nextMonth, -(visibleMonthCount - 1)));
      }
    }

    focusFromKeyboard.current = true;
    setFocusedDate(next);
  };

  const moveFocusMonths = (from, months) => {
    const next = addMonths(from, months);
    const daysInMonth = new Date(
      next.getFullYear(),
      next.getMonth() + 1,
      0,
    ).getDate();
    next.setDate(Math.min(from.getDate(), daysInMonth));
    const target = isSelectable(next)
      ? next
      : firstEnabledDayInMonth(next, isDisabled);
    if (!target) return;
    setMonth(startOfMonth(target));
    focusFromKeyboard.current = true;
    setFocusedDate(target);
  };

  const handleDayKeyDown = (date, event) => {
    switch (event.key) {
      case "ArrowRight":
        event.preventDefault();
        moveFocus(date, 1);
        break;
      case "ArrowLeft":
        event.preventDefault();
        moveFocus(date, -1);
        break;
      case "ArrowDown":
        event.preventDefault();
        moveFocus(date, 7);
        break;
      case "ArrowUp":
        event.preventDefault();
        moveFocus(date, -7);
        break;
      case "Home":
        event.preventDefault();
        moveFocus(date, -((date.getDay() + 6) % 7));
        break;
      case "End":
        event.preventDefault();
        moveFocus(date, 6 - ((date.getDay() + 6) % 7));
        break;
      case "PageUp":
        event.preventDefault();
        moveFocusMonths(date, -1);
        break;
      case "PageDown":
        event.preventDefault();
        moveFocusMonths(date, 1);
        break;
      default:
        break;
    }
  };

  const rangeMessage = pendingStart
    ? `${startLabel} ${formatFullDate(pendingStart)} selected. Choose a ${endLabel.toLowerCase()}.`
    : value
      ? `${startLabel} ${formatFullDate(value.start)}, ${endLabel.toLowerCase()} ${formatFullDate(value.end)}, ${formatNights(nightsBetween(value.start, value.end))}`
      : "";
  const liveMessage = [rangeMessage, selectionNotice]
    .filter(Boolean)
    .join(". ")
    .replace(/\.\./g, ".");

  const presetAnchor = pendingStart ?? value?.start ?? today;

  /** A preset's intended range, or null when any occupied night in it is
   *  unavailable. Presets are never clamped to a shorter stay, and the
   *  exclusive check-out date is not validated as a night. */
  const resolvePreset = (preset, anchor) => {
    const range = getPresetRange(preset, anchor);
    return findFirstBlockedNight(range.start, range.end, isDisabled)
      ? null
      : range;
  };

  // A preset lights up whenever the committed range is exactly its intended
  // range from that range's check-in. Compare the unclamped range: clamping
  // would make longer presets look active for a shorter stay.
  const isPresetActive = (preset) => {
    if (!value) return false;
    const range = getPresetRange(preset, value.start);
    return isSameDay(range.start, value.start) && isSameDay(range.end, value.end);
  };

  const applyPreset = (preset) => {
    const range = resolvePreset(preset, presetAnchor);
    if (!range) return;
    setValue(range);
    const rangeMonth = startOfMonth(range.start);
    if (rangeMonth.getTime() !== month.getTime()) setMonth(rangeMonth);
    setPendingStart(null);
    setHoverDate(null);
    setSelectionNotice("");
  };

  const reset = () => {
    setValue(null);
    setPendingStart(null);
    setHoverDate(null);
    setSelectionNotice("");
  };

  const pickCheckOut = () => {
    if (pendingStart || !value) return;
    setPendingStart(value.start);
    setHoverDate(null);
    setSelectionNotice("");
  };

  const handleDayClick = (date) => {
    const unavailable = isDisabled(date);
    if (pendingStart === null) {
      if (unavailable) return;
      if (value !== null) setValue(null);
      setSelectionNotice("");
      setPendingStart(date);
      return;
    }

    const direction = compareDays(date, pendingStart);

    // A booking needs at least one occupied night: check-out must be later.
    if (direction === 0) {
      setSelectionNotice(
        `${endLabel} must be after ${startLabel.toLowerCase()}. Choose a date after ${formatDateLabel(pendingStart)}.`,
      );
      return;
    }

    // An unavailable night cannot start a stay.
    if (direction < 0 && unavailable) {
      setSelectionNotice(
        `${formatDateLabel(date)} ${unavailableReason(date)} and cannot be a ${startLabel.toLowerCase()}. Choose another date.`,
      );
      return;
    }

    // A blocked date may still be the check-out of a stay whose occupied
    // nights are all free; anything further is not a valid target.
    if (direction > 0 && unavailable && !isCheckoutCandidate(date)) return;

    const start = direction < 0 ? date : pendingStart;
    const requestedEnd = direction < 0 ? pendingStart : date;
    const end = clampCheckout(start, requestedEnd, isDisabled);
    const clamped = compareDays(end, requestedEnd) !== 0;

    setValue({ start, end });
    setPendingStart(null);
    setHoverDate(null);
    setSelectionNotice(
      clamped
        ? `${formatDateLabel(end)} ${unavailableReason(end)}, so ${endLabel.toLowerCase()} was moved to ${formatDateLabel(end)} and the stay ends before that night.`
        : "",
    );
  };

  const previewEnd =
    pendingStart && hoverDate && canHover
      ? compareDays(hoverDate, pendingStart) < 0
        ? clampCheckout(hoverDate, pendingStart, isDisabled)
        : clampCheckout(pendingStart, hoverDate, isDisabled)
      : null;

  // A pending start wins over `value` so a controlled parent that only
  // accepts complete ranges still sees the first click reflected.
  const previewOther = previewEnd ?? pendingStart;
  const displayRange =
    pendingStart && previewOther
      ? compareDays(pendingStart, previewOther) <= 0
        ? { start: pendingStart, end: previewOther }
        : { start: previewOther, end: pendingStart }
      : value;
  const headerStart = pendingStart ?? value?.start ?? null;
  const headerEnd = pendingStart ? null : (value?.end ?? null);
  const startCircle = pendingStart ?? value?.start ?? null;
  const endCircle = pendingStart ? null : (value?.end ?? null);

  const spansNights =
    !!displayRange && !isSameDay(displayRange.start, displayRange.end);
  const badgeRange = pendingStart
    ? spansNights
      ? displayRange
      : null
    : value;
  const badgeText = renderBadge
    ? renderBadge(badgeRange)
    : badgeRange
      ? formatNights(nightsBetween(badgeRange.start, badgeRange.end))
      : pendingStart
        ? `Pick ${endLabel.toLowerCase()}`
        : "Add dates";
  const badgeKey = badgeRange
    ? `range-${nightsBetween(badgeRange.start, badgeRange.end)}`
    : pendingStart
      ? "pick"
      : "empty";
  const badge = useLazyValue(
    { text: badgeText, accent: !!badgeRange },
    badgeKey,
    reduced ? 0 : BADGE_DELAY_MS,
  );

  // The fill grows out of, and retracts back into, the fixed end of the
  // range. A clear has no fixed end, so it collapses into the middle.
  const lastRange = React.useRef(null);
  if (displayRange && spansNights) lastRange.current = displayRange;
  const enterAnchor = (pendingStart ?? displayRange?.start ?? today).getTime();
  const exitAnchor = pendingStart
    ? pendingStart.getTime()
    : lastRange.current
      ? (lastRange.current.start.getTime() +
          lastRange.current.end.getTime()) /
        2
      : 0;

  const tabbableDate = React.useMemo(() => {
    if (isDateInVisibleMonths(focusedDate) && isSelectable(focusedDate)) {
      return focusedDate;
    }
    for (const visibleMonth of visibleMonths) {
      const first = firstEnabledDayInMonth(visibleMonth, isDisabled);
      if (first) return first;
    }
    return null;
  }, [
    focusedDate,
    visibleMonths,
    isDisabled,
    isSelectable,
    isDateInVisibleMonths,
  ]);

  const monthTime = startOfMonth(month).getTime();
  const lastVisibleMonth = visibleMonths[visibleMonths.length - 1];
  const atMinMonth =
    minDate !== undefined &&
    monthTime <= startOfMonth(minDate).getTime();
  const atMaxMonth =
    maxDate !== undefined &&
    startOfMonth(lastVisibleMonth).getTime() >=
      startOfMonth(maxDate).getTime();

  return (
    <div
      {...slotProps?.root}
      data-slot="date-range-picker"
      className={cn(
        "flex w-full max-w-4xl flex-col rounded-[28px] border border-border/70 bg-muted p-1.5 text-card-foreground shadow-sm sm:p-2.5",
        slotProps?.root?.className,
        className,
        classNames?.root,
      )}
      {...rest}
    >
      <div className={cn("flex items-center justify-between gap-3 px-3.5 py-2.5 sm:px-4", classNames?.titleBar)}>
        <div className="truncate font-display text-[15px] leading-6 font-semibold tracking-[-0.01em] text-foreground">
          {title}
        </div>
        <motion.div
          layout
          transition={reduced ? INSTANT : defaultTransition}
          className={cn(
            "flex h-6 shrink-0 items-center overflow-hidden rounded-full px-2.5 text-[11.5px] leading-none font-medium transition-colors duration-300 ease-out",
            badge.value.accent
              ? "bg-primary/10 text-primary"
              : "bg-card text-muted-foreground",
            classNames?.badge,
          )}
        >
          <motion.span
            layout="position"
            transition={reduced ? INSTANT : defaultTransition}
            className="block"
          >
            <RollingText
              id={badge.key}
              reduced={reduced}
              transition={defaultTransition}
            >
              {badge.value.text}
            </RollingText>
          </motion.span>
        </motion.div>
      </div>

      <div className={cn("rounded-[22px] bg-card px-3 pt-4 pb-4 shadow-sm sm:px-4 md:px-5", classNames?.calendar)}>
        <LayoutGroup id={instanceId}>
          <div
            className={cn(
              "grid grid-cols-2 border-b border-border pb-4",
              classNames?.header,
            )}
          >
            <Field
              label={startLabel}
              date={headerStart}
              active={!pendingStart}
              underlineId="underline"
              reduced={reduced}
              labelClassName={classNames?.label}
              onClick={reset}
            />
            <div className="relative pl-4">
              <span
                aria-hidden="true"
                className="absolute top-3 -left-4 h-7 w-px bg-border"
              />
              <Field
                label={endLabel}
                date={headerEnd}
                active={!!pendingStart}
                underlineId="underline"
                reduced={reduced}
                labelClassName={classNames?.label}
                onClick={pickCheckOut}
              />
            </div>
          </div>

          <div className={cn("relative pt-4", classNames?.monthNav)}>
            <div
              className={cn(
                "grid grid-cols-1 gap-6 px-9 sm:px-10",
                twoMonths && "lg:grid-cols-2 lg:gap-8 lg:px-0",
                classNames?.month,
              )}
            >
              {visibleMonths.map((visibleMonth) => (
                <div key={visibleMonth.getTime()} className="text-center">
                  <RollingText
                    id={visibleMonth.getTime()}
                    reduced={reduced}
                    className="font-display text-lg font-semibold tracking-[-0.01em] text-foreground"
                  >
                    {formatMonthName(visibleMonth)}{" "}
                    <span className="text-muted-foreground">
                      {visibleMonth.getFullYear()}
                    </span>
                  </RollingText>
                </div>
              ))}
            </div>
            <NavButton
              label="Previous month"
              reduced={reduced}
              disabled={atMinMonth}
              onClick={() => setMonth((current) => addMonths(current, -1))}
              className={cn(
                "absolute top-1/2 left-0 -translate-y-1/2",
                classNames?.nav,
              )}
            >
              <ChevronLeft className="size-4" strokeWidth={2.5} />
            </NavButton>
            <NavButton
              label="Next month"
              reduced={reduced}
              disabled={atMaxMonth}
              onClick={() => setMonth((current) => addMonths(current, 1))}
              className={cn(
                "absolute top-1/2 right-0 -translate-y-1/2",
                classNames?.nav,
              )}
            >
              <ChevronRight className="size-4" strokeWidth={2.5} />
            </NavButton>
          </div>

          <motion.div
            key={monthTime}
            initial={reduced ? false : { opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={defaultTransition}
            className={cn("mt-3 grid grid-cols-1 items-start gap-6", twoMonths && "lg:grid-cols-2 lg:gap-8", classNames?.months)}
          >
            {monthGrids.map(({ month: visibleMonth, weeks }) => (
              <MonthPanel
                key={visibleMonth.getTime()}
                month={visibleMonth}
                weeks={weeks}
                displayRange={displayRange}
                spansNights={spansNights}
                startCircle={startCircle}
                endCircle={endCircle}
                previewEnd={previewEnd}
                pendingStart={pendingStart}
                enterAnchor={enterAnchor}
                exitAnchor={exitAnchor}
                isDisabled={isDisabled}
                isSelectable={isSelectable}
                getDateStatus={getDateStatus}
                getDateClassName={getDateClassName}
                tabbableDate={tabbableDate}
                today={today}
                reduced={reduced}
                onSelect={handleDayClick}
                onHoverStart={(date) => canHover && setHoverDate(date)}
                onHoverEnd={() => canHover && setHoverDate(null)}
                onFocusDate={setFocusedDate}
                onFocusable={(date, element) => {
                  if (element) dayRefs.current.set(date.getTime(), element);
                  else dayRefs.current.delete(date.getTime());
                }}
                onKeyDown={handleDayKeyDown}
                classNames={classNames}
              />
            ))}
          </motion.div>
        </LayoutGroup>
      </div>

      {(presets.length > 0 || actions) && (
        <div className={classNames?.actions ?? "contents"}>
        {presets.length > 0 && (
        <div
          role="group"
          aria-label="Quick date ranges"
          className={cn(
            "flex flex-wrap gap-1.5 px-3.5 pt-2.5 pb-1",
            classNames?.presets,
          )}
        >
          {presets.map((preset) => {
            const active = isPresetActive(preset);
            const range = getPresetRange(preset, presetAnchor);
            const blockedDate = findFirstBlockedNight(
              range.start,
              range.end,
              isDisabled,
            );
            const available = !blockedDate;
            const helpId = `${instanceId}-preset-${preset.id}`;
            return (
              <React.Fragment key={preset.id}>
                <motion.button
                  type="button"
                  aria-pressed={active}
                  aria-disabled={!available}
                  aria-describedby={available ? undefined : helpId}
                  title={
                    available
                      ? undefined
                      : `${preset.label} unavailable: ${formatShortDate(blockedDate)} ${unavailableReason(blockedDate)}`
                  }
                  whileTap={
                    reduced || !available ? undefined : { scale: 0.96 }
                  }
                  transition={SPRING_PRESS}
                  onClick={() => {
                    if (available) applyPreset(preset);
                  }}
                  className={cn(
                    "h-8 rounded-full border px-3 text-[11.5px] font-medium whitespace-nowrap transition-colors duration-200 ease-out outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card",
                    active
                      ? "border-transparent bg-primary/15 text-primary"
                      : "border-border bg-card text-foreground/80",
                    !available
                      ? "cursor-not-allowed border-dashed text-muted-foreground opacity-80"
                      : active
                        ? "cursor-pointer"
                        : "cursor-pointer hover:bg-background",
                    classNames?.presetButton,
                  )}
                >
                  {preset.label}
                </motion.button>
                {!available && (
                  <span id={helpId} className="sr-only">
                    {preset.label} is unavailable because{" "}
                    {formatDateLabel(blockedDate)}{" "}
                    {unavailableReason(blockedDate)}. The full {preset.label}{" "}
                    stay cannot be booked.
                  </span>
                )}
              </React.Fragment>
            );
          })}
        </div>
        )}
        {actions}
        </div>
      )}

      <div aria-live="polite" aria-atomic="true" className="sr-only">
        {liveMessage}
      </div>
    </div>
  );
}

function MonthPanel({
  month,
  weeks,
  displayRange,
  spansNights,
  startCircle,
  endCircle,
  previewEnd,
  pendingStart,
  enterAnchor,
  exitAnchor,
  isDisabled,
  isSelectable,
  getDateStatus,
  getDateClassName,
  tabbableDate,
  today,
  reduced,
  onSelect,
  onHoverStart,
  onHoverEnd,
  onFocusDate,
  onFocusable,
  onKeyDown,
  classNames,
}) {
  return (
    <div
      role="grid"
      aria-label={formatMonthLabel(month)}
      aria-multiselectable="true"
      className={cn("min-w-0 select-none", classNames?.grid)}
    >
      <div
        role="row"
        className={cn(
          "grid grid-cols-7 text-center text-[11px] font-medium text-muted-foreground",
          classNames?.weekdays,
        )}
      >
        {WEEKDAYS.map(([short, full]) => (
          <div key={full} role="columnheader" aria-label={full}>
            {short}
          </div>
        ))}
      </div>
      <div role="rowgroup" className="mt-1.5">
        {weeks.map((week, weekIndex) => (
          <div
            role="row"
            key={weekIndex}
            className={cn("relative grid h-10 grid-cols-7 min-[380px]:h-11 md:h-12", classNames?.week)}
          >
            <RowFill
              week={week}
              range={spansNights ? displayRange : null}
              circleStart={
                !!displayRange &&
                [startCircle, endCircle].some(
                  (date) => date && isSameDay(date, displayRange.start),
                )
              }
              hovered={
                previewEnd && pendingStart && !isSameDay(previewEnd, pendingStart)
                  ? previewEnd
                  : null
              }
              circleEnd={
                !!displayRange &&
                [startCircle, endCircle].some(
                  (date) => date && isSameDay(date, displayRange.end),
                )
              }
              enterAnchor={enterAnchor}
              exitAnchor={exitAnchor}
              reduced={reduced}
            />
            {week.map((cell) => {
              const circle =
                startCircle && isSameDay(cell.date, startCircle)
                  ? "start"
                  : endCircle && isSameDay(cell.date, endCircle)
                    ? "end"
                    : null;
              const status = cell.inMonth
                ? (getDateStatus?.(cell.date) ?? null)
                : null;
              const unavailable = isDisabled(cell.date);
              const selectable = isSelectable(cell.date);
              const dateClassName = cell.inMonth
                ? getDateClassName?.(cell.date, status)
                : undefined;
              return (
                <DayCell
                  key={cell.date.getTime()}
                  cell={cell}
                  disabled={!selectable}
                  unavailable={unavailable}
                  status={status}
                  isToday={isSameDay(cell.date, today)}
                  circle={circle}
                  inRange={
                    !!displayRange &&
                    isWithinRange(cell.date, displayRange.start, displayRange.end)
                  }
                  isFocused={!!tabbableDate && isSameDay(cell.date, tabbableDate)}
                  reduced={reduced}
                  onSelect={() => onSelect(cell.date)}
                  onHoverStart={() => onHoverStart(cell.date)}
                  onHoverEnd={onHoverEnd}
                  onFocusDate={() => onFocusDate(cell.date)}
                  onFocusable={(element) => onFocusable(cell.date, element)}
                  onKeyDown={(event) => onKeyDown(cell.date, event)}
                  dayClassName={classNames?.day}
                  dateClassName={dateClassName}
                />
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

/** One week's slice of the animated range band. */
function RowFill({
  week,
  range,
  circleStart,
  circleEnd,
  hovered,
  enterAnchor,
  exitAnchor,
  reduced,
}) {
  const cols = range
    ? week.flatMap((cell, col) =>
        cell.inMonth && isWithinRange(cell.date, range.start, range.end)
          ? [col]
          : [],
      )
    : [];
  const first = cols[0];
  const last = cols.at(-1);
  const fill =
    range && first !== undefined && last !== undefined
      ? (() => {
          const firstDate = week[first].date;
          const lastDate = week[last].date;
          const underStartCircle =
            circleStart &&
            isSameDay(firstDate, range.start) &&
            !(hovered && isSameDay(firstDate, hovered));
          const underEndCircle =
            circleEnd &&
            isSameDay(lastDate, range.end) &&
            !(hovered && isSameDay(lastDate, hovered));
          const roundLeft =
            !underStartCircle &&
            (first === 0 ||
              !week[first - 1].inMonth ||
              isSameDay(firstDate, range.start));
          const roundRight =
            !underEndCircle &&
            (last === 6 ||
              !week[last + 1].inMonth ||
              isSameDay(lastDate, range.end));
          const from =
            first +
            (hovered && isSameDay(firstDate, hovered)
              ? 1 - HOVER_REACH
              : circleStart && isSameDay(firstDate, range.start)
                ? 0.5
                : 0);
          const to =
            last +
            1 -
            (hovered && isSameDay(lastDate, hovered)
              ? 1 - HOVER_REACH
              : circleEnd && isSameDay(lastDate, range.end)
                ? 0.5
                : 0);
          if (to <= from) return null;
          return {
            left: (from / 7) * 100,
            width: ((to - from) / 7) * 100,
            firstTime: week[first].date.getTime(),
            lastTime: week[last].date.getTime(),
            leftRadius: roundLeft ? FILL_RADIUS : 0,
            rightRadius: roundRight ? FILL_RADIUS : 0,
          };
        })()
      : null;

  // A tween, not a spring: the band follows the pointer and must not overshoot.
  const band = reduced ? INSTANT : TWEEN_FOLLOW;

  const collapsed = (anchor) => {
    if (!fill) return {};
    let edge;
    if (anchor <= fill.firstTime) edge = fill.left;
    else if (anchor >= fill.lastTime) edge = fill.left + fill.width;
    else {
      const col = week.findIndex((cell) => cell.date.getTime() >= anchor);
      edge = ((Math.max(col, 0) + 0.5) / 7) * 100;
    }
    return {
      left: `${edge}%`,
      right: `${100 - edge}%`,
      opacity: 0,
      transition: band,
    };
  };

  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 overflow-hidden"
    >
      <AnimatePresence initial={false} custom={exitAnchor}>
        {fill && (
          <motion.div
            key="fill"
            custom={enterAnchor}
            variants={{
              collapsed,
              shown: {
                left: `${fill.left}%`,
                right: `${100 - fill.left - fill.width}%`,
                opacity: 1,
                borderTopLeftRadius: fill.leftRadius,
                borderBottomLeftRadius: fill.leftRadius,
                borderTopRightRadius: fill.rightRadius,
                borderBottomRightRadius: fill.rightRadius,
                transition: band,
              },
            }}
            initial="collapsed"
            animate="shown"
            exit="collapsed"
            className="absolute inset-y-[2.5px] bg-primary/15"
          />
        )}
      </AnimatePresence>
    </div>
  );
}

function DayCell({
  cell,
  disabled,
  unavailable,
  status,
  isToday,
  circle,
  inRange,
  isFocused,
  reduced,
  onSelect,
  onHoverStart,
  onHoverEnd,
  onFocusDate,
  onFocusable,
  onKeyDown,
  dayClassName,
  dateClassName,
}) {
  if (!cell.inMonth) return <div aria-hidden="true" />;

  const effectiveStatus =
    status ?? (unavailable ? DATE_STATUS.UNAVAILABLE : null);
  const statusDot =
    !circle &&
    effectiveStatus &&
    effectiveStatus !== DATE_STATUS.AVAILABLE &&
    effectiveStatus !== DATE_STATUS.UNAVAILABLE
      ? effectiveStatus
      : null;
  const statusLabel =
    effectiveStatus && effectiveStatus !== DATE_STATUS.AVAILABLE
      ? STATUS_LABEL[effectiveStatus]
      : null;
  const disabledLabel =
    unavailable && statusLabel !== STATUS_LABEL[DATE_STATUS.UNAVAILABLE]
      ? ", unavailable"
      : "";
  const checkoutHint = unavailable && !disabled ? ", selectable as check-out" : "";
  const ariaLabel = statusLabel
    ? `${formatDateLabel(cell.date)}, ${statusLabel}${disabledLabel}${checkoutHint}`
    : `${formatDateLabel(cell.date)}${disabledLabel}${checkoutHint}`;
  const resolvedDayClassName =
    typeof dayClassName === "function"
      ? dayClassName(cell.date, effectiveStatus)
      : dayClassName;

  return (
    <div
      role="gridcell"
      aria-selected={inRange}
      aria-disabled={disabled}
      className="relative grid place-items-center"
      onPointerEnter={disabled ? undefined : onHoverStart}
      onPointerLeave={disabled ? undefined : onHoverEnd}
    >
      <motion.button
        ref={onFocusable}
        type="button"
        whileTap={disabled || reduced ? undefined : { scale: 0.97 }}
        transition={SPRING_PRESS}
        tabIndex={isFocused ? 0 : -1}
        disabled={disabled}
        onClick={onSelect}
        onFocus={onFocusDate}
        onKeyDown={onKeyDown}
        aria-label={ariaLabel}
        aria-current={isToday ? "date" : undefined}
        data-date-status={effectiveStatus ?? undefined}
        className={cn(
          "relative grid size-10 cursor-pointer place-items-center rounded-full border border-transparent text-[14px] transition-colors duration-150 ease-out outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card min-[380px]:size-11 md:size-12 md:text-[15px]",
          circle
            ? "font-semibold text-primary-foreground"
            : disabled
              ? "cursor-not-allowed text-muted-foreground/40 line-through decoration-1"
              : unavailable
                ? "text-muted-foreground/70 line-through decoration-1 hover:border-border hover:bg-secondary"
                : inRange
                  ? "text-foreground hover:border-border hover:bg-secondary"
                  : "text-foreground/85 hover:border-border hover:bg-secondary",
          resolvedDayClassName,
          dateClassName,
        )}
      >
        <AnimatePresence initial={false}>
          {circle && (
            <motion.span
              // Keyed by role: the same day can turn from the start circle into
              // the end circle (picking an earlier check-out), and reusing the
              // element would leave it stuck in the start circle's glide.
              key={circle}
              aria-hidden="true"
              layoutId={circle}
              initial={{ scale: 0.97, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.97, opacity: 0 }}
              transition={reduced ? INSTANT : SPRING_LAYOUT}
              className="absolute inset-0 rounded-full bg-primary shadow-[0_2px_6px_-1px_rgba(58,47,40,0.25)]"
            />
          )}
        </AnimatePresence>
        <span className="relative">{cell.date.getDate()}</span>
        {statusDot && (
          <span
            aria-hidden="true"
            className={cn(
              "absolute bottom-1.5 size-1 rounded-full",
              STATUS_DOT_CLASS[statusDot],
            )}
          />
        )}
      </motion.button>
      {isToday && !circle && !statusDot && (
        <span
          aria-hidden="true"
          className="absolute bottom-1.5 size-1 rounded-full bg-primary/60"
        />
      )}
    </div>
  );
}

export { DateRangePicker as AvailabilityCalendar };
