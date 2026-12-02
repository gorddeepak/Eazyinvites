import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Images, X } from "lucide-react";

import ListingImage from "./ListingImage";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "./ui/dialog";

function usablePhotos(images, fallbackUrl) {
  const photos = (Array.isArray(images) ? images : []).filter(
    (image) => image && typeof image.url === "string" && image.url,
  );

  if (photos.length > 0) {
    return photos;
  }
  if (typeof fallbackUrl === "string" && fallbackUrl) {
    return [{ url: fallbackUrl }];
  }
  return [];
}

function desktopGridClass(count) {
  if (count === 1) {
    return "grid-cols-1 grid-rows-1";
  }
  if (count === 2) {
    return "grid-cols-2 grid-rows-1";
  }
  if (count === 3) {
    return "grid-cols-3 grid-rows-2";
  }
  if (count === 4) {
    return "grid-cols-2 grid-rows-2";
  }
  return "grid-cols-4 grid-rows-2";
}

function desktopPhotoClass(index, count) {
  if (count === 3 && index === 0) {
    return "col-span-2 row-span-2";
  }
  if (count >= 5 && index === 0) {
    return "col-span-2 row-span-2";
  }
  return "";
}

export default function ListingGallery({ images, fallbackUrl, title }) {
  const photos = usablePhotos(images, fallbackUrl);
  const [viewerOpen, setViewerOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const [carouselIndex, setCarouselIndex] = useState(0);
  const touchStartX = useRef(null);

  useEffect(() => {
    if (!viewerOpen) {
      return undefined;
    }

    function handleKeyDown(event) {
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        setActiveIndex((current) =>
          current === 0 ? photos.length - 1 : current - 1,
        );
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        setActiveIndex((current) =>
          current === photos.length - 1 ? 0 : current + 1,
        );
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [viewerOpen, photos.length]);

  if (photos.length === 0) {
    return (
      <div className="mt-6 aspect-[16/9] overflow-hidden rounded-3xl bg-clay">
        <ListingImage
          src={null}
          alt={title}
          className="h-full w-full object-cover"
        />
      </div>
    );
  }

  function openViewer(index) {
    setActiveIndex(index);
    setViewerOpen(true);
  }

  function moveViewer(step) {
    setActiveIndex((current) => {
      const next = current + step;
      if (next < 0) {
        return photos.length - 1;
      }
      if (next >= photos.length) {
        return 0;
      }
      return next;
    });
  }

  function handleCarouselScroll(event) {
    const element = event.currentTarget;
    let nearest = 0;
    let smallest = Number.POSITIVE_INFINITY;

    Array.from(element.children).forEach((child, index) => {
      const distance = Math.abs(child.offsetLeft - element.scrollLeft);
      if (distance < smallest) {
        smallest = distance;
        nearest = index;
      }
    });

    setCarouselIndex(nearest);
  }

  function handleTouchStart(event) {
    touchStartX.current = event.touches[0]?.clientX ?? null;
  }

  function handleTouchEnd(event) {
    if (touchStartX.current === null) {
      return;
    }
    const endX = event.changedTouches[0]?.clientX ?? touchStartX.current;
    const distance = endX - touchStartX.current;
    touchStartX.current = null;
    if (Math.abs(distance) > 50) {
      moveViewer(distance > 0 ? -1 : 1);
    }
  }

  const currentPhoto = photos[activeIndex] || photos[0];

  return (
    <>
      {/* Desktop Airbnb-style grid */}
      <div className="relative mt-6 hidden overflow-hidden rounded-3xl md:block">
        <div
          className={`grid aspect-[2/1] gap-2 ${desktopGridClass(photos.length)}`}
        >
          {photos.slice(0, 5).map((photo, index) => (
            <button
              key={`${photo.id || photo.url}-${index}`}
              type="button"
              onClick={() => openViewer(index)}
              aria-label={`Open photo ${index + 1} of ${photos.length}`}
              className={`group relative overflow-hidden bg-clay focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-earth ${desktopPhotoClass(
                index,
                photos.length,
              )}`}
            >
              <ListingImage
                src={photo.url}
                alt={`${title || "Listing"} photo ${index + 1}`}
                className="h-full w-full object-cover transition duration-500 group-hover:scale-[1.02]"
              />
            </button>
          ))}
        </div>

        {photos.length > 1 && (
          <span className="pointer-events-none absolute top-4 right-4 rounded-full bg-black/70 px-3 py-1.5 text-xs font-semibold text-white backdrop-blur">
            {photos.length} photos
          </span>
        )}

        {photos.length > 5 && (
          <button
            type="button"
            onClick={() => openViewer(0)}
            className="absolute right-4 bottom-4 inline-flex items-center gap-2 rounded-full border border-ink/20 bg-white/90 px-4 py-2 text-xs font-semibold text-ink shadow-sm transition hover:bg-white"
          >
            <Images className="size-4" />
            Show all photos
          </button>
        )}
      </div>

      {/* Mobile swipeable carousel */}
      <div className="relative mt-6 overflow-hidden rounded-3xl bg-clay md:hidden">
        <div
          className="no-scrollbar flex snap-x snap-mandatory overflow-x-auto"
          onScroll={handleCarouselScroll}
        >
          {photos.map((photo, index) => (
            <button
              key={`${photo.id || photo.url}-${index}`}
              type="button"
              onClick={() => openViewer(index)}
              aria-label={`Open photo ${index + 1} of ${photos.length}`}
              className="aspect-[4/3] w-full shrink-0 snap-center overflow-hidden"
            >
              <ListingImage
                src={photo.url}
                alt={`${title || "Listing"} photo ${index + 1}`}
                className="h-full w-full object-cover"
              />
            </button>
          ))}
        </div>

        <span className="pointer-events-none absolute right-3 bottom-3 rounded-full bg-black/70 px-3 py-1 text-xs font-semibold text-white">
          {carouselIndex + 1} / {photos.length}
        </span>
      </div>

      <Dialog open={viewerOpen} onOpenChange={setViewerOpen}>
        <DialogContent
          showCloseButton={false}
          className="block h-[100dvh] w-screen max-w-none rounded-none border-0 bg-black/95 p-0 text-white shadow-none"
        >
          <DialogTitle className="sr-only">
            {title || "Listing"} photos
          </DialogTitle>
          <DialogDescription className="sr-only">
            Use the previous and next controls, or the left and right arrow keys,
            to move between photos. Press Escape to close.
          </DialogDescription>

          <div
            className="relative flex h-full w-full items-center justify-center"
            onTouchStart={handleTouchStart}
            onTouchEnd={handleTouchEnd}
          >
            <ListingImage
              src={currentPhoto.url}
              alt={`${title || "Listing"} photo ${activeIndex + 1}`}
              className="max-h-[82dvh] max-w-[92vw] object-contain"
            />

            <DialogClose
              className="absolute top-4 right-4 inline-grid size-11 place-items-center rounded-full bg-white/10 text-white transition hover:bg-white/20 focus-visible:ring-3 focus-visible:ring-white/50 focus-visible:outline-none"
              aria-label="Close photo viewer"
            >
              <X className="size-5" />
            </DialogClose>

            {photos.length > 1 && (
              <>
                <button
                  type="button"
                  onClick={() => moveViewer(-1)}
                  aria-label="Previous photo"
                  className="absolute left-3 top-1/2 inline-grid size-11 -translate-y-1/2 place-items-center rounded-full bg-white/10 text-white transition hover:bg-white/20 sm:left-6"
                >
                  <ChevronLeft className="size-6" />
                </button>
                <button
                  type="button"
                  onClick={() => moveViewer(1)}
                  aria-label="Next photo"
                  className="absolute right-3 top-1/2 inline-grid size-11 -translate-y-1/2 place-items-center rounded-full bg-white/10 text-white transition hover:bg-white/20 sm:right-6"
                >
                  <ChevronRight className="size-6" />
                </button>
              </>
            )}

            <span className="absolute bottom-5 left-1/2 -translate-x-1/2 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-white">
              {activeIndex + 1} / {photos.length}
            </span>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
