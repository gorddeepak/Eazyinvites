import { chromium } from "playwright";
import assert from "node:assert/strict";
import { preview } from "vite";

const server = await preview({
  preview: { port: 4293, host: "127.0.0.1", strictPort: true },
});
let browser;
try {
  browser = await chromium.launch({
    channel: process.env.BROWSER_CHANNEL,
    headless: true,
  });
  for (const mobile of [false, true]) {
    const page = await browser.newPage({
      viewport: mobile
        ? { width: 390, height: 844 }
        : { width: 1360, height: 920 },
      timezoneId: mobile ? "America/Los_Angeles" : "Asia/Kolkata",
    });
    page.setDefaultTimeout(12000);
    await page.clock.setFixedTime(new Date("2026-10-01T02:00:00Z"));
    const firstRequest = Promise.withResolvers();
    const releaseFirst = Promise.withResolvers();
    const secondId = "64b000000000000000000002";
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    let ranges = [],
      logged = true;
    const home = "http://127.0.0.1:4293",
      id = "64b000000000000000000001";
    const listing = {
      id,
      title: "Seaside cabin",
      description: "Lovely home",
      country: "India",
      category: "Houseboat",
      max_guests: 5,
      price: 2000,
      location: "Goa",
      image_url: null,
      images: [],
      owner: { id: "2", username: "host" },
    };
    const user = { id: "3", username: "guest", email: "guest@example.com" };
    const calls = [];
    const bookingRequests = [];
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url()),
        path = url.pathname;
      if (url.origin !== home) return route.abort();
      if (!path.startsWith("/api/")) return route.continue();
      calls.push(path + url.search);
      const send = (json, status = 200) => route.fulfill({ status, json });
      if (path.endsWith("/auth/me")) return logged ? send(user) : send({}, 401);
      if (path.endsWith("/auth/login")) {
        logged = true;
        return send(user);
      }
      if (path.endsWith("/availability")) {
        ranges.push(url.search);
        return send({ unavailable_ranges: [] });
      }
      if (path.endsWith("/bookings") && route.request().method() === "POST") {
        const request = route.request().postDataJSON();
        bookingRequests.push(request);
        if (bookingRequests.length === 1) {
          logged = false;
          return send({ detail: "Expired" }, 401);
        }
        if (bookingRequests.length === 2) return send({ detail: "Try again" }, 503);
        return send({
          ...request, status: "pending", id: "request-1",
          total_nights: 4, total_amount: 8000,
        }, 201);
      }
      if (path.endsWith("/host/listings"))
        return send([
          listing,
          { ...listing, id: secondId, title: "Hill villa" },
        ]);
      if (path.endsWith("/" + id + "/blocked-dates")) {
        firstRequest.resolve();
        await releaseFirst.promise;
        return send({ detail: "Old property unavailable" }, 503);
      }
      if (path.endsWith("/listings/" + id)) return send(listing);
      if (path.endsWith("/search") && url.searchParams.get("q") === "many") {
        assert.equal(url.searchParams.get("limit"), "25");
        const offset = Number(url.searchParams.get("offset"));
        return send(Array.from({ length: 25 - offset }, (_, i) => ({
          ...listing, id: String(offset + i), title: "Property " + (offset + i),
        })));
      }
      if (path.endsWith("/listings") || path.endsWith("/search"))
        return send([listing]);
      if (path.endsWith("/config")) return send({});
      return send([]);
    });
    try {
      await page.goto(
        home +
          "/?q=Goa&adults=2&check_in=2027-05-01&check_out=2027-05-05&sort=ascending#all-stays",
      );
      await page
        .getByRole("link", { name: /Seaside cabin/ })
        .first()
        .click();
      const book = page.getByRole("button", { name: "Request to book" });
      await book.waitFor();
      await page.waitForFunction(() =>
        document.querySelector("button[type=submit]:not(:disabled)"),
      );
      assert(ranges.some((q) => q.includes("2027-05-01")));
      assert.equal(await page.title(), "Seaside cabin | EazyInvites");
      await page.goBack();
      await page
        .getByRole("heading", { name: "Stays that match your search" })
        .waitFor();
      assert.equal(
        await page.getByLabel("Sort stays").inputValue(),
        "ascending",
      );
      await page
        .getByRole("link", { name: /Seaside cabin/ })
        .first()
        .click();
      await page.locator("#guest-phone").fill("1234567890");
      await book.click();
      await page.getByText("Sign in to book", { exact: true }).click();
      await page.locator("#username").fill("guest");
      await page.locator("#password").fill("test-password");
      await page
        .getByRole("button", { name: /sign in|log in/i })
        .last()
        .click();
      await book.waitFor();
      assert(
        page.url().includes("guests=2") &&
          page.url().includes("check_in=2027-05-01"),
      );
      // A failed response must not turn the retry into a second request.
      await page.locator("#guest-phone").fill("1234567890");
      await book.click();
      await page.getByText("Try again", { exact: true }).first().waitFor();
      await book.click();
      await page.getByText("Request sent", { exact: true }).waitFor();
      assert(bookingRequests[1].request_id);
      assert.deepEqual(bookingRequests[2], bookingRequests[1]);
      assert.equal(bookingRequests[1].guests, 2);
      await page.goto(home + "/host/dashboard");
      await page.getByText("Selected property", { exact: true }).waitFor();
      // The first property responds after the second has finished loading.
      await Promise.race([
        firstRequest.promise,
        new Promise((_, reject) =>
          setTimeout(
            () => reject(new Error("Missing host request")),
            10000,
          ).unref(),
        ),
      ]);
      await page.getByLabel("Switch property").selectOption(secondId);
      const metrics = page.getByText("Metrics are for Hill villa only.");
      await metrics.waitFor();
      const oldResponse = page.waitForResponse((r) =>
        r.url().includes(id + "/blocked-dates"),
      );
      releaseFirst.resolve();
      await (await oldResponse).finished();
      await page.evaluate(
        () =>
          new Promise((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(resolve)),
          ),
      );
      assert(await metrics.isVisible());
      assert.equal(
        await page.getByLabel("Switch property").inputValue(),
        secondId,
      );
      await page.goto(home + "/listings/new");
      await page.locator("#title").waitFor();
      await page.goto(home + "/?q=many#all-stays");
      const pages = page.getByRole("navigation", { name: "Stay pages" });
      await pages.getByText("Next").click();
      await page.getByText("Property 24", { exact: true }).waitFor();
      assert(page.url().includes("page=2"));
      assert(await pages.getByText("Next").isDisabled());
      await page.goBack();
      await page.getByText("Property 0", { exact: true }).waitFor();
      assert.deepEqual(errors, []);
      console.log("passed", mobile ? "mobile" : "desktop", ranges);
    } catch (e) {
      console.log(
        errors,
        calls.slice(-9),
        page.url(),
        (await page.locator("body").innerText()).slice(0, 500),
      );
      throw e;
    }
    await page.close();
  }
} finally {
  await browser?.close();
  await server.close();
}
