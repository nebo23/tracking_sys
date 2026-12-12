// Specification 021-A3.0 tracker addition (D-129): continuityReference(destination) asks the
// collector for a one-time form reference for the hidden field ts_ref of Tally, Typeform or
// Cal.com. Every case asserts what leaves the tracker at its transport boundary, what it stores and
// what it returns. Synthetic values only.
import assert from "node:assert/strict";
import { test } from "node:test";

import { createTracker } from "../../src/tracker.js";
import { COLLECTOR, PUBLIC_KEY, fakeEnvironment } from "../support/fake-environment.js";

const ANALYTICS = "analytics.first_party";
const ATTRIBUTION = "attribution";

function setup(options = {}) {
  const fake = fakeEnvironment(options);
  const tracker = createTracker({ collector: COLLECTOR, publicKey: PUBLIC_KEY }, fake.environment);
  return { fake, tracker };
}

const json = (status, body) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

test("a reference is requested only with effective attribution, and the token stays in the body", async () => {
  const { fake, tracker } = setup();
  assert.deepEqual(await tracker.continuityReference("tally"), { status: "blocked" });
  await tracker.grant({ [ANALYTICS]: "granted" });
  assert.deepEqual(await tracker.continuityReference("tally"), { status: "blocked" });
  assert.equal(fake.requests("continuity-references").length, 0);

  await tracker.grant({ [ATTRIBUTION]: "granted" });
  for (const destination of ["tally", "typeform", "cal_com", "clickfunnels", "manychat"]) {
    const issued = await tracker.continuityReference(destination);
    assert.equal(issued.status, "issued");
    assert.match(issued.reference, /^tsr_[A-Za-z0-9_-]{43}$/);
    assert.ok(issued.expires_at);
  }
  const requests = fake.requests("continuity-references");
  assert.equal(requests.length, 5);
  for (const request of requests) {
    const body = JSON.parse(request.body);
    assert.deepEqual(Object.keys(body).sort(), ["destination", "subject_token"]);
    assert.match(body.subject_token, /^sbj_/);
    // The token never reaches an address, and the request carries no credentials or referrer.
    assert.ok(!request.url.includes(body.subject_token) && !request.url.includes("?"));
    assert.equal(request.credentials, "omit");
    assert.equal(request.referrerPolicy, "no-referrer");
  }
  // No reference is kept in storage or navigated to.
  assert.ok(![...fake.store.values()].join("\n").includes("tsr_"));
  assert.equal(fake.log.location, 0);
  await assert.rejects(tracker.continuityReference("calendly"), TypeError);
  await assert.rejects(tracker.continuityReference("TALLY"), TypeError);
  await assert.rejects(tracker.continuityReference("MANYCHAT"), TypeError);
});

test("withdrawal, a restart or destroy during the request returns no reference", async () => {
  const { fake, tracker } = setup();
  await tracker.grant({ [ATTRIBUTION]: "granted" });
  const held = fake.hold("continuity-references");
  const pending = tracker.continuityReference("tally");
  await fake.settle();
  tracker.withdraw([ATTRIBUTION]);
  held.release();
  assert.deepEqual(await pending, { status: "unavailable" });

  await tracker.grant({ [ATTRIBUTION]: "granted" });
  const second = fake.hold("continuity-references");
  const restarted = tracker.continuityReference("cal_com");
  await fake.settle();
  tracker.restart();
  second.release();
  assert.deepEqual(await restarted, { status: "unavailable" });

  await tracker.grant({ [ATTRIBUTION]: "granted" });
  tracker.destroy();
  assert.deepEqual(await tracker.continuityReference("typeform"), { status: "blocked" });
});

test("refusals, rate limits and malformed answers return no reference", async () => {
  const { fake, tracker } = setup();
  await tracker.grant({ [ATTRIBUTION]: "granted" });
  fake.script("continuity-references", () => json(200, { status: "unavailable" }));
  assert.deepEqual(await tracker.continuityReference("tally"), { status: "unavailable" });
  fake.script("continuity-references", () => json(429, { error: "rate_limited" }));
  assert.deepEqual(await tracker.continuityReference("tally"), { status: "rate_limited" });
  fake.script("continuity-references", () => json(201, { status: "issued", reference: "sbj_" + "x".repeat(43) }));
  assert.deepEqual(await tracker.continuityReference("tally"), { status: "unavailable" });
  fake.script("continuity-references", () => {
    throw new TypeError("network");
  });
  assert.deepEqual(await tracker.continuityReference("tally"), { status: "unavailable" });
  // Nothing is retried on its own.
  assert.equal(fake.requests("continuity-references").length, 4);
});
