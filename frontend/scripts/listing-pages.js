import { pathToFileURL } from "node:url";
import { mkdir, readFile, writeFile } from "node:fs/promises";

function escape(value) {
  return value.replaceAll("&", "&amp;").replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

export function listingHtml(template, card) {
  if (!/^[a-f0-9]{24}$/.test(card.id)) throw new Error("Invalid listing ID");
  const site = "https://eazyinvites.in";
  const title = (card.title || "Stay") + " | EazyInvites";
  const url = site + "/listings/" + card.id;
  const description = [card.title, card.location, card.country, card.category]
    .filter(Boolean).join(" · ") || "Explore this stay on EazyInvites.";
  const image = card.image_url && /^(https:\/\/|\/images\/)/.test(card.image_url)
    ? new URL(card.image_url, site).href : site + "/images/hero-homestay.jpg";
  const values = { title, description, url, image, "image:alt": title };
  return template.replace(/<title>.*?<\/title>/, () => "<title>" + escape(title) + "</title>")
    .replace(/(<link rel="canonical" href=")[^"]*/, (_, prefix) => prefix + url)
    .replace(/(<meta\s+(?:name|property)="(?:og:|twitter:)?([^"]+)"\s+content=")[^"]*/g,
      (tag, prefix, field) => Object.hasOwn(values, field) ? prefix + escape(values[field]) : tag);
}

if (process.env.LISTING_PAGES_API && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const template = await readFile("dist/index.html", "utf8");
  const response = await fetch(new URL("/api/listings", process.env.LISTING_PAGES_API),
    { signal: AbortSignal.timeout(15000) });
  if (!response.ok) throw new Error("Catalogue request failed " + response.status);
  for (const card of await response.json()) {
    const html = listingHtml(template, card);
    const directory = "dist/listings/" + card.id;
    await mkdir(directory, { recursive: true });
    await writeFile(directory + "/index.html", html);
  }
}
