import { screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { agency, asRole, client, fakeApi, json, withClients } from '../support/api';
import { forgetEverything, openApp } from '../support/app';

// The agency's own name and logo for its client viewers (D8 of the entry review of the remaining
// screens), in place of Connect's; everyone else sees Connect's.

const branding = `GET /agencies/${agency.id}/branding`;
const logo = `GET /agencies/${agency.id}/branding/logo`;
const at = `/agencies/${agency.id}/clients/${client.id}`;
const profile = (given: Record<string, unknown> = {}) => ({
  agency_id: agency.id,
  configured: true,
  display_name: 'Lumen Studio',
  accent_color: '#0F766E',
  logo: { width: 64, height: 64, byte_size: 120 },
  updated_at: '2026-11-28T10:00:00Z',
  ...given,
});
const png = () => new Response(new Blob([new Uint8Array([137, 80, 78, 71])], { type: 'image/png' }), { headers: { 'Content-Type': 'image/png' } });

const world = (routes: Record<string, unknown> = {}) =>
  ({
    ...withClients([client]),
    [branding]: json(200, profile()),
    [logo]: png(),
    ...routes,
  }) as Parameters<typeof fakeApi>[0];

const sidebar = () => within(screen.getByRole('complementary', { name: 'Sidebar' }));

beforeEach(() => {
  Object.assign(URL, { createObjectURL: () => 'blob:agency-logo', revokeObjectURL: () => undefined });
});
afterEach(() => {
  forgetEverything();
  Reflect.deleteProperty(URL, 'createObjectURL');
  Reflect.deleteProperty(URL, 'revokeObjectURL');
});

describe('the agency\'s brand for client viewers (D8, D-111)', () => {
  it('shows a client viewer the agency\'s name and logo in place of Connect\'s', async () => {
    const server = fakeApi(asRole('client_viewer', world()));
    openApp(at);
    const home = await within(await screen.findByRole('complementary', { name: 'Sidebar' })).findByRole('link', { name: 'Lumen Studio' });
    await within(home).findByRole('presentation');
    expect(home.querySelector('img')).toHaveAttribute('src', 'blob:agency-logo');
    expect(sidebar().queryByRole('img', { name: 'Connect' })).not.toBeInTheDocument();
    // On a phone the logo alone names the link.
    expect(screen.getAllByRole('img', { name: 'Lumen Studio' }).length).toBeGreaterThan(0);
    expect(server.sent(logo)).toHaveLength(1);
  });

  it('shows the name with its initials on a phone when the profile has no logo', async () => {
    const server = fakeApi(asRole('client_viewer', world({ [branding]: json(200, profile({ logo: null })) })));
    openApp(at);
    expect(await within(await screen.findByRole('complementary', { name: 'Sidebar' })).findByRole('link', { name: 'Lumen Studio' })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Lumen Studio' })).toHaveTextContent('LS');
    expect(server.sent(logo)).toHaveLength(0);
  });

  it('keeps Connect\'s logo for a client viewer whose agency has no profile', async () => {
    fakeApi(asRole('client_viewer', world({ [branding]: json(200, profile({ configured: false, display_name: null, logo: null, updated_at: null })) })));
    openApp(at);
    expect(await within(await screen.findByRole('complementary', { name: 'Sidebar' })).findByRole('img', { name: 'Connect' })).toBeInTheDocument();
    expect(sidebar().queryByRole('link', { name: 'Lumen Studio' })).not.toBeInTheDocument();
  });

  it('keeps Connect\'s logo for the agency\'s own members, and does not read the profile for them', async () => {
    const server = fakeApi(world());
    openApp(at);
    expect(await within(await screen.findByRole('complementary', { name: 'Sidebar' })).findByRole('img', { name: 'Connect' })).toBeInTheDocument();
    expect(server.sent(branding)).toHaveLength(0);
  });
});
