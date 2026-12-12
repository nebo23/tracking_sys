import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { checkSiteAddress, probeCommand, supportSummary, type SummaryLine } from '@/features/tracking/rules';

import { enter } from '../support/actions';
import { agency, client, fakeApi, json, refused, withClients } from '../support/api';
import { forgetEverything, openApp } from '../support/app';

// 021-A2 (D-116, D-122): A20-01 to A20-05 and A20-08 of the A2 verification matrix, and the
// probe screen of A2.1. Synthetic values only.

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-11-30T12:00:00Z') });
});
afterEach(() => {
  vi.useRealTimers();
  forgetEverything();
});

const base = `/agencies/${agency.id}/clients/${client.id}`;
const publicKey = `pk_${'A'.repeat(43)}`;
const capability = `ipc_${'C'.repeat(43)}`;
const source = {
  id: 'b5555555-5555-4555-8555-555555555555',
  agency_id: agency.id,
  client_id: client.id,
  kind: 'browser',
  name: 'Main website',
  status: 'active',
  public_key: publicKey,
  allowed_origins: ['https://shop.olive.example', 'https://www.olive.example'],
  notice_sha256: 'a'.repeat(64),
  created_at: '2026-11-20T09:00:00Z',
};
const destination = (origin: string, status = 'active') => ({
  id: crypto.randomUUID(),
  client_id: client.id,
  origin,
  query_names: [],
  status,
  created_at: '2026-11-20T09:00:00Z',
  updated_at: '2026-11-20T09:00:00Z',
});
const probe = (status: string, origin = 'https://shop.olive.example') => ({
  id: 'd1111111-1111-4111-8111-111111111111',
  source_id: source.id,
  origin,
  status,
  created_at: '2026-11-30T12:00:00Z',
  expires_at: '2026-11-30T12:05:00Z',
  consumed_at: status === 'received' ? '2026-11-30T12:01:00Z' : null,
  reported_version: status === 'received' ? '0.10.0' : null,
});

type Routes = Parameters<typeof fakeApi>[0];
const routes = (more: Routes = {}): Routes => ({
  ...withClients([client]),
  [`GET ${base}/ingestion-sources`]: json(200, [source]),
  [`GET ${base}/collection-forms`]: json(200, []),
  [`GET ${base}/event-diagnostics`]: json(200, []),
  [`GET ${base}/deletion-requests`]: json(200, []),
  [`GET ${base}/link-destination-origins`]: json(200, [
    destination('https://shop.olive.example'),
    destination('https://landing.olive.example'),
    destination('https://old.olive.example', 'retired'),
  ]),
  ...more,
});

async function openInstall(user: ReturnType<typeof userEvent.setup>) {
  openApp(`${base}/tracking`);
  const row = within((await screen.findByText('Main website', { selector: '.c-table__primary' })).closest('tr') as HTMLElement);
  await user.click(row.getByRole('button', { name: 'Actions for Main website' }));
  await user.click(
    within(await screen.findByRole('menu')).getByRole('menuitem', {
      name: 'Install code',
    }),
  );
  return within(
    await screen.findByRole('dialog', {
      name: 'Install the tracker for Main website',
    }),
  );
}

describe('the exact site comparison', () => {
  const sites = ['https://shop.olive.example', 'http://localhost:3000'];
  it('accepts only an exact registered origin', () => {
    expect(checkSiteAddress('https://shop.olive.example', sites)).toEqual({
      state: 'configured',
    });
    expect(checkSiteAddress(' https://SHOP.olive.example/ ', sites)).toEqual({
      state: 'configured',
    });
    expect(checkSiteAddress('https://shop.olive.example:443', sites)).toEqual({
      state: 'configured',
    });
    expect(checkSiteAddress('http://localhost:3000', sites)).toEqual({
      state: 'configured',
    });
  });
  it.each([
    ['shop.olive.example', 'malformed'],
    ['ftp://shop.olive.example', 'scheme'],
    ['https://user:pw@shop.olive.example', 'credentials'],
    ['https://@shop.olive.example', 'credentials'],
    ['https://shop.olive.example/pricing', 'path'],
    ['https://shop.olive.example/?a=1', 'query'],
    ['https://shop.olive.example/?', 'query'],
    ['https://shop.olive.example/#top', 'fragment'],
    ['http://shop.olive.example', 'not_registered'],
    ['https://shop.olive.example:8443', 'not_registered'],
    ['https://www.shop.olive.example', 'not_registered'],
    ['https://olive.example', 'not_registered'],
    ['http://localhost:3001', 'not_registered'],
  ])('refuses %s as %s', (input, reason) => {
    expect(checkSiteAddress(input, sites)).toEqual({ state: 'failed', reason });
  });
});

describe('the support summary', () => {
  it('keeps only enumerated steps, states and reasons', () => {
    const lines = [
      { step: 'source_state', state: 'configured' },
      { step: 'site_address', state: 'failed', reason: 'path' },
      {
        step: 'probe',
        state: 'failed',
        reason: `https://shop.olive.example ${publicKey}`,
      },
      { step: `origin=https://shop.olive.example`, state: 'configured' },
      { step: 'banner_shown', state: 'self_reported', reason: 'yes' },
      { step: 'source_key', state: capability },
    ] as unknown as SummaryLine[];
    const text = supportSummary(lines, new Date('2026-11-30T12:00:00.123Z'));
    expect(text).toBe(
      [
        'connect-install-check v1',
        'generated 2026-11-30T12:00:00Z',
        'source_state=configured',
        'site_address=failed:path',
        'probe=failed',
        'banner_shown=self_reported:yes',
      ].join('\n'),
    );
    expect(text).not.toMatch(/olive|pk_|ipc_|sbj_/);
  });
});

