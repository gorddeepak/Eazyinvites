import { ChevronLeft, ChevronRight, ImagePlus, Star, X } from "lucide-react";

import ListingImage from "./ListingImage";

const secondaryButtonClass =
  "rounded-full border border-clay px-5 py-2 text-sm font-semibold text-earth transition hover:border-sand disabled:cursor-not-allowed disabled:opacity-60";

const labelClass =
  "block text-[10px] font-bold uppercase tracking-[0.16em] text-sand";

export default function PropertyPhotos({
  images,
  maxImages = 10,
  uploading = false,
  uploadProgress = null,
  busy = false,
  error = "",
  onAddFiles,
  onRemove,
  onMove,
  onSetCover,
}) {
  const atLimit = images.length >= maxImages;
  const remaining = Math.max(0, maxImages - images.length);
  const disabled = busy || uploading || atLimit;

  function handleFiles(event) {
    const files = Array.from(event.target.files || []);
    // Allow choosing the same files again after a failed upload.
    event.target.value = "";
    if (files.length > 0) {
      onAddFiles(files);
    }
  }

  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className={labelClass}>Property photos</span>
        <span className="text-xs font-semibold text-sand">
          {images.length} / {maxImages}
        </span>
      </div>
      <p className="mt-1 text-xs text-sand">
        Add up to {maxImages} photos to showcase your property. Your first photo
        will be the cover image.
      </p>

      {images.length > 0 ? (
        <ul className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
          {images.map((image, index) => (
            <li
              key={image.id || image.url}
              className="overflow-hidden rounded-2xl border border-clay bg-white/70"
            >
              <div className="relative aspect-[4/3] bg-clay">
                <ListingImage
                  src={image.url}
                  alt={`Property photo ${index + 1}`}
                  className="h-full w-full object-cover"
                />
                {index === 0 ? (
                  <span className="absolute top-2 left-2 inline-flex items-center gap-1 rounded-full bg-ink/85 px-2.5 py-1 text-[10px] font-bold tracking-[0.12em] text-linen uppercase">
                    <Star className="size-3" />
                    Cover
                  </span>
                ) : (
                  <button
                    type="button"
                    onClick={() => onSetCover(index)}
                    disabled={busy || uploading}
                    className="absolute top-2 left-2 rounded-full bg-white/90 px-2.5 py-1 text-[10px] font-bold tracking-[0.12em] text-earth uppercase transition hover:bg-white disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    Make cover
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onRemove(image)}
                  disabled={busy || uploading}
                  aria-label={`Remove photo ${index + 1}`}
                  className="absolute top-2 right-2 inline-grid size-7 place-items-center rounded-full bg-white/90 text-red-700 transition hover:bg-white disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <X className="size-3.5" />
                </button>
              </div>

              <div className="flex items-center justify-between gap-1 px-2 py-1.5">
                <span className="text-[11px] font-semibold text-sand">
                  {index === 0 ? "Cover" : `Photo ${index + 1}`}
                </span>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => onMove(index, -1)}
                    disabled={busy || uploading || index === 0}
                    aria-label={`Move photo ${index + 1} left`}
                    className="inline-grid size-7 place-items-center rounded-full border border-clay text-earth transition hover:border-sand disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ChevronLeft className="size-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onMove(index, 1)}
                    disabled={busy || uploading || index === images.length - 1}
                    aria-label={`Move photo ${index + 1} right`}
                    className="inline-grid size-7 place-items-center rounded-full border border-clay text-earth transition hover:border-sand disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ChevronRight className="size-3.5" />
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <div className="mt-3 rounded-2xl border border-dashed border-clay bg-clay/30 px-4 py-10 text-center">
          <ImagePlus className="mx-auto size-6 text-sand" />
          <p className="mt-2 text-sm text-sand">No photos added yet.</p>
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-3">
        <label
          className={`${secondaryButtonClass} cursor-pointer ${
            disabled ? "cursor-not-allowed opacity-60" : ""
          }`}
        >
          <span className="inline-flex items-center gap-2">
            <ImagePlus className="size-4" />
            Add photos
          </span>
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            multiple
            className="sr-only"
            onChange={handleFiles}
            disabled={disabled}
          />
        </label>

        <span className="text-xs text-sand">
          {atLimit
            ? "You have reached the 10-photo limit."
            : `${remaining} ${remaining === 1 ? "photo" : "photos"} remaining`}
        </span>
      </div>

      {uploading && (
        <p role="status" className="mt-2 flex items-center gap-2 text-xs text-sand">
          <span
            aria-hidden="true"
            className="size-1.5 animate-pulse rounded-full bg-sand"
          />
          {uploadProgress && uploadProgress.total > 1
            ? `Uploading ${uploadProgress.current} of ${uploadProgress.total}…`
            : "Uploading photo…"}
        </p>
      )}

      <p className="mt-2 text-xs text-sand">PNG, JPEG or WebP, up to 5 MB each.</p>

      {error && (
        <p
          role="alert"
          className="mt-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
        >
          {error}
        </p>
      )}
    </div>
  );
}
