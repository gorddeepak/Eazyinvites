import { useEffect, useRef, useState } from "react";
import {
  GPUInitializationError,
  Map,
  Marker,
  NavigationControl,
  setWorkerUrl,
} from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import "maplibre-gl/dist/maplibre-gl.css";

import { getConfig } from "../api";

// MapLibre 6 is ESM-only and needs an explicit worker URL when bundled.
setWorkerUrl(workerUrl);

// The MapTiler key is the public key returned by GET /api/config.
let configPromise = null;

function loadMapKey() {
  if (!configPromise) {
    configPromise = getConfig().catch((error) => {
      configPromise = null;
      throw error;
    });
  }
  return configPromise;
}

export default function MapCanvas({
  coordinates,
  location,
  locationPrecision,
}) {
  const containerRef = useRef(null);
  const [keyStatus, setKeyStatus] = useState("loading");
  const [key, setKey] = useState(null);
  const [mapFailed, setMapFailed] = useState(false);

  const longitude = coordinates ? coordinates[0] : null;
  const latitude = coordinates ? coordinates[1] : null;

  useEffect(() => {
    let active = true;

    loadMapKey()
      .then((config) => {
        if (!active) return;
        setKey(config.maptiler_key || null);
        setKeyStatus("ready");
      })
      .catch(() => {
        if (!active) return;
        setKeyStatus("unavailable");
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!key || longitude === null || latitude === null) {
      return undefined;
    }

    let map;
    try {
      map = new Map({
        container: containerRef.current,
        style: `https://api.maptiler.com/maps/streets/style.json?key=${encodeURIComponent(
          key,
        )}`,
        center: [longitude, latitude],
        zoom: 9,
      });
    } catch (error) {
      if (error instanceof GPUInitializationError) {
        setMapFailed(true);
        return undefined;
      }
      throw error;
    }

    map.addControl(new NavigationControl(), "top-right");
    new Marker().setLngLat([longitude, latitude]).addTo(map);
    map.on("error", () => {
      if (!map.loaded()) {
        setMapFailed(true);
      }
    });

    return () => map.remove();
  }, [key, longitude, latitude]);

  let placeholder = "Loading map…";
  if (keyStatus === "unavailable") {
    placeholder = "The map is unavailable right now.";
  } else if (keyStatus === "ready" && !key) {
    placeholder = "The map is not configured for this site.";
  }

  return (
    <div className="relative mt-4">
      <div
        ref={containerRef}
        aria-label={`Map showing ${location || "the listing location"}`}
        className="h-[28rem] overflow-hidden rounded-3xl border border-clay"
      />
      {(!key || mapFailed) && (
        <p className="absolute inset-0 flex items-center justify-center rounded-3xl bg-clay/80 px-6 text-center text-sm text-umber">
          {mapFailed ? "The map could not be loaded." : placeholder}
        </p>
      )}
      {locationPrecision === "approximate" && (
        <p className="mt-2 text-xs text-umber">
          Approximate location. Exact property location may vary.
        </p>
      )}
    </div>
  );
}
