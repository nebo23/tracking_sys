import { isIdentifier } from '@/lib/identifier';

// While the browser is at a provider, the application remembers which client the person was
// connecting, so the return leads back to that client. Only the two identifiers are kept, with
// the page and whether a store was connected, for this tab only, and they are removed when the
// person returns. The outcome itself comes from the API; this record grants nothing.
const KEY = 'connect.pendingConnection';

/** The page that started the connection, and that the return leads back to. */
export type ConnectionPlace = 'connections' | 'integrations';

export interface PendingConnection {
  agencyId: string;
  clientId: string;
  place?: ConnectionPlace;
  /**
   * A store (021-B1.1) is connected only once in all of Connect, so its refusal as already
   * connected names that rule instead of the client.
   */
  store?: true;
  /**
   * A reader of public profiles (021-IG-P) needs exactly one Instagram professional account linked
   * to a Facebook Page, so its refusal names that rule.
   */
  reader?: true;
  /** A forms account (021-A3.2) returns to the Forms tab of the Integrations page. */
  forms?: true;
  /** A bookings account (021-A4.1) returns to the Bookings tab of the Integrations page. */
  bookings?: true;
  /** A CRM account (021-A4.2) returns to the Bookings tab too, where its HighLevel card is. */
  crm?: true;
}

export const pendingConnection = {
  set(pending: PendingConnection): void {
    try {
      window.sessionStorage.setItem(KEY, JSON.stringify(pending));
    } catch {
      // Storage is unavailable: the return page offers the list of clients instead.
    }
  },
  /** The record of a connection that was started in this tab, if there is one. */
  get(): PendingConnection | null {
    try {
      const stored = window.sessionStorage.getItem(KEY);
      if (stored === null) return null;
      const value: unknown = JSON.parse(stored);
      if (typeof value !== 'object' || value === null) return null;
      const { agencyId, clientId, place, store, reader, forms, bookings, crm } = value as Record<string, unknown>;
      if (!isIdentifier(agencyId) || !isIdentifier(clientId)) return null;
      return {
        agencyId,
        clientId,
        ...(place === 'integrations' ? { place } : {}),
        ...(store === true ? { store } : {}),
        ...(reader === true ? { reader } : {}),
        ...(forms === true ? { forms } : {}),
        ...(bookings === true ? { bookings } : {}),
        ...(crm === true ? { crm } : {}),
      };
    } catch {
      return null;
    }
  },
  /** Removes the record, so it serves one return only. */
  clear(): void {
    try {
      window.sessionStorage.removeItem(KEY);
    } catch {
      // Nothing was stored.
    }
  },
};
