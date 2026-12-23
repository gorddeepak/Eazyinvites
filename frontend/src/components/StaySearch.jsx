import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { useCombobox } from "downshift";
import Fuse from "fuse.js";
import { ArrowUpRight, CalendarDays, MapPin, Minus, Plus, Search, UsersRound } from "lucide-react";
import { Popover } from "radix-ui";

import { parseDateOnly, toDateOnly } from "../bookingDates";
import ListingImage from "./ListingImage";
import { DateRangePicker, DEFAULT_DATE_RANGE_PRESETS } from "./ui/date-range-picker";

const shortDate = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" });
const glass = "border border-white/40 bg-linear-to-b from-white/12 to-[#211008]/55 text-linen shadow-[inset_0_1px_0_#ffffff38,0_14px_44px_#150b0740] backdrop-blur-md";
const glassPanel = `rounded-2xl ${glass}`;
const fieldDivider = "before:absolute before:top-1/2 before:left-0 before:h-7 before:w-px before:-translate-y-1/2 before:bg-white/25 before:content-['']";
const counterButton = "grid size-9 place-items-center rounded-full border border-white/30 hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-sand disabled:opacity-35";

export default function StaySearch({ listings, search, onChange, onSearch, busy, inHeader = false, handoffRef }) {
  const formRef = useRef(null);
  const [suggestionHeight, setSuggestionHeight] = useState(240);
  const popupSurface = inHeader
    ? "rounded-2xl border border-white/45 bg-linear-to-b from-neutral-700/55 to-neutral-950/70 text-white shadow-[inset_0_1px_0_#ffffff45,0_14px_36px_#13131345] backdrop-blur-xl backdrop-saturate-125"
    : glassPanel;
  const popupLayer = inHeader ? "z-[60]" : "z-50";
  const navbarGlass = "border border-neutral-300/75 bg-linear-to-b from-white/75 to-neutral-200/35 text-ink shadow-[inset_0_1px_0_#ffffffb0,0_2px_8px_#26262620] backdrop-blur-md";
  const navbarField = "relative flex h-full min-w-9 items-center justify-center gap-1 rounded-full px-2 text-earth hover:bg-white/55 focus-visible:outline-2 focus-visible:outline-earth md:px-3";
  const popupPosition = inHeader ? "fixed inset-x-3 top-[4.25rem] z-30 mx-auto sm:absolute sm:inset-x-auto sm:top-full sm:left-1/2 sm:mt-2 sm:w-[min(34rem,calc(100vw-24px))] sm:-translate-x-1/2" : "absolute inset-x-0 top-full z-30 mt-2";
  const catalog = useMemo(() => {
    const places = new Map();
    const postcardKeys = new Set();
    const stays = [];
    for (const { id, location, title, image_url: image } of listings) {
      const parts = location?.split(",").map((part) => part.trim()).filter(Boolean) ?? [];
      for (const [index, place] of parts.entries()) {
        const key = place.toLowerCase();
        if (index === 0) postcardKeys.add(key);
        if (!places.has(key) || (!places.get(key).image && image)) {
          places.set(key, { id: key, label: place, type: "place", image });
        }
      }
      if (title) stays.push({ id, label: title, type: "stay", image, location });
    }
    return {
      postcards: Array.from(postcardKeys, (key) => places.get(key)),
      places: new Fuse(Array.from(places.values()), { keys: ["label"], threshold: 0.33 }),
      stays: new Fuse(stays, { keys: ["label"], threshold: 0.33, ignoreLocation: true }),
    };
  }, [listings]);

  const query = search.q.trim();
  const items = query ? [
    ...catalog.places.search(query, { limit: 3 }).map(({ item }) => item),
    ...catalog.stays.search(query, { limit: 3 }).map(({ item }) => item),
    { id: "all", label: query, type: "all" },
  ] : catalog.postcards;

  const { isOpen, highlightedIndex, getInputProps, getItemProps, getMenuProps, getLabelProps, openMenu, closeMenu } = useCombobox({
    items,
    inputValue: search.q,
    selectedItem: null,
    itemToString: (item) => item?.label ?? "",
    stateReducer: (state, { type, changes }) => {
      if (type === useCombobox.stateChangeTypes.InputClick) {
        return { ...changes, isOpen: true, highlightedIndex: state.highlightedIndex };
      }
      if (type === useCombobox.stateChangeTypes.InputBlur) {
        return { ...state, isOpen: false, highlightedIndex: -1 };
      }
      return changes;
    },
    onInputValueChange: ({ inputValue, type }) => {
      if (type === useCombobox.stateChangeTypes.InputChange) onChange({ q: inputValue, destination: "" });
    },
    onSelectedItemChange: ({ selectedItem }) => {
      if (!selectedItem) return;
      const { label, type } = selectedItem;
      const next = { ...search, q: label, destination: type === "place" ? label : "" };
      onChange(next);
      if (type !== "place" && formRef.current?.reportValidity()) onSearch(next);
    },
  });

  const start = parseDateOnly(search.check_in);
  const end = parseDateOnly(search.check_out);
  const dateLabel = start && end ? shortDate.formatRange(start, end) : "Any dates";
  const adults = Number(search.adults);
  const children = Number(search.children);
  const guests = adults + children;
  const showMenu = isOpen && !busy && items.length > 0;

  useLayoutEffect(() => {
    if (!showMenu) return;
    const form = formRef.current;
    const hero = form.closest("#trip-search");
    function fitSuggestions() {
      const panelTop = form.getBoundingClientRect().bottom + 8;
      const boundary = Math.min(window.innerHeight, hero?.getBoundingClientRect().bottom ?? window.innerHeight);
      setSuggestionHeight(Math.max(0, Math.min(240, Math.floor(boundary - panelTop - 12))));
    }
    fitSuggestions();
    const observer = new ResizeObserver(fitSuggestions);
    observer.observe(form);
    if (hero) observer.observe(hero);
    window.addEventListener("resize", fitSuggestions);
    window.addEventListener("scroll", fitSuggestions, { passive: true });
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", fitSuggestions);
      window.removeEventListener("scroll", fitSuggestions);
    };
  }, [showMenu]);

  return (
    <Popover.Root>
    <Popover.Anchor asChild>
    <form
      ref={formRef}
      aria-label={inHeader ? "Navbar search" : "Find stays"}
      data-navbar-search={inHeader ? "" : undefined}
      className={`relative mx-auto text-left ${inHeader ? "w-fit max-w-full motion-safe:animate-in motion-safe:fade-in motion-safe:duration-200" : "mt-8 max-w-4xl sm:mt-10"}`}
      onSubmit={(event) => {
        event.preventDefault();
        closeMenu();
        onSearch(search);
      }}
    >
      {handoffRef && <span ref={handoffRef} aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 h-px" />}
      <fieldset disabled={busy} className={inHeader
        ? `grid h-11 min-w-0 grid-cols-[minmax(0,7.5rem)_auto_auto_auto] items-center rounded-full p-1 md:grid-cols-[minmax(0,9rem)_auto_auto_auto] ${navbarGlass}`
        : `grid min-w-0 grid-cols-2 gap-y-1 rounded-[1.75rem] p-2 sm:grid-cols-[repeat(3,minmax(0,1fr))_auto] sm:items-center sm:gap-y-0 ${glass}`}>
        <div className={inHeader ? "flex min-w-0 items-center gap-1.5 rounded-full pl-2 pr-1 sm:pl-3" : "col-span-2 flex min-w-0 items-center gap-3 rounded-2xl px-3 py-2 focus-within:bg-white/10 sm:col-span-1 sm:px-4"}>
          <MapPin aria-hidden="true" className={inHeader ? "hidden size-4 shrink-0 text-earth md:block" : "size-5 shrink-0 text-sand"} />
          <div className="min-w-0 flex-1">
            <label {...getLabelProps()} className={inHeader ? "sr-only" : "block text-xs font-semibold text-linen/85"}>Destination or stay</label>
            <input {...getInputProps({ onFocus: openMenu })}
              aria-expanded={showMenu}
              maxLength={160}
              placeholder="Where to?"
              className={inHeader ? "w-full truncate rounded-sm bg-transparent py-1 text-sm font-semibold text-ink outline-none placeholder:text-ink/75 focus-visible:ring-1 focus-visible:ring-earth" : "w-full rounded-sm bg-transparent py-0.5 text-sm text-linen outline-none placeholder:text-linen/80"}
            />
          </div>
        </div>
          <Popover.Trigger type="button" aria-label={inHeader ? `Dates, ${dateLabel}` : undefined} className={inHeader ? `${navbarField} ${fieldDivider} before:bg-earth/25` : `relative flex min-w-0 items-center gap-3 rounded-xl px-3 py-2 text-left hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-sand sm:px-4 sm:before:block ${fieldDivider} before:hidden`}>
            <CalendarDays aria-hidden="true" className={inHeader ? "size-4 shrink-0" : "size-5 shrink-0 text-sand"} />
            {inHeader ? <span className="hidden whitespace-nowrap text-xs font-semibold text-ink md:inline">{dateLabel}</span> : <span><span className="block text-xs font-semibold text-linen/85">Dates</span><span className="text-sm">{dateLabel}</span></span>}
          </Popover.Trigger>
          <Popover.Portal>
            <Popover.Content side="bottom" align="center" avoidCollisions={inHeader} collisionPadding={12} sideOffset={10} aria-label="Select travel dates"
              onOpenAutoFocus={(event) => {
                event.preventDefault();
                event.currentTarget.focus({ preventScroll: true });
              }}
              className={`${popupLayer} max-h-[var(--radix-popover-content-available-height)] w-[min(calc(100vw-24px),22rem)] overflow-y-auto p-1.5 md:w-[44rem] md:p-3 ${popupSurface}`}>
              <DateRangePicker singleMonth minDate={new Date()} value={start && end ? { start, end } : null}
                presets={DEFAULT_DATE_RANGE_PRESETS.slice(0, 1)}
                className="border-0 bg-transparent p-1 shadow-none [--card:#ffffff0c] [--foreground:#faf8f5] [--muted-foreground:#dfd1c3] [--primary:#e4d6c5] [--primary-foreground:#31231d] [--secondary:#ffffff26] sm:p-1"
                classNames={{
                  week: "h-7 min-[380px]:h-7 md:h-8",
                  day: "size-7 text-xs min-[380px]:size-7 md:size-8 md:text-sm",
                  titleBar: "hidden",
                  root: "md:grid md:grid-cols-[minmax(0,1fr)_7rem] md:items-center md:gap-4",
                  calendar: "bg-transparent px-2 py-0 shadow-none sm:px-2 md:grid md:grid-cols-[minmax(0,1fr)_16rem] md:gap-x-5 md:px-2",
                  header: "border-white/15 pb-1 md:col-start-1 md:row-span-2 md:self-center md:border-b-0 md:border-r md:pr-4",
                  label: "text-linen/70",
                  monthNav: "pt-0 md:col-start-2 md:row-start-1",
                  months: "mt-1 md:col-start-2 md:row-start-2 md:mt-2",
                  actions: "flex items-center gap-2 px-2 pt-1.5 md:items-stretch md:border-l md:border-white/15 md:flex-col md:pl-4 md:pr-0 md:pt-0",
                  presets: "p-0",
                  presetButton: "h-9 border-white/30 bg-white/10 px-3 text-linen",
                }}
                actions={<Popover.Close className="h-9 flex-1 rounded-full border border-white/40 bg-white/20 px-4 text-sm font-semibold text-linen hover:bg-white/30 md:flex-none">Done</Popover.Close>}
                onValueChange={(range) => onChange({
                  check_in: toDateOnly(range?.start) ?? "",
                  check_out: toDateOnly(range?.end) ?? "",
                })}
              />
            </Popover.Content>
          </Popover.Portal>
        <Popover.Root>
          <Popover.Trigger type="button" aria-label={inHeader ? `Guests, ${guests || "add guests"}` : undefined} className={inHeader ? `${navbarField} ${fieldDivider} before:bg-earth/25` : `relative flex min-w-0 items-center gap-3 rounded-xl px-3 py-2 text-left hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-sand sm:px-4 ${fieldDivider}`}>
            <UsersRound aria-hidden="true" className={inHeader ? "size-4 shrink-0" : "size-5 shrink-0 text-sand"} />
            {inHeader ? <span className="hidden whitespace-nowrap text-xs font-semibold text-ink md:inline">{guests || "Guests"}</span> : <span><span className="block text-xs font-semibold text-linen/85">Guests</span><span className="text-sm">{guests ? `${guests} ${guests === 1 ? "guest" : "guests"}` : "Add guests"}</span></span>}
          </Popover.Trigger>
          <Popover.Portal>
            <Popover.Content sideOffset={10} collisionPadding={12} aria-label="Choose guests" className={`${popupLayer} w-64 max-w-[calc(100vw-24px)] divide-y divide-white/15 px-4 ${popupSurface}`}>
              {[
                { label: "Adults", key: "adults", count: adults, min: children > 0 ? 1 : 0 },
                { label: "Children", key: "children", count: children, min: 0 },
              ].map(({ label, key, count, min }) => (
                <div key={key} className="flex items-center justify-between gap-3 py-3 text-sm font-medium">
                  {label}
                  <div className="flex items-center gap-2">
                    <button type="button" aria-label={`Remove ${key === "adults" ? "adult" : "child"}`} disabled={count <= min}
                      className={counterButton} onClick={() => onChange({ [key]: String(count - 1) })}><Minus className="size-4" /></button>
                    <output aria-label={label} className="w-6 text-center tabular-nums">{count}</output>
                    <button type="button" aria-label={`Add ${key === "adults" ? "adult" : "child"}`}
                      className={counterButton} onClick={() => onChange({
                        [key]: String(count + 1),
                        ...(key === "children" && !adults ? { adults: "1" } : {}),
                      })}><Plus className="size-4" /></button>
                  </div>
                </div>
              ))}
            </Popover.Content>
          </Popover.Portal>
        </Popover.Root>
        <button type="submit" aria-label={inHeader ? "Search stays" : undefined} className={inHeader
          ? "ml-1 grid size-8 place-items-center rounded-full border border-white/50 bg-linear-to-b from-neutral-500/80 to-neutral-800/90 text-white shadow-[inset_0_1px_0_#ffffff48] focus-visible:outline-2 focus-visible:outline-earth disabled:opacity-60"
          : "col-span-2 inline-flex min-h-11 items-center justify-center gap-2 rounded-full border border-white/45 bg-linear-to-b from-white/25 to-white/8 px-5 text-sm font-bold whitespace-nowrap text-white shadow-[inset_0_1px_0_#ffffff38] transition-colors hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sand disabled:opacity-70 sm:col-span-1"}>
          <Search className="size-4" aria-hidden="true" />
          {!inHeader && (busy ? "Searching…" : "Search stays")}
        </button>
      </fieldset>

      <ul {...getMenuProps()} hidden={!showMenu} style={{ maxHeight: suggestionHeight }}
        className={query
          ? `${popupPosition} max-w-xl overflow-y-auto overscroll-y-contain px-4 py-3 ${popupSurface}`
          : `${popupPosition} flex snap-x snap-proximity scroll-px-4 gap-2 overflow-x-auto overscroll-x-contain px-4 py-3 [scrollbar-color:#c9b99a_transparent] [scrollbar-width:thin] ${popupSurface}`}
      >
        {showMenu && items.map((item, index) => {
          const active = index === highlightedIndex;
          return (
            <li key={`${item.type}-${item.id}`} {...getItemProps({ item, index })}
              className={query
                ? `flex min-h-11 cursor-pointer items-center gap-3 rounded-xl px-3 py-2 text-sm ${active ? "bg-white/15" : ""}`
                : `relative isolate flex aspect-[1.65] w-[43%] shrink-0 snap-start cursor-pointer items-end overflow-hidden rounded-xl bg-earth p-3 text-sm font-bold sm:w-[31%] md:w-[23%] ${active ? "ring-2 ring-sand" : ""}`}
            >
              {!query ? (
                <>
                  {item.image && <ListingImage src={item.image} alt="" loading="lazy" className="absolute inset-0 -z-20 size-full object-cover" />}
                  <span aria-hidden="true" className="absolute inset-0 -z-10 bg-linear-to-t from-black/80 to-transparent" />
                  {item.label}
                </>
              ) : item.type === "all" ? (
                <><Search aria-hidden="true" className="size-4 shrink-0" /><span className="min-w-0 break-words">Search all stays for “{item.label}”</span><ArrowUpRight aria-hidden="true" className="ml-auto size-4 shrink-0" /></>
              ) : (
                <>
                  {item.type === "stay" && item.image
                    ? <ListingImage src={item.image} alt="" className="size-10 shrink-0 rounded-md object-cover" />
                    : <MapPin aria-hidden="true" className="size-4 shrink-0 text-sand" />}
                  <span className="min-w-0 break-words">
                    <span className="block font-semibold">{item.label}</span>
                    <span className="text-xs text-linen/75">{item.type === "place" ? "Destination" : item.location || "Stay"}</span>
                  </span>
                </>
              )}
            </li>
          );
        })}
      </ul>
    </form>
    </Popover.Anchor>
    </Popover.Root>
  );
}
