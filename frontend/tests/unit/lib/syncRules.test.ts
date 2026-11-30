import { describe, expect, it } from 'vitest';

import type { StreamCoverage } from '@/api/connections';
import {
  API_MAX_DAYS,
  anythingToRequest,
  backfillBlock,
  coveragePollInterval,
  hasOpenRun,
  kindBlock,
  maxBackfillDays,
  openRun,
  parseDays,
  syncBody,
  underWay,
} from '@/features/connections/syncRules';

import { coverage } from '../support/api';

describe('a store limited to its recent orders (021-B1.1, D-118 A2)', () => {
  const limited = (given: Partial<StreamCoverage> = {}): StreamCoverage => ({
    stream: 'orders',
    state: 'complete',
    covered_from: '2026-09-30T00:00:00Z',
    complete_through: '2026-11-29T00:00:00Z',
    history_limit_days: 60,
    history_limited: true,
    sync: { state: 'idle', kind: null, reason: null, next_attempt_at: null },
    ...given,
  });

  it('reads its new orders, and no older history', () => {
    expect(backfillBlock(limited())).toBe('limited');
    expect(kindBlock(limited(), 'backfill')).toBe('connections.sync.block.historyLimited');
    expect(kindBlock(limited(), 'incremental')).toBeNull();
    expect(backfillBlock(limited({ history_limited: false, history_limit_days: 730 }))).toBeNull();
  });
});

const quiet = { state: 'idle', kind: null, reason: null, next_attempt_at: null } as const;

const stream = (given: Partial<StreamCoverage> = {}): StreamCoverage => ({
  stream: 'channel_daily',
  state: 'complete',
  covered_from: '2026-10-27T00:00:00Z',
  complete_through: '2026-11-25T00:00:00Z',
  history_limit_days: 730,
  history_limited: false,
  sync: quiet,
  ...given,
});

const sync = (state: StreamCoverage['sync']['state'], kind: StreamCoverage['sync']['kind'] = 'incremental') => ({ ...quiet, state, kind });

describe('the days of a backfill', () => {
  it.each([
    ['30', 30],
    [' 30 ', 30],
    ['030', 30],
    ['1', 1],
    ['730', 730],
    // Arabic-Indic and Extended Arabic-Indic digits are the same numbers.
    ['٣٠', 30],
    ['۳۰', 30],
  ])('reads %j as %i', (text, days) => {
    expect(parseDays(text, 730)).toEqual({ days, error: null });
  });

  it.each([
    ['', 'connections.sync.days.required'],
    ['   ', 'connections.sync.days.required'],
    ['0', 'connections.sync.days.min'],
    ['000', 'connections.sync.days.min'],
    ['-1', 'connections.sync.days.whole'],
    ['+3', 'connections.sync.days.whole'],
    ['2.0', 'connections.sync.days.whole'],
    ['1e2', 'connections.sync.days.whole'],
    ['0x1F', 'connections.sync.days.whole'],
    ['3 0', 'connections.sync.days.whole'],
    ['731', 'connections.sync.days.max'],
    ['99999999999999999999', 'connections.sync.days.max'],
  ])('refuses %j with %s', (text, error) => {
    expect(parseDays(text, 730)).toEqual({ days: null, error });
  });

  it('never allows more than the API accepts, whatever the stream declares', () => {
    expect(maxBackfillDays(stream({ history_limit_days: 5000 }))).toBe(API_MAX_DAYS);
    expect(maxBackfillDays(stream({ history_limit_days: 730 }))).toBe(730);
    expect(parseDays(String(API_MAX_DAYS + 1), maxBackfillDays(stream({ history_limit_days: 5000 }))).error).toBe('connections.sync.days.max');
  });
});

describe('what a sync request sends', () => {
  it('sends the stream and the kind, and days only with a backfill', () => {
    expect(syncBody('account', 'incremental', 30)).toEqual({ kind: 'incremental', stream: 'account' });
    expect(syncBody('account', 'backfill', 30)).toEqual({ kind: 'backfill', stream: 'account', days: 30 });
    expect(() => syncBody('account', 'backfill', null)).toThrow();
  });
});

