import { lazy, Suspense } from "react";

const MapCanvas = lazy(() => import("./MapCanvas"));

function mapCoordinates(geometry) {
  if (
    geometry?.type !== "Point" ||
    !Array.isArray(geometry.coordinates) ||
    geometry.coordinates.length !== 2
  ) {
    return null;
  }
  return geometry.coordinates;
}

export default function ListingMap({ geometry, location, locationPrecision }) {
  const coordinates = mapCoordinates(geometry);
  return (
    <section className="mt-10">
      <h2 className="font-display text-xl font-bold text-ink">
        Where you'll be
      </h2>
      <p className="mt-1 text-sm text-umber">
        {location || "Location unavailable"}
      </p>

      {coordinates ? (
        <Suspense
          fallback={
            <div className="mt-4 h-[28rem] animate-pulse rounded-3xl bg-clay" />
          }
        >
          <MapCanvas
            coordinates={coordinates}
            location={location}
            locationPrecision={locationPrecision}
          />
        </Suspense>
      ) : (
        <p className="mt-4 rounded-3xl border border-clay bg-clay/40 px-6 py-8 text-center text-sm text-umber">
          This stay does not have a map location yet.
        </p>
      )}
    </section>
  );
}
