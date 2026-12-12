import { createHash, createHmac, createPrivateKey, randomUUID, sign } from 'node:crypto';

import { stack } from './stack.ts';

// What a client's website and servers send to the collector, made up for the journeys: a consent,
// a page view and signed webhooks. Every value is synthetic and goes to the disposable API only.

/** A visitor of a website agrees to first-party analytics. Returns the visitor's token. */
export async function grantConsent(publicKey: string, site: string): Promise<string> {
  const response = await fetch(`${stack.apiOrigin}/collect/v1/${publicKey}/consent`, {
    method: 'POST',
    headers: { Origin: site, 'Content-Type': 'text/plain' },
    body: JSON.stringify({ choices: { 'analytics.first_party': 'granted' } }),
  });
  if (response.status !== 200) throw new Error(`The consent was not recorded: ${response.status} ${await response.text()}`);
  const token = ((await response.json()) as { subject_token: string | null }).subject_token;
  if (!token) throw new Error('The consent gave no visitor token.');
  return token;
}

/** The same visitor views a page. The public route answers 202 whatever it decides. */
export async function sendPageView(publicKey: string, site: string, token: string): Promise<void> {
  const response = await fetch(`${stack.apiOrigin}/collect/v1/${publicKey}/events`, {
    method: 'POST',
    headers: { Origin: site, 'Content-Type': 'text/plain' },
    body: JSON.stringify({
      schema_version: 1,
      event_id: randomUUID(),
      event_type: 'page_view',
      occurred_at: new Date().toISOString(),
      subject_token: token,
      payload: { url: `${site}/ramadan-box` },
    }),
  });
  if (response.status !== 202) throw new Error(`The page view was not received: ${response.status} ${await response.text()}`);
}

/** The site's tracker sends an installation probe with the one-time capability Connect showed (021-A2). */
export async function sendProbe(publicKey: string, site: string, capability: string): Promise<string> {
  const response = await fetch(`${stack.apiOrigin}/collect/v1/${publicKey}/installation-probe`, {
    method: 'POST',
    headers: { Origin: site, 'Content-Type': 'text/plain' },
    body: JSON.stringify({ capability, tracker_version: '0.10.0' }),
  });
  if (response.status !== 200) throw new Error(`The probe was not received: ${response.status} ${await response.text()}`);
  return ((await response.json()) as { status: string }).status;
}

/** A Tally FORM_RESPONSE as Tally documents it (021-A3.1), without a visitor token. */
export function tallySubmission(submissionId: string, formId: string): unknown {
  const createdAt = new Date().toISOString();
  return {
    eventId: randomUUID(),
    eventType: 'FORM_RESPONSE',
    createdAt,
    data: { responseId: submissionId, submissionId, respondentId: 'dwQKYm', formId, formName: 'Synthetic lead form', createdAt, fields: [] },
  };
}

/** Posts a body signed as Tally signs it: Tally-Signature, base64 HMAC-SHA256 of the body. */
export async function tallyPost(address: string, secret: string, body: unknown): Promise<Response> {
  const raw = JSON.stringify(body);
  const signature = createHmac('sha256', secret).update(raw).digest('base64');
  return fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json', 'Tally-Signature': signature }, body: raw });
}

/** Posts a body signed as Typeform signs it: Typeform-Signature, sha256= and the base64 HMAC-SHA256 of the raw body (021-A3.2). */
export async function typeformPost(address: string, secret: string, body: unknown): Promise<Response> {
  const raw = JSON.stringify(body);
  const signature = `sha256=${createHmac('sha256', secret).update(raw).digest('base64')}`;
  return fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json', 'Typeform-Signature': signature }, body: raw });
}

/** A Typeform response without a reference: it is recorded without a lead. */
export function typeformResponse(token: string, formId: string): unknown {
  return {
    event_id: randomUUID(),
    event_type: 'form_response',
    form_response: { form_id: formId, token, submitted_at: new Date().toISOString(), hidden: {}, answers: [] },
  };
}

/** Posts a body signed as Calendly signs it: t=<seconds>,v1=<hex HMAC-SHA256 of "t.body"> (021-A4.1). */
export async function calendlyPost(address: string, key: string, body: unknown): Promise<Response> {
  const raw = JSON.stringify(body);
  const stamp = String(Math.floor(Date.now() / 1000));
  const signature = `t=${stamp},v1=${createHmac('sha256', key).update(`${stamp}.${raw}`).digest('hex')}`;
  return fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json', 'Calendly-Webhook-Signature': signature }, body: raw });
}