describe('what a stream offers', () => {
  it('offers no older history for a stream that keeps one day, or that has no stored range', () => {
    expect(backfillBlock(stream({ history_limit_days: 1 }))).toBe('snapshot');
    expect(backfillBlock(stream({ history_limit_days: 0 }))).toBe('snapshot');
    expect(backfillBlock(stream({ covered_from: null, complete_through: null, state: 'not_synced' }))).toBe('not_covered');
    expect(backfillBlock(stream())).toBeNull();
  });

  it.each(['queued', 'running', 'delayed', 'budget_stopped'] as const)('treats a %s run as open, and refuses both kinds meanwhile', (state) => {
    const open = stream({ sync: sync(state, 'backfill') });
    expect(hasOpenRun(open)).toBe(true);
    expect(openRun(open)).toBe('backfill');
    expect(kindBlock(open, 'backfill')).toBe('connections.sync.block.same');
    expect(kindBlock(open, 'incremental')).toBe('connections.sync.block.other');
  });

  it.each(['idle', 'failed'] as const)('treats a %s run as closed', (state) => {
    const closed = stream({ sync: sync(state) });
    expect(hasOpenRun(closed)).toBe(false);
    expect(kindBlock(closed, 'incremental')).toBeNull();
    expect(kindBlock(closed, 'backfill')).toBeNull();
  });

  it('offers a sync while one stream can be read, and none when every stream has an open run', () => {
    const busy = stream({ stream: 'channel', sync: sync('queued') });
    expect(anythingToRequest(coverage({ streams: [busy, stream()] }))).toBe(true);
    expect(anythingToRequest(coverage({ streams: [busy] }))).toBe(false);
  });
});

describe('when a card keeps asking', () => {
  const now = Date.parse('2026-11-26T12:00:00Z');

  it('waits for the earliest server attempt across streams instead of polling throughout a delay', () => {
    const delayed = { ...sync('delayed'), next_attempt_at: '2026-11-26T12:10:00Z' };
    const paused = { ...sync('budget_stopped'), next_attempt_at: '2026-11-27T00:00:00Z' };
    expect(coveragePollInterval(coverage({ sync: paused, streams: [stream({ sync: paused }), stream({ sync: delayed })] }), now)).toBe(600_000);
  });

  it('keeps the five-second bound for active or overdue work', () => {
    const delayed = { ...sync('delayed'), next_attempt_at: '2026-11-26T11:59:00Z' };
    expect(coveragePollInterval(coverage({ sync: delayed, streams: [] }), now)).toBe(5000);
    expect(coveragePollInterval(coverage({ sync: sync('running'), streams: [] }), now)).toBe(5000);
  });

  it('stops when no run has a usable next attempt', () => {
    expect(coveragePollInterval(undefined, now)).toBe(false);
    expect(coveragePollInterval(coverage(), now)).toBe(false);
    const invalid = { ...sync('delayed'), next_attempt_at: 'unknown' };
    expect(coveragePollInterval(coverage({ sync: invalid, streams: [stream({ sync: sync('budget_stopped') })] }), now)).toBe(false);
  });

  it('bounds distant retry dates to a valid browser timer', () => {
    const paused = { ...sync('budget_stopped'), next_attempt_at: '2099-01-01T00:00:00Z' };
    expect(coveragePollInterval(coverage({ sync: paused, streams: [] }), now)).toBe(2_147_483_647);
  });

  it('asks again while the connection or any of its streams is queued or running', () => {
    expect(underWay(undefined)).toBe(false);
    expect(underWay(coverage())).toBe(false);
    expect(underWay(coverage({ sync: sync('queued') }))).toBe(true);
    // The latest run of the connection can be another stream's finished one.
    expect(underWay(coverage({ streams: [stream({ sync: sync('running') })] }))).toBe(true);
  });

  it('does not ask every few seconds for a run that waits until a later time', () => {
    expect(underWay(coverage({ sync: sync('delayed'), streams: [stream({ sync: sync('budget_stopped') })] }))).toBe(false);
  });
});
