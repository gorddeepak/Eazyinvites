import { AMENITY_CATEGORIES, AMENITY_KEYS } from "../amenities";

const labelClass =
  "block text-[10px] font-bold uppercase tracking-[0.16em] text-umber";

export default function AmenitiesEditor({
  value,
  onToggle,
  disabled = false,
}) {
  const selected = AMENITY_KEYS.filter((key) => value[key]).length;

  return (
    <section aria-labelledby="amenities-heading">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className={labelClass} id="amenities-heading">
          Amenities
        </span>
        <span className="text-xs font-semibold text-umber">
          {selected} selected
        </span>
      </div>
      <p className="mt-1 text-xs text-umber">
        Let guests know what your property offers. Select all amenities
        available at your property.
      </p>

      <div className="mt-4 space-y-5">
        {AMENITY_CATEGORIES.map((category) => (
          <fieldset key={category.key}>
            <legend className="text-xs font-bold tracking-[0.08em] text-earth uppercase">
              {category.label}
            </legend>
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              {category.amenities.map((amenity) => {
                const Icon = amenity.icon;
                const checked = Boolean(value[amenity.key]);
                return (
                  <label
                    key={amenity.key}
                    className="flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-clay bg-linen px-3 py-2.5 transition hover:border-sand has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-60"
                  >
                    <span className="flex min-w-0 items-center gap-2.5">
                      <Icon
                        aria-hidden="true"
                        className="size-4 shrink-0 text-earth/70"
                      />
                      <span className="truncate text-sm text-earth">
                        {amenity.label}
                      </span>
                    </span>
                    <span className="relative inline-flex shrink-0">
                      <input
                        type="checkbox"
                        className="peer sr-only"
                        checked={checked}
                        disabled={disabled}
                        onChange={(event) =>
                          onToggle(amenity.key, event.target.checked)
                        }
                      />
                      <span
                        aria-hidden="true"
                        className="block h-6 w-11 rounded-full bg-clay transition peer-checked:bg-earth peer-focus-visible:ring-3 peer-focus-visible:ring-earth/30 peer-disabled:opacity-50"
                      />
                      <span
                        aria-hidden="true"
                        className="pointer-events-none absolute top-0.5 left-0.5 size-5 rounded-full bg-white shadow transition peer-checked:translate-x-5"
                      />
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        ))}
      </div>
    </section>
  );
}
