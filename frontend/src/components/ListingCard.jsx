import { Tag } from "lucide-react";
import { Link } from "react-router-dom";

import { formatAmount, formatPrice } from "../format";
import ListingImage from "./ListingImage";

export default function ListingCard({ listing, search = "", stayNights = 0, requestedGuests }) {
  const location = [listing.location, listing.country]
    .filter(Boolean)
    .join(", ");

  return (
    <Link to={{ pathname: `/listings/${listing.id}`, search }} className="group block">
      <div className="relative aspect-square overflow-hidden rounded-2xl bg-clay">
        <ListingImage
          loading="lazy"
          src={listing.image_url}
          alt={listing.title || "EazyInvites listing"}
          className="h-full w-full object-cover transition duration-500 group-hover:scale-105"
        />
        <span className="absolute left-3 top-3 inline-flex items-center gap-1 rounded-full bg-black/70 px-3 py-1 text-[10px] font-semibold uppercase tracking-[0.12em] text-white backdrop-blur">
          <Tag className="size-3" />
          {listing.category || "Uncategorized"}
        </span>
      </div>

      <div className="pt-2.5">
        <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-umber">
          {location || "Location unavailable"}
        </p>
        <h3 className="mt-1 font-display text-base font-bold leading-snug text-earth">
          {listing.title || "Untitled stay"}
        </h3>
        {requestedGuests && listing.max_guests == null && (
          <p className="mt-1 text-xs font-medium text-ink/75">Capacity unconfirmed</p>
        )}
        <p className="mt-0.5 text-sm font-medium text-earth">
          {formatPrice(listing.price)}
          {stayNights > 0 && Number.isFinite(listing.price) && (
            <span className="mt-1 block text-xs text-umber">
              {formatAmount(listing.price * stayNights)} for {stayNights}{" "}
              {stayNights === 1 ? "night" : "nights"}
            </span>
          )}
        </p>
      </div>
    </Link>
  );
}
