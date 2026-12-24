import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

test("seeded catalogue photo is a frontend PNG", async () => {
  const image = await readFile(
    new URL("../public/images/manali.png", import.meta.url),
  );
  assert.equal(image.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
});


test("listing HTML contains escaped social metadata before React starts", async () => {
  const { listingHtml } = await import("../scripts/listing-pages.js");
  const template = await readFile(new URL("../index.html", import.meta.url), "utf8");
  const id = "64b000000000000000000001";
  const html = listingHtml(template, { id, title: "Villa <A>", image_url: "/images/a.jpg" });
  assert(html.includes("<title>Villa &lt;A&gt; | EazyInvites</title>"));
  assert(html.includes('property="og:url" content="https://eazyinvites.in/listings/' + id));
  assert(html.includes('https://eazyinvites.in/images/a.jpg'));
});
