import { useQuery, useSuspenseQuery } from '@tanstack/react-query';
import { Link, Outlet, useLocation, useRouter } from '@tanstack/react-router';
import { useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { agencyQuery } from '@/api/agencies';
import { billingQuery } from '@/api/billing';
import { clientQuery } from '@/api/clients';
import type { ErrorMessage } from '@/api/errors';
import { sessionQuery } from '@/api/session';
import { Icon } from '@/components/Icon';
import { Logo } from '@/components/Logo';
import { Main } from '@/components/Main';
import { ErrorNotice, Notice } from '@/components/Notice';

import { isManager, useCurrentAgency, useTenantAddress } from '../agency';
import { billingEnabled } from '../config';
import { useForgetWhatWasLeft } from '../tenant';
import { useSignOut } from '../useSignOut';

import { AccountMenu } from './AccountMenu';
import { BrandMark, BrandWordmark, useAgencyBrand } from './AgencyBrand';
import {
  type Destination,
  type DestinationGroup,
  accountDestination,
  agencyGroups,
  clientGroups,
  clientPhoneDestinations,
  clientsDestination,
  firstAgencyDestination,
} from './navigation';
import { MoreTab } from './MoreTab';
import { Switcher } from './Switcher';

const active = { className: 'is-active' };

/** The most destinations the phone tab bar holds side by side. */
const PHONE_TABS = 5;

const skipToMain = (event: { preventDefault: () => void }) => {
  event.preventDefault();
  document.getElementById('main')?.focus();
};

function NavLink({ destination }: { destination: Destination }) {
  return (
    <Link className="c-nav__item" {...destination.link} activeOptions={{ exact: destination.exact ?? false }} activeProps={active}>
      <Icon name={destination.icon} />
      <FormattedMessage id={destination.label} />
    </Link>
  );
}

/** The frame of the signed-in application: sidebar, top bar, the page, and a tab bar on phones. */
export function Shell() {
  const intl = useIntl();
  const router = useRouter();
  const { data: session } = useSuspenseQuery(sessionQuery);
  const access = useCurrentAgency();
  const address = useTenantAddress();
  useForgetWhatWasLeft(access?.agency_id);

  const agencyId = access?.agency_id ?? '';
  // The client level exists only inside the agency that the address names.
  const clientId = access && address.agencyId === access.agency_id ? address.clientId : undefined;
  // A client viewer may not read the agency's profile, and the API refuses the profile of a closing
  // agency (017-A), so neither name is asked for.
  const mayNameAgency = access !== undefined && access.role !== 'client_viewer' && access.status !== 'closing';
  // A closing agency has one page, and the API refuses its clients as well. That page is drawn as
  // B15, with its top bar only. On a page whose address names no agency (the account page) the
  // switcher stays, to move to another agency, and the closing agency offers no destination of its own.
  const closingAgency = access?.status === 'closing';
  const closingPage = closingAgency && address.agencyId === access.agency_id;
  const agency = useQuery({ ...agencyQuery(agencyId), enabled: mayNameAgency });
  const client = useQuery({ ...clientQuery(agencyId, clientId ?? ''), enabled: clientId !== undefined });
  // An agency on hold (017-C) says so on every page to its Owners and Admins, who may read its
  // billing (O7). Nothing stops; only new clients, people, connections and links are refused.
  const billing = useQuery({ ...billingQuery(agencyId), enabled: billingEnabled && !closingAgency && isManager(access?.role), retry: false });
  const onHold = billing.data?.standing === 'hold';
  // A client viewer sees the agency's own name and logo in place of Connect's (D8).
  const brand = useAgencyBrand(agencyId, access?.role === 'client_viewer' && !closingAgency);

  const pathname = useLocation({ select: (location) => location.pathname });
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const leave = useSignOut(setProblem);
  // Gone for a moment while a session ends and the sign-in screen takes over.
  if (!session) return null;

  let groups: DestinationGroup[] = [{ key: 'start', items: [firstAgencyDestination] }];
  if (access) groups = clientId ? clientGroups(access.agency_id, clientId, isManager(access.role)) : closingAgency ? [] : agencyGroups(access.agency_id, access.role, billingEnabled);
  const level = groups.flatMap((group) => group.items);
  // On a phone the way back to the list of clients is a tab of its own. Five tabs share the width:
  // inside a client the rest of its menu is under More (D5); at the agency level, when there are
  // more, the account is left to the menu in the top bar, which every width shows.
  const inClient = access !== undefined && clientId !== undefined;
  const tabs = inClient
    ? [clientsDestination(access.agency_id), ...level.filter((destination) => clientPhoneDestinations.includes(destination.key))]
    : [...level];
  const more = inClient ? [...level.filter((destination) => !clientPhoneDestinations.includes(destination.key)), accountDestination] : [];
  if (!inClient && tabs.length < PHONE_TABS) tabs.push(accountDestination);

  const isHere = (destination: Destination) => {
    const href = router.buildLocation(destination.link).pathname;
    return destination.exact ? pathname === href : pathname === href || pathname.startsWith(`${href}/`);
  };
  const here = [...level, accountDestination].find(isHere);

  const signOut = () => {
    if (leave.isPending) return;
    setProblem(null);
    leave.mutate(false);
  };

  if (closingPage) {
    return (
      <div className="l-app a-app--single">
        <a className="a-skip" href="#main" onClick={skipToMain}>
          <FormattedMessage id="shell.skip" />
        </a>
        <header className="l-topbar">
          <Link className="c-logo" to="/" activeOptions={{ exact: true }} activeProps={{}}>
            <Logo />
          </Link>
          <div className="l-cluster u-end">
            <AccountMenu user={session.user} onSignOut={signOut} />
          </div>
        </header>
        <Main className="l-page a-shell__page" id="main" tabIndex={-1}>
          <ErrorNotice message={problem} />
          <Outlet />
        </Main>
      </div>
    );
  }

  const agencyName = agency.data?.name ?? (mayNameAgency ? <span className="c-skel a-skel--name" /> : null);
  const separator = <Icon name="chevron-right" size="xs" mirror />;

  return (
    <div className="l-app">
      <a className="a-skip" href="#main" onClick={skipToMain}>
        <FormattedMessage id="shell.skip" />
      </a>

      <aside className="l-sidebar" aria-label={intl.formatMessage({ id: 'shell.sidebar' })}>
        {/* The start page is no page of its own: the logo never marks itself as the current page. */}
        <Link className={brand ? 'c-logo a-brand' : 'c-logo'} to="/" activeOptions={{ exact: true }} activeProps={{}}>
          {brand ? <BrandWordmark brand={brand} /> : <Logo />}
        </Link>
        {access ? <Switcher current={access} clientId={clientId} /> : null}
        <nav className="c-nav u-grow" aria-label={intl.formatMessage({ id: 'shell.nav.primary' })}>
          {groups.map((group) => (
            <div
              key={group.key}
              className="c-nav__group"
              role={group.label ? 'group' : undefined}
              aria-labelledby={group.label ? `nav-${group.key}` : undefined}
            >
              {group.label ? (
                <p className="c-nav__label" id={`nav-${group.key}`}>
                  <FormattedMessage id={group.label} />
                </p>
              ) : null}
              {group.items.map((destination) => (
                <NavLink key={destination.key} destination={destination} />
              ))}
            </div>
          ))}
          <div className="c-nav__group a-nav__end">
            <NavLink destination={accountDestination} />
          </div>
        </nav>
      </aside>

      <div className="l-main">
        <header className="l-topbar">
          <Link className="a-phone" to="/" activeOptions={{ exact: true }} activeProps={{}}>
            {brand ? <BrandMark brand={brand} /> : <Logo variant="mark" height={28} />}
          </Link>
          <div className="a-phone u-grow">{access ? <Switcher current={access} clientId={clientId} compact /> : null}</div>
          <nav className="c-crumbs a-desktop" aria-label={intl.formatMessage({ id: 'shell.breadcrumb' })}>
            {access && clientId ? (
              <>
                <Link to="/agencies/$agencyId/clients" params={{ agencyId: access.agency_id }} activeOptions={{ exact: true }} activeProps={{}}>
                  {agency.data?.name ?? (
                    // While the name loads, or for a client viewer who may not read it, the link still has a name.
                    <>
                      {mayNameAgency ? <span className="c-skel a-skel--name" aria-hidden="true" /> : null}
                      <span className={mayNameAgency ? 'u-sr' : undefined}>
                        <FormattedMessage id="shell.nav.clients" />
                      </span>
                    </>
                  )}
                </Link>
                {separator}
                <span>{client.data?.name ?? <span className="c-skel a-skel--name" />}</span>
                {separator}
              </>
            ) : null}
            {access && !clientId && agencyName ? (
              <>
                <span>{agencyName}</span>
                {separator}
              </>
            ) : null}
            <strong aria-current="page">{here ? <FormattedMessage id={here.label} /> : null}</strong>
          </nav>
          <div className="l-cluster u-end">
            <AccountMenu user={session.user} onSignOut={signOut} />
          </div>
        </header>

        <Main className="l-page a-shell__page" id="main" tabIndex={-1}>
          <ErrorNotice message={problem} />
          {onHold && access ? (
            <Notice tone="warning">
              <FormattedMessage id="billing.holdNotice" />{' '}
              <Link to="/agencies/$agencyId/billing" params={{ agencyId: access.agency_id }}>
                <FormattedMessage id="billing.holdNotice.link" />
              </Link>
            </Notice>
          ) : null}
          <Outlet />
        </Main>

        <nav className="c-tabbar a-tabbar" aria-label={intl.formatMessage({ id: 'shell.nav.phone' })}>
          {tabs.map((destination) => (
            <Link
              key={destination.key}
              className="c-tabbar__item"
              {...destination.link}
              activeOptions={{ exact: destination.exact ?? false }}
              activeProps={active}
            >
              <Icon name={destination.icon} size="md" />
              <FormattedMessage id={destination.shortLabel ?? destination.label} />
            </Link>
          ))}
          {more.length > 0 ? <MoreTab destinations={more} pathname={pathname} /> : null}
        </nav>
      </div>
    </div>
  );
}
