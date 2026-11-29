import { queryOptions, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef } from 'react';

import { api, call } from './client';
import { isApiError } from './errors';
import type { components } from './schema';

export type AgreementVersions = components['schemas']['AgreementVersions'];
/** The versions a person accepts by ticking the agreement box: the ones the API names as current. */
export type AcceptedAgreements = components['schemas']['AgreementAcceptance'];

export const agreementsKey = ['agreements'] as const;

/** The current Terms of Service and Privacy Policy versions (017-A). */
export const agreementsQuery = queryOptions({
  queryKey: agreementsKey,
  queryFn: () => call(api.GET('/auth/agreements')),
  staleTime: 5 * 60_000,
});

/**
 * The versions to send with a sign-in or a registration, read again once they are out of date.
 * Like the request it belongs to, a failed read is not tried again: the person sees why at once.
 */
export async function currentAgreements(queryClient: QueryClient): Promise<AcceptedAgreements> {
  const { terms, privacy } = await queryClient.fetchQuery({ ...agreementsQuery, retry: false });
  return { terms, privacy };
}

/**
 * The versions a form shows when it opens, which are the ones a person accepts by ticking its box
 * (O8 of the 018 merge review). The form sends these, so terms that change while it is open are
 * refused (A03) instead of being sent as accepted. After that refusal, `forget` makes the next
 * attempt read the new versions.
 */
export function useOpenedAgreements(): { read: () => Promise<AcceptedAgreements>; forget: () => void } {
  const queryClient = useQueryClient();
  const seen = useRef<AcceptedAgreements | null>(null);
  useEffect(() => {
    let mounted = true;
    currentAgreements(queryClient).then(
      (read) => {
        if (mounted && !seen.current) seen.current = read;
      },
      // A failed read is tried again when the form is sent, where its sentence can be shown.
      () => undefined,
    );
    return () => {
      mounted = false;
    };
  }, [queryClient]);
  return useMemo(
    () => ({
      read: async () => seen.current ?? (seen.current = await currentAgreements(queryClient)),
      forget: () => {
        seen.current = null;
        forgetAgreements(queryClient);
      },
    }),
    [queryClient],
  );
}

/** The API refused the versions it was sent: they changed while the page was open. */
export function isAgreementRequired(error: unknown): boolean {
  return isApiError(error) && error.code === 'agreement_required';
}

/** Drops the cached versions, so that the next attempt reads the new ones. */
export function forgetAgreements(queryClient: QueryClient): void {
  queryClient.removeQueries({ queryKey: agreementsKey });
}

/** The address that starts Google sign-in with the accepted versions (GET /auth/google/start). */
export function googleStartAddress(apiOrigin: string, accepted: AcceptedAgreements): string {
  const query = new URLSearchParams({ terms: accepted.terms, privacy: accepted.privacy });
  return `${apiOrigin}/auth/google/start?${query.toString()}`;
}