describe('the probe command', () => {
  it('loads the installed tracker and sends only the capability', () => {
    const command = probeCommand('https://collect.example.test', publicKey, capability);
    expect(command).toContain('await import("/assets/tracker-0.10.0/tracker.js")');
    expect(command).toContain(`installationProbe("${capability}")`);
    expect(command).not.toMatch(/\.(grant|resume|trackPageView|trackLinkClick|trackForm|flush)\(|sessionStorage|localStorage/);
  });
});

describe('the installation checks', () => {
  it('show configuration, compare an address and list uncovered link destinations without any write', async () => {
    const server = fakeApi(routes());
    const user = userEvent.setup();
    const dialog = await openInstall(user);

    expect(dialog.getByRole('heading', { name: 'Check this installation' })).toBeInTheDocument();
    expect(dialog.getByText('Source turned on').closest('li')).toHaveTextContent('Set up');
    expect(dialog.getByText('Tracker reached Connect from your site').closest('li')).toHaveTextContent('Not checked');
    // A20-08: the no-social-account route is offered.
    expect(dialog.getByText(/without connecting a social account/)).toBeInTheDocument();

    await enter(user, dialog.getByLabelText('Address of the site you install on'), 'https://shop.olive.example/pricing');
    await user.click(dialog.getByRole('button', { name: 'Compare with the registered sites' }));
    expect(await dialog.findByText(/Enter the site without a page path/)).toBeInTheDocument();
    await user.clear(dialog.getByLabelText('Address of the site you install on'));
    await enter(user, dialog.getByLabelText('Address of the site you install on'), 'https://www.olive.example');
    await user.click(dialog.getByRole('button', { name: 'Compare with the registered sites' }));
    expect(await dialog.findByText('This address is one of the sites registered on this source.')).toBeInTheDocument();

    expect(await dialog.findByText(/1 link destination is not a site of this source/)).toBeInTheDocument();
    expect(dialog.getByText('landing.olive.example')).toBeInTheDocument();
    expect(dialog.queryByText('old.olive.example')).not.toBeInTheDocument();

    const summary = (
      dialog.getByRole('textbox', {
        name: 'Support summary',
      }) as HTMLTextAreaElement
    ).value;
    expect(summary).toContain('site_address=configured');
    expect(summary).toContain('link_destinations=blocked:not_covered');
    expect(summary).toContain('probe=not_tested');
    expect(summary).not.toMatch(/olive|pk_/);
    // A20-03: opening, checking and summarizing only read.
    expect(server.requests.filter((request) => request.method !== 'GET')).toEqual([]);
  });

  it('runs a probe, waits for it and shows what Connect received, keeping the capability out of the cache', async () => {
    let reads = 0;
    const server = fakeApi(
      routes({
        [`POST ${base}/installation-probes`]: json(201, {
          probe: probe('pending'),
          capability,
        }),
        [`GET ${base}/installation-probes/${probe('pending').id}`]: () => {
          reads += 1;
          return json(200, reads < 2 ? probe('pending') : probe('received'));
        },
      }),
    );
    const user = userEvent.setup();
    const dialog = await openInstall(user);
    await user.click(dialog.getByRole('button', { name: 'Start a check' }));
    await waitFor(() => expect(server.sent(`POST ${base}/installation-probes`)).toHaveLength(1));
    expect(server.sent(`POST ${base}/installation-probes`)[0]?.body).toEqual({
      source_id: source.id,
      origin: 'https://shop.olive.example',
    });
    const command = (await dialog.findByRole('textbox', {
      name: /Run this in the browser console/,
    })) as HTMLTextAreaElement;
    expect(command.value).toContain(capability);
    expect(await dialog.findByText(/Connect received the probe from this site/, {}, { timeout: 8000 })).toBeInTheDocument();
    expect(
      dialog.queryByRole('textbox', {
        name: /Run this in the browser console/,
      }),
    ).not.toBeInTheDocument();
    expect(dialog.getByText('Tracker reached Connect from your site').closest('li')).toHaveTextContent('Received by Connect');
    const summary = (
      dialog.getByRole('textbox', {
        name: 'Support summary',
      }) as HTMLTextAreaElement
    ).value;
    expect(summary).toContain('probe=observed');
    expect(summary).not.toContain(capability);
  }, 15000);

  it('says when a probe limit is reached, and forgets everything when the dialog closes', async () => {
    fakeApi(
      routes({
        [`POST ${base}/installation-probes`]: refused(409, 'probe_limit'),
      }),
    );
    const user = userEvent.setup();
    let dialog = await openInstall(user);
    await user.click(dialog.getByRole('button', { name: 'Start a check' }));
    expect(await dialog.findByText(/Five checks of this source are already open/)).toBeInTheDocument();
    await enter(user, dialog.getByLabelText('Address of the site you install on'), 'https://shop.olive.example');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    dialog = await openInstall(user);
    expect(dialog.getByLabelText('Address of the site you install on')).toHaveValue('');
    expect(dialog.queryByText(/Five checks of this source/)).not.toBeInTheDocument();
  });
});