/** A Calendly booking of the connected user, made outside the embed: it is recorded without a visitor. */
export function calendlyInvitee(invitee: string, account: string): unknown {
  const start = new Date(Date.now() + 2 * 86_400_000);
  const event = 'https://api.calendly.com/scheduled_events/EVT0000000000001';
  return {
    event: 'invitee.created',
    created_at: new Date().toISOString(),
    created_by: `https://api.calendly.com/users/${account}`,
    payload: {
      uri: `${event}/invitees/${invitee}`,
      status: 'active',
      rescheduled: false,
      old_invitee: null,
      scheduled_event: {
        uri: event,
        start_time: start.toISOString(),
        end_time: new Date(start.getTime() + 1_800_000).toISOString(),
        event_type: 'https://api.calendly.com/event_types/TYPE000000000001',
      },
    },
  };
}

// The stand-in HighLevel's Ed25519 key (021-A4.2): derived from the same public seed as the backend's
// app.connectors.synthetic_gohighlevel, so its signatures are synthetic by definition. The API
// accepts it only while the synthetic providers are configured, and only for their sources.
const highLevelKey = createPrivateKey({
  key: Buffer.concat([Buffer.from('302e020100300506032b657004220420', 'hex'), createHash('sha256').update('connect-synthetic-gohighlevel-webhook-key-v1').digest()]),
  format: 'der',
  type: 'pkcs8',
});

/** Posts a body signed as HighLevel signs it, X-GHL-Signature with the base64 Ed25519 signature; a forged one signs other bytes. */
export async function highLevelPost(address: string, body: unknown, forged = false): Promise<Response> {
  const raw = JSON.stringify(body);
  const signature = sign(null, Buffer.from(forged ? `${raw} ` : raw), highLevelKey).toString('base64');
  return fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-GHL-Signature': signature }, body: raw });
}

/** A HighLevel opportunity event: only a signal, since Connect reads the opportunity itself (021-A4.2). */
export function highLevelOpportunity(location: string, opportunity: string): unknown {
  return {
    type: 'OpportunityStatusUpdate',
    locationId: location,
    id: opportunity,
    status: 'open',
    pipelineId: 'NotTrusted',
    pipelineStageId: 'NotTrusted',
    monetaryValue: 900,
    name: 'Synthetic deal',
    contactId: 'ContactSynthetic',
  };
}

/** Posts a body signed as Stripe signs it: t and v1, the hex HMAC-SHA256 of "t.body" (021-A6.1). */
export async function stripePost(address: string, secret: string, body: unknown): Promise<Response> {
  const raw = JSON.stringify(body);
  const stamp = String(Math.floor(Date.now() / 1000));
  const signature = `t=${stamp},v1=${createHmac('sha256', secret).update(`${stamp}.${raw}`).digest('hex')}`;
  return fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json', 'Stripe-Signature': signature }, body: raw });
}

/** A live-mode Stripe charge.succeeded event of a captured charge in Egyptian pounds (021-A6.1). */
export function stripeCharge(number: number): unknown {
  const charge = `ch_${String(number).padStart(24, '0')}`;
  return {
    id: `evt_${String(number).padStart(24, '0')}`,
    type: 'charge.succeeded',
    livemode: true,
    created: Math.floor(Date.now() / 1000),
    api_version: '2026-11-18.endive',
    data: {
      object: { id: charge, object: 'charge', amount: 12500, amount_captured: 12500, captured: true, paid: true, status: 'succeeded', currency: 'egp', created: Math.floor(Date.now() / 1000) - 60, livemode: true },
    },
  };
}

/**
 * Posts a body signed as Whop signs it (Standard Webhooks, 021-A6.2): webhook-id, webhook-timestamp and
 * webhook-signature "v1,<base64 HMAC-SHA256 of 'id.timestamp.body'>", with the ws_ secret's text as the key.
 * A repeated body keeps its webhook-id, as Whop's retries do.
 */
export async function whopPost(address: string, secret: string, body: unknown): Promise<Response> {
  const raw = JSON.stringify(body);
  const id = `msg_${createHash('sha256').update(raw).digest('hex').slice(0, 24)}`;
  const stamp = String(Math.floor(Date.now() / 1000));
  const signature = `v1,${createHmac('sha256', secret).update(`${id}.${stamp}.${raw}`).digest('base64')}`;
  return fetch(address, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'webhook-id': id, 'webhook-timestamp': stamp, 'webhook-signature': signature },
    body: raw,
  });
}

/**
 * A payment.succeeded event of a paid payment of 125.00 US dollars to one business, from a webhook
 * pinned to the API version Connect reads (021-A6.2, D-135).
 */
export function whopPayment(number: number, business: string): unknown {
  const created = new Date(Date.now() - 60_000).toISOString();
  return {
    id: `evt_${String(number).padStart(16, '0')}`,
    type: 'payment.succeeded',
    api_version: 'v1',
    api_version_date: '2026-12-04-1',
    timestamp: new Date().toISOString(),
    account_id: business,
    data: {
      id: `pay_${String(number).padStart(16, '0')}`,
      status: 'paid',
      substatus: 'succeeded',
      account_id: business,
      total: { amount: '125.00', currency: 'usd', decimals: 2, display_decimals: 2 },
      created_at: created,
      paid_at: created,
    },
  };
}

