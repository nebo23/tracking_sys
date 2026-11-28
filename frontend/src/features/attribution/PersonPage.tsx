import { useInfiniteQuery, useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { getRouteApi, Link } from '@tanstack/react-router';
import { Fragment, useState, type ReactNode } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { describeError, type ErrorMessage } from '@/api/errors';
import {
  erasePerson,
  journeyQuery,
  minorAmount,
  personLabel,
  personQuery,
  personRevenueQuery,
  type JourneyEntry,
  type JourneyEventType,
  type PersonErasure,
  type PersonKey,
  type PersonProfile,
} from '@/api/identity';
import { useClient } from '@/app/tenant';
import { Badge } from '@/components/Badge';
import { Checkbox } from '@/components/Choice';
import { FormDialog } from '@/components/FormDialog';
import { Icon, type IconName } from '@/components/Icon';
import { ListNone, QueryStates } from '@/components/ListStates';
import { ErrorNotice, Notice } from '@/components/Notice';
import { PageHeading, usePageTitle } from '@/components/PageHeading';
import { TableScroll } from '@/components/TableScroll';
import { Day, Moment } from '@/components/Time';
import type { MessageId } from '@/i18n';
import { cx } from '@/lib/cx';

import { Card } from '../analyze/parts';
import { money } from '../analyze/shared';
import { afterErasure, ErasureOutcome } from '../privacy/PrivacyPage';
import { FlagNotes, Sentences, StageBadge, identityRefused, touchParts } from './people';

const route = getRouteApi('/workspace/agencies/$agencyId/clients/$clientId/attribution/people/$personId');

const events: Record<JourneyEventType, { icon: IconName; title: MessageId }> = {
  page_view: { icon: 'eye', title: 'people.event.page_view' },
  link_click: { icon: 'link', title: 'people.event.link_click' },
  form_submit: { icon: 'file-text', title: 'people.event.form_submit' },
  lead_signal: { icon: 'user-plus', title: 'people.event.lead_signal' },
  purchase_signal: { icon: 'banknote', title: 'people.event.purchase_signal' },
};

/**
 * One person's journey (C11; D6 of the entry review of the remaining screens): their stage, how
 * they were identified, every touch in the order it happened and, with financial access, the
 * verified sales associated with them. It only reads. Identifiers are named by their kind and the
 * way they were checked, never by their value, which the API does not return.
 */
export function PersonPage() {
  usePageTitle('people.page.title');
  const { agencyId, clientId, manager } = useClient();
  const { personId } = route.useParams();
  // Once the person is erased, nothing of them is read again.
  const [erased, setErased] = useState<PersonErasure | null>(null);
  const [erasing, setErasing] = useState(false);
  const person = useQuery({ ...personQuery(agencyId, clientId, personId), enabled: erased === null });
  const back = (
    <Link className="c-btn c-btn--secondary" to="/agencies/$agencyId/clients/$clientId/attribution" params={{ agencyId, clientId }} search={{ tab: 'people' }}>
      <Icon name="arrow-left" size="sm" mirror />
      <FormattedMessage id="people.back" />
    </Link>
  );
  const profile = person.data;
  return (
    <>
      <div className="c-pagehead">
        <div>
          <PageHeading>
            {profile ? (
              <FormattedMessage id="people.person" values={{ label: <bdi dir="ltr">{personLabel(profile.id)}</bdi> }} />
            ) : (
              <FormattedMessage id="people.page.title" />
            )}
          </PageHeading>
          <p className="c-pagehead__lead">
            <FormattedMessage id="people.page.lead" />
          </p>
        </div>
        <div className="l-cluster">
          {back}
          {manager && profile && !erased ? (
            <button type="button" className="c-btn c-btn--danger-quiet" onClick={() => setErasing(true)}>
              <Icon name="trash-2" size="sm" />
              <FormattedMessage id="people.erase.open" />
            </button>
          ) : null}
        </div>
      </div>
      {erasing && profile ? (
        <EraseDialog
          agencyId={agencyId}
          clientId={clientId}
          personId={profile.id}
          onErased={(erasure) => {
            setErased(erasure);
            setErasing(false);
          }}
          onClose={() => setErasing(false)}
        />
      ) : null}
      {erased ? <Erased agencyId={agencyId} clientId={clientId} erasure={erased} /> : null}
      {erased ? null : <PersonState agencyId={agencyId} clientId={clientId} personId={personId} person={person} />}
    </>
  );
}

function PersonState({ agencyId, clientId, personId, person }: { agencyId: string; clientId: string; personId: string; person: UseQueryResult<PersonProfile> }) {
  const profile = person.data;
  return (
    <>
      {!profile && person.isError && identityRefused(person.error) ? (
        <ListNone>
          <FormattedMessage id="people.refused" />
        </ListNone>
      ) : null}
      {!profile && !(person.isError && identityRefused(person.error)) ? <QueryStates query={person} /> : null}
      {profile ? <Profile agencyId={agencyId} clientId={clientId} personId={personId} profile={profile} /> : null}
    </>
  );
}

/** Erases the person at their request (D7), after saying what goes; it cannot be undone. */
function EraseDialog({ agencyId, clientId, personId, onErased, onClose }: { agencyId: string; clientId: string; personId: string; onErased: (erasure: PersonErasure) => void; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [objected, setObjected] = useState(false);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const erase = useMutation({
    mutationFn: () => erasePerson(agencyId, clientId, { subject_id: personId }, objected),
    async onSuccess(erasure) {
      onErased(erasure);
      await afterErasure(queryClient, agencyId, clientId);
    },
    onMutate: () => setProblem(null),
    onError: (failure) => setProblem(describeError(failure)),
  });
  return (
    <FormDialog
      isOpen
      alert
      tone="danger"
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="people.erase.title" values={{ label: personLabel(personId) }} />}
      submitLabel={<FormattedMessage id="privacy.erase.submit" />}
      busy={erase.isPending}
      onSubmit={() => erase.mutate()}
    >
      <p>
        <FormattedMessage id="privacy.erase.text" />
      </p>
      <ErrorNotice message={problem} />
      <Checkbox id="erase-this-person-objected" checked={objected} onChange={setObjected}>
        <FormattedMessage id="privacy.erase.objected" />
      </Checkbox>
    </FormDialog>
  );
}

/** What is left of the page once the person is erased: the outcome, and where a waiting request is settled. */
function Erased({ agencyId, clientId, erasure }: { agencyId: string; clientId: string; erasure: PersonErasure }) {
  const waits = erasure.status === 'on_hold' || erasure.status === 'paused_for_clarification';
  return (
    <>
      <ErasureOutcome erasure={erasure} />
      {waits ? (
        <p>
          <Link to="/agencies/$agencyId/clients/$clientId/privacy" params={{ agencyId, clientId }}>
            <FormattedMessage id="people.erase.privacy" />
          </Link>
        </p>
      ) : null}
    </>
  );
}

function Profile({ agencyId, clientId, personId, profile }: { agencyId: string; clientId: string; personId: string; profile: PersonProfile }) {
  return (
    <>
      {profile.id !== profile.requested_id ? (
        <Notice tone="info">
          <FormattedMessage id="people.merged" />
        </Notice>
      ) : null}
      {profile.review_items > 0 ? (
        <Notice tone="warning">
          <FormattedMessage id="people.review" values={{ count: profile.review_items }} />
        </Notice>
      ) : null}
      <Summary profile={profile} />
      <Identification keys={profile.keys} />
      <Journey agencyId={agencyId} clientId={clientId} personId={personId} />
      <Sales agencyId={agencyId} clientId={clientId} personId={personId} qualification={profile.customer_qualification} />
    </>
  );
}

function Summary({ profile }: { profile: PersonProfile }) {
  const intl = useIntl();
  const seen = (value: string | null) => (value ? <Moment value={value} /> : <FormattedMessage id="people.summary.notSeen" />);
  const touch = (parts: ReactNode[]) => (parts.length > 0 ? <Sentences parts={parts} /> : <FormattedMessage id="people.touch.direct" />);
  const rows: Array<[MessageId, ReactNode]> = [
    ['people.summary.stage', <StageBadge key="stage" stage={profile.stage} />],
    ['people.summary.first', seen(profile.first_seen_at)],
    ['people.summary.last', seen(profile.last_seen_at)],
    ['people.summary.touches', <span key="touches" className="u-num">{intl.formatNumber(profile.touchpoints)}</span>],
    ['people.summary.devices', <span key="devices" className="u-num">{intl.formatNumber(profile.device_subjects)}</span>],
  ];
  if (profile.first_touch) rows.push(['people.summary.firstTouch', touch(touchParts(profile.first_touch))]);
  if (profile.last_touch) rows.push(['people.summary.lastTouch', touch(touchParts(profile.last_touch))]);
  return (
    <Card title={<FormattedMessage id="people.summary.title" />}>
      <dl className="c-dl">
        {rows.map(([label, value]) => (
          <Fragment key={label}>
            <dt>
              <FormattedMessage id={label} />
            </dt>
            <dd>{value}</dd>
          </Fragment>
        ))}
      </dl>
      <FlagNotes items={profile.flags} />
      {profile.customer_qualification === 'permission_unavailable' ? (
        <p className="u-secondary">
          <FormattedMessage id="people.summary.customerHidden" />
        </p>
      ) : null}
    </Card>
  );
}

const kinds: Record<string, MessageId> = {
  email: 'people.keys.kind.email',
  phone: 'people.keys.kind.phone',
  customer_ref: 'people.keys.kind.customer_ref',
};
const methods: Record<string, MessageId> = {
  email_code: 'people.keys.method.email_code',
  email_link: 'people.keys.method.email_link',
  account_verified_email: 'people.keys.method.account_verified_email',
  phone_code: 'people.keys.method.phone_code',
  account_verified_phone: 'people.keys.method.account_verified_phone',
  account_login: 'people.keys.method.account_login',
};

function Identification({ keys }: { keys: PersonKey[] }) {
  return (
    <Card title={<FormattedMessage id="people.keys.title" />} subtitle={<FormattedMessage id="people.keys.lead" />}>
      {keys.length === 0 ? (
        <p className="u-secondary">
          <FormattedMessage id="people.keys.none" />
        </p>
      ) : (
        <dl className="c-dl">
          {keys.map((key, index) => (
            // A person has at most a few keys, in the order of their kind and creation.
            <Fragment key={`${key.kind}-${index}`}>
              <dt>
                <FormattedMessage id={kinds[key.kind] ?? 'people.keys.kind.other'} />
              </dt>
              <dd>
                <FormattedMessage id={(key.method ? methods[key.method] : undefined) ?? 'people.keys.method.other'} />
                {key.verified_at ? (
                  <>
                    {' '}
                    <FormattedMessage id="people.keys.verified" values={{ when: <Moment value={key.verified_at} /> }} />
                  </>
                ) : null}
                {key.contested ? (
                  <>
                    {' '}
                    <Badge tone="warning" icon="triangle-alert">
                      <FormattedMessage id="people.keys.contested" />
                    </Badge>
                  </>
                ) : null}
              </dd>
            </Fragment>
          ))}
        </dl>
      )}
    </Card>
  );
}

function Journey({ agencyId, clientId, personId }: { agencyId: string; clientId: string; personId: string }) {
  const journey = useInfiniteQuery(journeyQuery(agencyId, clientId, personId));
  const entries = journey.data?.pages.flatMap((page) => page.entries) ?? [];
  return (
    <Card
      title={<FormattedMessage id="people.journey.title" />}
      subtitle={<FormattedMessage id="people.journey.lead" />}
      footer={
        journey.hasNextPage ? (
          <button type="button" className="c-btn c-btn--secondary c-btn--sm" disabled={journey.isFetchingNextPage} onClick={() => void journey.fetchNextPage()}>
            <FormattedMessage id="people.journey.more" />
          </button>
        ) : undefined
      }
    >
      <QueryStates query={journey} />
      {journey.isSuccess && entries.length === 0 ? (
        <p className="u-secondary">
          <FormattedMessage id="people.journey.none" />
        </p>
      ) : null}
      {entries.length > 0 ? (
        <ol className="c-timeline">
          {entries.map((entry) => (
            <JourneyItem key={entry.event_id} entry={entry} />
          ))}
        </ol>
      ) : null}
    </Card>
  );
}

function JourneyItem({ entry }: { entry: JourneyEntry }) {
  const intl = useIntl();
  // An event type this screen does not know is still shown, as another event.
  const known = Object.hasOwn(events, entry.type) ? events[entry.type] : undefined;
  const lead = entry.type === 'lead_signal' && entry.trust === 'trusted_sender';
  const title: MessageId = entry.type === 'lead_signal' && !lead ? 'people.event.lead_signal.browser' : (known?.title ?? 'people.event.other');
  const parts: ReactNode[] = [
    <Moment key="when" value={entry.occurred_at} />,
    ...touchParts(entry.provenance),
    <FormattedMessage key="device" id="people.journey.device" values={{ number: entry.evidence.device_subject.replace(/^device-/, '') }} />,
    <FormattedMessage key="trust" id={entry.trust === 'trusted_sender' ? 'people.journey.trusted' : 'people.journey.browser'} />,
  ];
  if (entry.late) parts.push(<FormattedMessage key="late" id="people.journey.late" values={{ received: intl.formatDate(new Date(entry.received_at), { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) }} />);
  return (
    <li className="c-timeline__item">
      <span className={cx('c-timeline__node', lead && 'is-conversion')}>
        <Icon name={known?.icon ?? 'circle-dot'} />
      </span>
      <div>
        <p className="c-timeline__title">
          <FormattedMessage id={title} />
        </p>
        <p className="c-timeline__meta">
          <Sentences parts={parts} />
        </p>
        {entry.type === 'purchase_signal' ? (
          <p className="c-timeline__meta">
            <FormattedMessage id="people.event.purchase_signal.note" />
          </p>
        ) : null}
      </div>
    </li>
  );
}

function Sales({ agencyId, clientId, personId, qualification }: { agencyId: string; clientId: string; personId: string; qualification: PersonProfile['customer_qualification'] }) {
  const intl = useIntl();
  // Without financial access the API refuses this read; the page says so without asking.
  const allowed = qualification !== 'permission_unavailable';
  const revenue = useQuery({ ...personRevenueQuery(agencyId, clientId, personId), enabled: allowed });
  const sales = revenue.data?.sales ?? [];
  return (
    <Card title={<FormattedMessage id="people.sales.title" />} subtitle={<FormattedMessage id="people.sales.lead" />} flush={allowed && sales.length > 0}>
      {!allowed || (revenue.isError && identityRefused(revenue.error)) ? (
        <p className="u-secondary">
          <FormattedMessage id="analyze.finance.refused" />
        </p>
      ) : (
        <QueryStates query={revenue} />
      )}
      {allowed && revenue.isSuccess && sales.length === 0 ? (
        <p className="u-secondary">
          <FormattedMessage id="people.sales.none" />
        </p>
      ) : null}
      {sales.length > 0 ? (
        <TableScroll label={intl.formatMessage({ id: 'people.sales.title' })}>
          <table className="c-table">
            <thead>
              <tr>
                <th scope="col">
                  <FormattedMessage id="people.sales.column.day" />
                </th>
                <th scope="col" className="is-num">
                  <FormattedMessage id="people.sales.column.captured" />
                </th>
                <th scope="col" className="is-num">
                  <FormattedMessage id="people.sales.column.net" />
                </th>
              </tr>
            </thead>
            <tbody>
              {sales.map((sale) => (
                <tr key={sale.association_id}>
                  <th scope="row">
                    <Day value={sale.sale_effective_at} />
                  </th>
                  <td className="is-num">
                    <span className="u-num">{money(intl, minorAmount(sale.captured_minor, sale.currency_exponent), sale.currency, sale.currency_exponent)}</span>
                  </td>
                  <td className="is-num">
                    <span className="u-num">{money(intl, minorAmount(sale.net_minor, sale.currency_exponent), sale.currency, sale.currency_exponent)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      ) : null}
    </Card>
  );
}
