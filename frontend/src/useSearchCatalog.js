import { useEffect, useMemo, useState } from "react";
import Fuse from "fuse.js";
import { searchListings } from "./api";

function buildSearchCatalog(listings) {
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
}

export function useSearchCatalog(listings, query, pageSize) {
  const [matches, setMatches] = useState([]);
  useEffect(() => {
    setMatches([]);
    if (!query.trim() || listings.length <= pageSize) return;
    let active = true;
    const timer = setTimeout(() => {
      searchListings({ q: query, limit: pageSize })
        .then((rows) => { if (active) setMatches(rows); })
        .catch(() => {}); // Local suggestions remain usable.
    }, 250);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [listings, query, pageSize]);
  return useMemo(() => {
    const unique = new Map([...listings, ...matches].map((row) => [row.id, row]));
    return buildSearchCatalog(unique.values());
  }, [listings, matches]);
}
