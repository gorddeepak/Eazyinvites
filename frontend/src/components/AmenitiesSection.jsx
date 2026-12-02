import { useState } from "react";

import {
  AMENITY_CATEGORIES,
  AMENITY_COUNT,
  FEATURED_AMENITIES,
  configuredAmenities,
} from "../amenities";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";

function AmenityRow({ amenity, available }) {
  const Icon = amenity.icon;

  return (
    <li
      className={`flex items-center gap-3 ${
        available ? "text-earth" : "text-sand"
      }`}
    >
      <Icon aria-hidden="true" className="size-6 shrink-0" />
      <span
        className={`min-w-0 text-lg ${
          available ? "" : "line-through decoration-sand/70"
        }`}
      >
        {amenity.label}
        {!available && <span className="sr-only"> (unavailable)</span>}
      </span>
    </li>
  );
}

export default function AmenitiesSection({ amenities }) {
  const [open, setOpen] = useState(false);
  const configured = configuredAmenities(amenities);

  return (
    <section aria-labelledby="amenities-heading" className="mt-8">
      <h2
        id="amenities-heading"
        className="font-display text-xl font-bold text-ink"
      >
        What this place offers
      </h2>

      {!configured ? (
        <p className="mt-2 text-sm text-sand">Amenities not provided.</p>
      ) : (
        <>
          <ul className="mt-4 grid gap-x-8 gap-y-3 sm:grid-cols-2">
            {FEATURED_AMENITIES.map((amenity) => (
              <AmenityRow
                key={amenity.key}
                amenity={amenity}
                available={configured[amenity.key]}
              />
            ))}
          </ul>

          <button
            type="button"
            onClick={() => setOpen(true)}
            className="mt-5 rounded-full border border-clay px-5 py-2 text-sm font-semibold text-earth transition hover:border-sand"
          >
            Show all {AMENITY_COUNT} amenities
          </button>

          <Dialog open={open} onOpenChange={setOpen}>
            <DialogContent className="flex max-h-[85dvh] max-w-2xl flex-col overflow-hidden">
              <DialogHeader className="pr-8">
                <DialogTitle>All amenities</DialogTitle>
                <DialogDescription>
                  {AMENITY_COUNT} amenities in this catalogue. Crossed-out items
                  are not available at this stay.
                </DialogDescription>
              </DialogHeader>

              <div className="-mr-2 min-h-0 flex-1 overflow-y-auto pr-2">
                <div className="space-y-6">
                  {AMENITY_CATEGORIES.map((category) => (
                    <section key={category.key}>
                      <h3 className="text-[10px] font-bold tracking-[0.16em] text-sand uppercase">
                        {category.label}
                      </h3>
                      <ul className="mt-2 grid gap-x-8 gap-y-2 sm:grid-cols-2">
                        {category.amenities.map((amenity) => (
                          <AmenityRow
                            key={amenity.key}
                            amenity={amenity}
                            available={configured[amenity.key]}
                          />
                        ))}
                      </ul>
                    </section>
                  ))}
                </div>
              </div>
            </DialogContent>
          </Dialog>
        </>
      )}
    </section>
  );
}