/**
 * Posts a Kashier event signed as Kashier's documentation describes (021-A6.3): the hex HMAC-SHA256, under
 * the mode's Payment API Key, of the keys of data.signatureKeys, once each and sorted, written as key=value
 * pairs joined with &. Each value is encoded under RFC 3986: encodeURIComponent, which also escapes !'()*.
 */
export async function kashierPost(address: string, key: string, body: { event: string; data: Record<string, unknown> }): Promise<Response> {
  const { data } = body;
  const strict = (text: string) => encodeURIComponent(text).replace(/[!'()*]/g, (character) => `%${character.charCodeAt(0).toString(16).toUpperCase()}`);
  const message = [...new Set(data.signatureKeys as string[])]
    .sort()
    .filter((name) => name in data)
    .map((name) => `${name}=${strict(String(data[name]))}`)
    .join('&');
  const signature = createHmac('sha256', key).update(message).digest('hex');
  return fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json', 'x-kashier-signature': signature }, body: JSON.stringify(body) });
}

/** A successful pay event of 123.45 Egyptian pounds in the documented shape; a number has the same text in the body and the signature. */
export function kashierTransaction(number: number): { event: string; data: Record<string, unknown> } {
  return {
    event: 'pay',
    data: {
      merchantOrderId: `journey-order-${number}`,
      kashierOrderId: `journey-kashier-order-${number}`,
      orderReference: `TEST-ORD-${String(number).padStart(5, '0')}`,
      transactionId: `TX-${String(number).padStart(9, '0')}`,
      status: 'SUCCESS',
      method: 'card',
      creationDate: new Date().toISOString(),
      amount: 123.45,
      currency: 'EGP',
      transactionResponseCode: '00',
      channel: 'online | e-commerce',
      signatureKeys: ['amount', 'channel', 'currency', 'kashierOrderId', 'merchantOrderId', 'method', 'orderReference', 'status', 'transactionId', 'transactionResponseCode'],
    },
  };
}

/** Posts a body signed as ClickFunnels signs it: the hex HMAC-SHA256 of "timestamp.body" (021-A3.3). */
export async function clickfunnelsPost(address: string, secret: string, body: unknown): Promise<Response> {
  const raw = JSON.stringify(body);
  const stamp = String(Math.floor(Date.now() / 1000));
  const signature = createHmac('sha256', secret).update(`${stamp}.${raw}`).digest('hex');
  return fetch(address, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Webhook-ClickFunnels-Signature': signature, 'X-Webhook-ClickFunnels-Timestamp': stamp },
    body: raw,
  });
}

/** A ClickFunnels opt-in without a reference: it is recorded without a lead. */
export function clickfunnelsSubmission(submissionId: number, workspaceId: number): unknown {
  const createdAt = new Date().toISOString();
  return {
    event_id: randomUUID(),
    event_type: 'form_submission.created',
    subject_id: submissionId,
    created_at: createdAt,
    workspace_id: workspaceId,
    funnel_id: null,
    data: { id: submissionId, workspace_id: workspaceId, created_at: createdAt, data: { email: 'optin@example.test' } },
  };
}

/** Posts a body signed as the project's webhooks are: X-Tracking-Signature t=<seconds>,v1=<HMAC-SHA256 of "t.body">. */
export async function signedPost(address: string, secret: string, body: unknown): Promise<Response> {
  const text = JSON.stringify(body);
  const seconds = Math.floor(Date.now() / 1000);
  const signature = createHmac('sha256', secret).update(`${seconds}.${text}`).digest('hex');
  return fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Tracking-Signature': `t=${seconds},v1=${signature}` }, body: text });
}

/** A booking made in another booking tool, delivered through a signed webhook source. */
export const bookingCreated = (bookingId: string) => {
  const start = new Date(Date.now() + 2 * 24 * 60 * 60 * 1000);
  return {
    type: 'booking.created',
    id: `evt-${randomUUID()}`,
    occurred_at: new Date().toISOString(),
    booking: { id: bookingId, event_type: 'consultation', start_at: start.toISOString(), end_at: new Date(start.getTime() + 30 * 60 * 1000).toISOString() },
  };
};

/** A deal that reached a stage in the client's CRM, delivered through a signed webhook source. */
export const dealStage = (dealId: string, pipeline: string, stage: string) => ({
  type: 'deal.stage_changed',
  id: `evt-${randomUUID()}`,
  occurred_at: new Date().toISOString(),
  deal: { id: dealId, pipeline, stage },
});
