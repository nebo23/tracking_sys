import type { Coverage, StreamCoverage, SyncInput } from '@/api/connections';
import type { MessageId } from '@/i18n';

// The rules of a sync request (specification 021-A1). The API decides in every case
// (backend/app/services/connectors.py, ConnectorAdmin.request_sync); these rules only keep the
// browser from sending a request that the API is known to refuse.

export type SyncKind = SyncInput['kind'];

/** The API's own bound on the days of a backfill (contracts/openapi.json, SyncInput.days). */
export const API_MAX_DAYS = 3650;

/** The states of a stream's latest run while that run is still open (queued or running in the API). */
const openStates = new Set(['queued', 'running', 'delayed', 'budget_stopped']);

/** True while a stream's run is queued or running, which is when a card keeps asking. */
export const runningNow = (stream: Pick<StreamCoverage, 'sync'>): boolean => stream.sync.state === 'queued' || stream.sync.state === 'running';

/** True while a connection or one of its streams has a run that is queued or running. */
export const underWay = (coverage: Coverage | undefined): boolean =>
  coverage !== undefined && (coverage.sync.state === 'queued' || coverage.sync.state === 'running' || coverage.streams.some(runningNow));

/**
 * Read active runs every five seconds. A delayed run instead waits until the server's next
 * attempt, then reads coverage only; the browser never queues work or bypasses a quota. The
 * upper bound prevents a distant timestamp overflowing the browser's timer into a tight loop.
 */
export function coveragePollInterval(coverage: Coverage | undefined, now = Date.now()): number | false {
  if (!coverage) return false;
  if (underWay(coverage)) return 5000;
  const attempts = [coverage.sync, ...coverage.streams.map((stream) => stream.sync)]
    .filter((sync) => (sync.state === 'delayed' || sync.state === 'budget_stopped') && sync.next_attempt_at)
    .map((sync) => Date.parse(sync.next_attempt_at ?? ''))
    .filter(Number.isFinite);
  if (attempts.length === 0) return false;
  return Math.max(5000, Math.min(2_147_483_647, Math.min(...attempts) - now));
}

/** The kind of the stream's open run, or null when it has none. A stream has at most one open run. */
export function openRun(stream: StreamCoverage): SyncKind | null {
  if (!openStates.has(stream.sync.state)) return null;
  return stream.sync.kind ?? null;
}

/** True when a stream has an open run, of a kind the API names or not. */
export const hasOpenRun = (stream: StreamCoverage): boolean => openStates.has(stream.sync.state);

/**
 * Why a stream cannot read older history now, or null when it can. A stream whose limit is one
 * day keeps only its latest state (a channel, video totals, stories, the ad objects), so it has
 * no older history. A stream without a stored range has nothing to extend yet: the API answers
 * sync_required until its first read has finished. A store limited to its recent orders (021-B1.1,
 * D-118 A2) reads no older history: the API answers history_limited.
 */
export function backfillBlock(stream: StreamCoverage): 'snapshot' | 'limited' | 'not_covered' | null {
  if (stream.history_limit_days <= 1) return 'snapshot';
  if (stream.history_limited) return 'limited';
  if (!stream.covered_from) return 'not_covered';
  return null;
}

/** The most days a backfill of the stream may ask for: the stream's limit, within the API's bound. */
export const maxBackfillDays = (stream: StreamCoverage): number => Math.max(0, Math.min(API_MAX_DAYS, Math.floor(stream.history_limit_days)));

// Arabic-Indic and Extended Arabic-Indic digits are read as the Western digits Connect shows (D-083).
const toWestern = (text: string): string =>
  text.replace(/[\u0660-\u0669\u06F0-\u06F9]/g, (digit) => String((digit.codePointAt(0) ?? 0) & 0xf));

export type DaysError = 'connections.sync.days.required' | 'connections.sync.days.whole' | 'connections.sync.days.min' | 'connections.sync.days.max';

/** The days typed for a backfill: a whole number from 1 to `max`, or the rule the text breaks. */
export function parseDays(text: string, max: number): { days: number; error: null } | { days: null; error: DaysError } {
  const value = toWestern(text.trim());
  if (value === '') return { days: null, error: 'connections.sync.days.required' };
  // Only digits: a sign, a decimal point, an exponent or a space is refused, not rounded.
  if (!/^[0-9]+$/.test(value)) return { days: null, error: 'connections.sync.days.whole' };
  const days = Number(value);
  if (days < 1) return { days: null, error: 'connections.sync.days.min' };
  if (!Number.isSafeInteger(days) || days > max) return { days: null, error: 'connections.sync.days.max' };
  return { days, error: null };
}

/** The body of a sync request. An incremental read never carries the days of an earlier choice. */
export function syncBody(stream: string, kind: SyncKind, days: number | null): SyncInput {
  if (kind === 'backfill') {
    if (days === null) throw new Error('A backfill needs its days.');
    return { kind, stream, days };
  }
  return { kind, stream };
}

/** Why a request of this kind for this stream is not offered now, or null when it is. */
export function kindBlock(stream: StreamCoverage, kind: SyncKind): MessageId | null {
  if (hasOpenRun(stream)) {
    const open = openRun(stream);
    return open === null || open === kind ? 'connections.sync.block.same' : 'connections.sync.block.other';
  }
  if (kind === 'backfill') {
    const block = backfillBlock(stream);
    if (block === 'snapshot') return 'connections.sync.block.snapshot';
    if (block === 'limited') return 'connections.sync.block.historyLimited';
    if (block === 'not_covered') return 'connections.sync.block.notCovered';
  }
  return null;
}

/** True when at least one stream of the connection can be asked to read something now. */
export const anythingToRequest = (coverage: Coverage): boolean => coverage.streams.some((stream) => kindBlock(stream, 'incremental') === null);
