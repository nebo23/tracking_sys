// Specification 021-A2 tracker additions (D-122): installationProbe(capability) (H-01) and the
// opt-in Calendly continuity listener (GP-03, WA-4). Every case asserts what leaves the tracker
// at its transport boundary, what it stores and what it returns. Synthetic values only.
import assert from "node:assert/strict";
import { test } from "node:test";

import { VERSION, createTracker } from "../../src/tracker.js";
import { COLLECTOR, PUBLIC_KEY, fakeEnvironment } from "../support/fake-environment.js";

const ANALYTICS = "analytics.first_party";
const ATTRIBUTION = "attribution";
const capability = (kind) => `ipc_${kind}${"x".repeat(42)}`;
const INVITEE = "https://api.calendly.com/api/v2/scheduled_events/AAAABBBBCCCCDDDD/invitees/EEEEFFFF00001111";

function setup(config = {}, options = {}) {
  const fake = fakeEnvironment(options);
  const tracker = createTracker({ collector: COLLECTOR, publicKey: PUBLIC_KEY, ...config }, fake.environment);
  return { fake, tracker };
}

const booked = (uri = INVITEE, origin = "https://calendly.com", event = "calendly.event_scheduled") => ({
  origin,
  data: { event, payload: { event: { uri: "https://api.calendly.com/scheduled_events/AAAABBBBCCCCDDDD" }, invitee: { uri } } },
});

test("installationProbe needs no consent, sends only the capability and version, and reads no storage", async () => {
  const { fake, tracker } = setup();
  assert.deepEqual(await tracker.installationProbe(capability("P")), { status: "received" });
  const [request] = fake.requests("installation-probe");
  assert.deepEqual(JSON.parse(request.body), { capability: capability("P"), tracker_version: VERSION });
  assert.ok(!request.url.includes("ipc_"));
  assert.equal(request.credentials, "omit");
  assert.deepEqual(fake.log.storage, []);
  assert.equal(fake.log.location, 0);
  assert.equal(fake.requests("consent").length + fake.requests("events").length, 0);
  assert.deepEqual(tracker.state().purposes, []);
  assert.deepEqual(await tracker.installationProbe(capability("U")), { status: "used" });
  assert.deepEqual(await tracker.installationProbe(capability("E")), { status: "expired" });
  assert.deepEqual(await tracker.installationProbe(capability("Z")), { status: "unknown" });
  await assert.rejects(tracker.installationProbe("ipc_short"), TypeError);
  await assert.rejects(tracker.installationProbe(`ihc_${"x".repeat(43)}`), TypeError);
  tracker.destroy();
  assert.deepEqual(await tracker.installationProbe(capability("P")), { status: "unavailable" });
});

test("the Calendly listener is off unless enabled and accepts only exact-origin bookings", async () => {
  const off = setup();
  await off.tracker.grant({ [ANALYTICS]: "granted", [ATTRIBUTION]: "granted" });
  assert.equal((off.fake.listeners.window.message ?? []).length, 0);
  assert.throws(() => setup({ continuity: { typeform: true } }), TypeError);
  assert.throws(() => setup({ continuity: { calendly: "yes" } }), TypeError);

  const { fake, tracker } = setup({ continuity: { calendly: true } });
  await tracker.grant({ [ANALYTICS]: "granted", [ATTRIBUTION]: "granted" });
  for (const message of [
    booked(INVITEE, "https://calendly.com.example.test"),
    booked(INVITEE, "http://calendly.com"),
    booked(INVITEE, "https://evil.example.test"),
    booked(INVITEE, "https://calendly.com", "calendly.date_and_time_selected"),
    booked("https://calendly.com/someone/30min"),
    booked(`${INVITEE}?x=1`),
    { origin: "https://calendly.com", data: "calendly.event_scheduled" },
  ]) {
    fake.dispatch("window", "message", message);
  }
  await fake.settle();
  assert.equal(fake.requests("continuity-handoffs").length, 0);
  fake.dispatch("window", "message", booked());
  await fake.settle();
  const [request] = fake.requests("continuity-handoffs");
  const body = JSON.parse(request.body);
  assert.deepEqual(Object.keys(body).sort(), ["destination", "reference", "subject_token"]);
  assert.equal(body.destination, "calendly");
  assert.equal(body.reference, INVITEE);
  assert.ok(!request.url.includes("calendly") && !request.url.includes(body.subject_token));
  assert.ok(![...fake.store.values()].join("\n").includes("AAAABBBBCCCCDDDD"));
  assert.equal(tracker.stats().continuity_issued, 1);
});

test("no handoff is sent without an effective attribution grant", async () => {
  const { fake, tracker } = setup({ continuity: { calendly: true } });
  fake.dispatch("window", "message", booked());
  await fake.settle();
  await tracker.grant({ [ANALYTICS]: "granted" });
  fake.dispatch("window", "message", booked());
  await fake.settle();
  assert.equal(fake.requests("continuity-handoffs").length, 0);
  assert.equal(tracker.stats().continuity_unavailable, 2);
  await tracker.grant({ [ATTRIBUTION]: "granted" });
  tracker.withdraw([ATTRIBUTION]);
  fake.dispatch("window", "message", booked());
  await fake.settle();
  assert.equal(fake.requests("continuity-handoffs").length, 0);
  // After destroy() the listener is gone.
  await tracker.grant({ [ATTRIBUTION]: "granted" });
  tracker.destroy();
  assert.equal((fake.listeners.window.message ?? []).length, 0);
});
