import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import { preferences } from '@/app/preferences';
import { pendingConnection } from '@/features/connections/pendingConnection';
import { goTo } from '@/lib/browser';

import { enter } from '../support/actions';
import {
  agency,
  asRole,
  client,
  connection,
  connectionsPath,
  empty,
  fakeApi,
  json,
  publicProfile,
  publicProfileList,
  refused,
  withClients,
} from '../support/api';
import { forgetEverything, openApp } from '../support/app';

// Instagram public profiles (021-IG-P, D-122): the Connections section with the agency's reader,
// and the panel on Analyze, Content. Public data, labelled as such; a hidden or missing count is
// named, never shown as 0. Every value is synthetic.

vi.mock('@/lib/browser', async (original) => ({ ...(await original<typeof import('@/lib/browser')>()), goTo: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-11-30T12:00:00Z') });
});
afterEach(() => {
  vi.useRealTimers();
  forgetEverything();
});

beforeAll(async () => {
  await import('@/features/analyze/ContentPage');
}, 30_000);

const scope = `/agencies/${agency.id}/clients/${client.id}`;
const list = `${scope}/public-profiles`;
const brand = publicProfile();
const facebook = 'https://www.facebook.com/v27.0/dialog/oauth?state=abc';
const reader = connection({
  id: 'e9999999-9999-4999-8999-999999999999',
  provider: 'instagram_public',
  account: { external_account_id: '17841400000000777', label: 'connect.reader' },
});
const quiet = publicProfile({
  id: 'f2222222-2222-4222-8222-222222222222',
  username: 'quiet.brand',
  state: 'unavailable',
  last_outcome: 'unavailable',
  latest: {
    observed_on: '2026-11-29',
    observed_at: '2026-11-29T08:00:00Z',
    followers: { value: null, state: 'hidden' },
    follows: { value: null, state: 'not_returned' },
    media: { value: 0, state: 'observed' },
  },
});
const connected = { state: 'connected' as const, connection_id: reader.id, account: 'connect.reader' };

const world = (routes: Record<string, unknown> = {}, connections: unknown[] = []) => ({
  ...withClients([client], { [client.id]: connections }),
  ...routes,
});

const section = async () => within((await screen.findByRole('heading', { name: 'Public profiles' })).closest('section') as HTMLElement);

describe('public profiles on the Connections page', () => {
  it('asks an owner to connect a reader, offering only the readers, and remembers it for the return', async () => {
    const server = fakeApi(world({ [`POST ${scope}/connections`]: json(200, { authorization_url: facebook }) }) as never);
    const user = userEvent.setup();
    openApp(connectionsPath);
    const card = await section();
    expect(await card.findByText('No reader is connected')).toBeInTheDocument();
    expect(card.getByText('Public data from Instagram, not insights of a connected account.', { exact: false })).toBeInTheDocument();
    await user.click(card.getByRole('button', { name: 'Connect a reader' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect a reader of public profiles' }));
    const offered = await dialog.findAllByRole('radio');
    expect(offered).toHaveLength(1);
    expect(offered[0]).toHaveAccessibleName(/^Instagram public profiles/);
    await user.click(dialog.getByRole('button', { name: 'Continue to the provider' }));
    await waitFor(() => expect(server.sent(`POST ${scope}/connections`)).toHaveLength(1));
    expect(server.sent(`POST ${scope}/connections`)[0]?.body).toEqual({ provider: 'instagram_public' });
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id, reader: true });
    expect(goTo).toHaveBeenCalledWith(facebook);
  });

  it('keeps the reader out of the accounts and of the account dialog', async () => {
    fakeApi(world({ [`GET ${list}`]: json(200, publicProfileList({ reader: connected })) }, [reader]) as never);
    const user = userEvent.setup();
    openApp(connectionsPath);
    // The reader is not an account: the accounts are still empty.
    expect(await screen.findByText('Connect the first account')).toBeInTheDocument();
    const card = await section();
    expect(await card.findByText(/Read with the agency's reader/)).toHaveTextContent("Read with the agency's reader @connect.reader, connected for this client.");
    expect(card.getByRole('button', { name: 'Disconnect' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Connect account' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Connect an account' }));
    await dialog.findAllByRole('radio');
    expect(dialog.queryByRole('radio', { name: /Instagram public profiles/ })).not.toBeInTheDocument();
  });

  it('lists the profiles with their counts, naming a hidden or missing count, never 0', async () => {
    fakeApi(
      world({ [`GET ${list}`]: json(200, publicProfileList({ reader: connected, profiles: [brand, quiet], limits: { client: 10, agency: 50, agency_used: 3 } })) }, [reader]) as never,
    );
    openApp(connectionsPath);
    const card = await section();
    const table = within(await card.findByRole('table'));
    const [, first, second] = table.getAllByRole('row');
    expect(first).toHaveTextContent('@olive.brand');
    expect(first).toHaveTextContent('1,200');
    expect(first).toHaveTextContent('48');
    expect(within(first as HTMLElement).getByRole('link', { name: /@olive\.brand/ })).toHaveAttribute('href', 'https://www.instagram.com/olive.brand/');
    expect(second).toHaveTextContent('Not available');
    expect(second).toHaveTextContent('Hidden by the account');
    expect(within(second as HTMLElement).getAllByRole('cell')[2]).not.toHaveTextContent(/^0$/);
    // A post count Instagram returns as 0 is a real 0.
    expect(within(second as HTMLElement).getAllByRole('cell')[3]).toHaveTextContent(/^0$/);
    expect(card.getByText(/Not available means that Instagram returned nothing for the username/)).toBeInTheDocument();
    expect(card.getByText('Profiles for this client: 2 of 10; for the agency: 3 of 50.')).toBeInTheDocument();
  });

  it('asks for one more read and says when the next one can be asked', async () => {
    const later = publicProfile({ read_available_at: '2026-11-30T13:00:00Z', actions: { read: false, remove: true } });
    const server = fakeApi(
      world({
        [`GET ${list}`]: json(200, publicProfileList({ reader: connected, profiles: [brand] })),
        [`POST ${list}/${brand.id}/read`]: json(202, later),
      }, [reader]) as never,
    );
    const user = userEvent.setup();
    openApp(connectionsPath);
    const card = await section();
    server.routes[`GET ${list}`] = json(200, publicProfileList({ reader: connected, profiles: [later] }));
    await user.click(await card.findByRole('button', { name: 'Read now, @olive.brand' }));
    expect(await card.findByText(/will be read within a few minutes/)).toHaveTextContent('@olive.brand will be read within a few minutes.');
    expect(server.sent(`POST ${list}/${brand.id}/read`)).toHaveLength(1);
    expect(await card.findByRole('button', { name: 'Read now, @olive.brand' })).toBeDisabled();
    expect(card.getByText(/Can be read again/)).toBeInTheDocument();
  });

  it('says why a read was refused', async () => {
    fakeApi(
      world({
        [`GET ${list}`]: json(200, publicProfileList({ reader: connected, profiles: [brand] })),
        [`POST ${list}/${brand.id}/read`]: refused(429, 'read_too_soon', { 'Retry-After': '1800' }),
      }, [reader]) as never,
    );
    const user = userEvent.setup();
    openApp(connectionsPath);
    const card = await section();
    await user.click(await card.findByRole('button', { name: 'Read now, @olive.brand' }));
    expect(await card.findByRole('alert')).toHaveTextContent('A profile can be read again one hour after its last requested read.');
  });

  it('adds a profile by its username, with or without the @', async () => {
    const server = fakeApi(world({ [`POST ${list}`]: json(201, brand) }) as never);
    const user = userEvent.setup();
    openApp(connectionsPath);
    const card = await section();
    await user.click(await card.findByRole('button', { name: 'Add a profile' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add a public profile' }));
    const field = dialog.getByLabelText('Instagram username');
    await enter(user, field, 'not a name');
    await user.click(dialog.getByRole('button', { name: 'Add the profile' }));
    expect(await dialog.findByText('Enter a username of 1 to 30 Latin letters, digits, periods or underscores.')).toBeInTheDocument();
    expect(field).toHaveFocus();
    expect(server.sent(`POST ${list}`)).toHaveLength(0);
    await user.clear(field);
    await enter(user, field, ' @Olive.Brand ');
    await user.click(dialog.getByRole('button', { name: 'Add the profile' }));
    await waitFor(() => expect(server.sent(`POST ${list}`)).toHaveLength(1));
    expect(server.sent(`POST ${list}`)[0]?.body).toEqual({ platform: 'instagram', username: 'olive.brand' });
  });

  it('says at the field that a username is already followed', async () => {
    fakeApi(world({ [`POST ${list}`]: refused(409, 'profile_exists') }) as never);
    const user = userEvent.setup();
    openApp(connectionsPath);
    const card = await section();
    await user.click(await card.findByRole('button', { name: 'Add a profile' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Add a public profile' }));
    await enter(user, dialog.getByLabelText('Instagram username'), 'olive.brand');
    await user.click(dialog.getByRole('button', { name: 'Add the profile' }));
    expect(await dialog.findByText('This username is already followed for this client.')).toBeInTheDocument();
  });

  it('removes a profile after asking, with everything read for it', async () => {
    const server = fakeApi(
      world({ [`GET ${list}`]: json(200, publicProfileList({ reader: connected, profiles: [brand] })), [`DELETE ${list}/${brand.id}`]: empty() }, [reader]) as never,
    );
    const user = userEvent.setup();
    openApp(connectionsPath);
    const card = await section();
    await user.click(await card.findByRole('button', { name: 'Remove @olive.brand' }));
    const ask = within(await screen.findByRole('alertdialog', { name: 'Remove @olive.brand?' }));
    expect(ask.getByText('Connect deletes this profile and everything read for it at once. This cannot be undone.')).toBeInTheDocument();
    server.routes[`GET ${list}`] = json(200, publicProfileList({ reader: connected }));
    await user.click(ask.getByRole('button', { name: 'Remove the profile' }));
    await waitFor(() => expect(server.sent(`DELETE ${list}/${brand.id}`)).toHaveLength(1));
    expect(await card.findByText('No public profiles yet')).toBeInTheDocument();
  });

  it('shows a member the profiles without changing them', async () => {
    fakeApi(
      asRole('analyst', world({ [`GET ${list}`]: json(200, publicProfileList({ profiles: [brand], limits: { client: 10, agency: 50, agency_used: null } })) }) as never) as never,
    );
    openApp(connectionsPath);
    const card = await section();
    expect(await card.findByRole('table')).toHaveTextContent('@olive.brand');
    expect(card.getByText('Public profiles are read once an owner or admin of the agency connects its reader.')).toBeInTheDocument();
    for (const name of [/Add a profile/, /Read now, @olive\.brand/, /Remove @olive\.brand/, /Connect a reader/]) {
      expect(card.queryByRole('button', { name })).not.toBeInTheDocument();
    }
    expect(card.getByText('Profiles for this client: 1 of 10.')).toBeInTheDocument();
  });

  it('offers to reconnect this client’s reader when it needs it', async () => {
    const lost = connection({ ...reader, status: 'reconnect_required', status_reason: 'credential_expired', actions: { reconnect: true, disconnect: true } });
    const server = fakeApi(
      world(
        {
          [`GET ${list}`]: json(200, publicProfileList({ reader: { state: 'reconnect_required', connection_id: null, account: null }, profiles: [publicProfile({ state: 'reader_reconnect_required' })] })),
          [`POST ${scope}/connections/${reader.id}/reconnect`]: json(200, { authorization_url: facebook }),
        },
        [lost],
      ) as never,
    );
    const user = userEvent.setup();
    openApp(connectionsPath);
    const card = await section();
    expect(await card.findByText("The agency's reader needs reconnecting")).toBeInTheDocument();
    expect(card.getByText('Reader needs reconnecting')).toBeInTheDocument();
    await user.click(card.getByRole('button', { name: 'Reconnect' }));
    await waitFor(() => expect(server.sent(`POST ${scope}/connections/${reader.id}/reconnect`)).toHaveLength(1));
    expect(pendingConnection.get()).toEqual({ agencyId: agency.id, clientId: client.id, reader: true });
    expect(goTo).toHaveBeenCalledWith(facebook);
  });

  it('names the reader rule when a reader could not be connected', async () => {
    fakeApi(world() as never);
    openApp(`${connectionsPath}?failed=account_unavailable&reader=true`);
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Connect needs exactly one Instagram professional account linked to a Facebook Page you manage.',
    );
  });

  it('reads in Arabic with the same states', async () => {
    preferences.setLanguage('ar');
    fakeApi(world({ [`GET ${list}`]: json(200, publicProfileList({ reader: connected, profiles: [quiet] })) }, [reader]) as never);
    openApp(connectionsPath);
    const card = within((await screen.findByRole('heading', { name: 'الحسابات العامة' })).closest('section') as HTMLElement);
    const table = within(await card.findByRole('table'));
    expect(table.getByText('يخفيه صاحب الحساب')).toBeInTheDocument();
    expect(table.getByText('غير متاح')).toBeInTheDocument();
    expect(table.getByText('@quiet.brand')).toBeInTheDocument();
  });
});

describe('public profiles on Analyze, Content', () => {
  const detail = {
    profile: brand,
    days: [brand.latest],
    media: [
      {
        media_id: '18000000000000002',
        media_type: 'VIDEO',
        product_type: 'REELS',
        published_at: '2026-11-27T18:30:00Z',
        permalink: 'https://www.instagram.com/reel/Syn0002/',
        observed_on: '2026-11-30',
        likes: { value: 75, state: 'observed' },
        comments: { value: 5, state: 'observed' },
        views: { value: 900, state: 'observed' },
      },
      {
        media_id: '18000000000000001',
        media_type: 'IMAGE',
        product_type: 'FEED',
        published_at: '2026-11-28T10:00:00Z',
        permalink: 'https://www.instagram.com/p/Syn0001/',
        observed_on: '2026-11-30',
        likes: { value: null, state: 'hidden' },
        comments: { value: 3, state: 'observed' },
        views: { value: null, state: 'not_returned' },
      },
    ],
  };

  it('shows the latest counts and the recent posts, naming what is hidden or not returned', async () => {
    fakeApi(
      world({
        [`GET ${list}`]: json(200, publicProfileList({ reader: connected, profiles: [brand] })),
        [`GET ${list}/${brand.id}`]: json(200, detail),
      }) as never,
    );
    openApp(`${scope}/content`);
    const panel = within((await screen.findByRole('heading', { name: 'Public profiles' })).closest('article') as HTMLElement);
    expect(panel.getByText(/apart from the insights of its connected accounts/)).toBeInTheDocument();
    expect(await panel.findByText('1,200')).toBeInTheDocument();
    expect(panel.getByText('Following').nextElementSibling).toHaveTextContent('Not returned by Instagram');
    // R029-01: the day and the time of the latest read are said, not the message's name.
    const asOf = panel.getByText(/^As of /);
    expect(asOf).toHaveTextContent(/^As of .+, read .+\.$/);
    expect(asOf.querySelector('time')).not.toBeNull();
    expect(panel.queryByText('analyze.public.asOf')).toBeNull();
    const posts = within(await panel.findByRole('table', { name: 'Recent posts' }));
    const [, reel, photo] = posts.getAllByRole('row');
    expect(reel).toHaveTextContent('Reel');
    expect(reel).toHaveTextContent('900');
    expect(photo).toHaveTextContent('Photo');
    expect(photo).toHaveTextContent('Hidden by the account');
    expect(photo).toHaveTextContent('Not returned by Instagram');
    expect(within(photo as HTMLElement).getAllByRole('cell')[2]).not.toHaveTextContent('0');
  });

  it('says when no public profile is followed, with the way to add one', async () => {
    fakeApi(world() as never);
    openApp(`${scope}/content`);
    const panel = within((await screen.findByRole('heading', { name: 'Public profiles' })).closest('article') as HTMLElement);
    expect(await panel.findByText('No public profiles')).toBeInTheDocument();
    expect(panel.getByRole('link', { name: 'Open Connections' })).toHaveAttribute('href', `${scope}/connections`);
  });
});
