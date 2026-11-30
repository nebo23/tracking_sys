import { queryOptions } from '@tanstack/react-query';

import { api, call } from './client';
import { clientKey } from './clients';
import type { components } from './schema';

// Instagram public profiles (021-IG-P, D-122): public Business and Creator accounts a client
// tracks by username, read through the agency's reader. Every count carries its state; a
// missing count is null, never 0.
export type PublicProfileList = components['schemas']['PublicProfileList'];
export type PublicProfile = components['schemas']['PublicProfileItem'];
export type PublicProfileDetail = components['schemas']['PublicProfileDetail'];
export type PublicMedia = components['schemas']['PublicMediaItem'];
export type PublicCount = components['schemas']['PublicCount'];
export type PublicAccountDay = components['schemas']['PublicAccountDay'];
export type PublicReader = components['schemas']['PublicReader'];

const scope = (agencyId: string, clientId: string) => ({ params: { path: { agency_id: agencyId, client_id: clientId } } });
const one = (agencyId: string, clientId: string, profileId: string) => ({
  params: { path: { agency_id: agencyId, client_id: clientId, profile_id: profileId } },
});

export const publicProfilesKey = (agencyId: string, clientId: string) => clientKey(agencyId, clientId, 'public-profiles');

/** The client's tracked public profiles, the reader's state and the limits. */
export const publicProfilesQuery = (agencyId: string, clientId: string) =>
  queryOptions({
    queryKey: publicProfilesKey(agencyId, clientId),
    queryFn: () => call(api.GET('/agencies/{agency_id}/clients/{client_id}/public-profiles', scope(agencyId, clientId))),
  });

/** One profile's daily counts for the last `days` days and its recent posts with their latest counts. */
export const publicProfileQuery = (agencyId: string, clientId: string, profileId: string, days = 30) =>
  queryOptions({
    queryKey: [...publicProfilesKey(agencyId, clientId), profileId, days] as const,
    queryFn: () =>
      call(
        api.GET('/agencies/{agency_id}/clients/{client_id}/public-profiles/{profile_id}', {
          params: { path: { agency_id: agencyId, client_id: clientId, profile_id: profileId }, query: { days } },
        }),
      ),
  });

/** Adds a public account by its username (Owner or Admin). */
export function addPublicProfile(agencyId: string, clientId: string, username: string) {
  return call(
    api.POST('/agencies/{agency_id}/clients/{client_id}/public-profiles', {
      ...scope(agencyId, clientId),
      body: { platform: 'instagram', username },
    }),
  );
}

/** Removes a profile and everything read for it, at once (Owner or Admin). */
export function removePublicProfile(agencyId: string, clientId: string, profileId: string) {
  return call(api.DELETE('/agencies/{agency_id}/clients/{client_id}/public-profiles/{profile_id}', one(agencyId, clientId, profileId)));
}

/** Asks for one more read of a profile, at most one per hour (Owner or Admin). */
export function requestPublicRead(agencyId: string, clientId: string, profileId: string) {
  return call(api.POST('/agencies/{agency_id}/clients/{client_id}/public-profiles/{profile_id}/read', one(agencyId, clientId, profileId)));
}
