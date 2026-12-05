import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import type { ReactNode } from 'react';
import { FormattedDate, FormattedMessage, useIntl } from 'react-intl';

import {
  contentFunnelReportQuery,
  type ContentFunnelFreshness,
  type ContentFunnelHealth,
  type ContentFunnelItem,
  type ContentFunnelMeasure,
  type ContentFunnelReport,
  type ContentFunnelRevenue,
  type ContentFunnelRow,
  type ContentFunnelStages,
  type ModelVersion,
  type ReportScope,
} from '@/api/reports';
import { Badge } from '@/components/Badge';
import { QueryStates } from '@/components/ListStates';
import { Notice } from '@/components/Notice';
import { TableScroll } from '@/components/TableScroll';
import { RelativeTime } from '@/components/Time';
import type { MessageId } from '@/i18n';

import { Card, FreshnessBadge, NoValue, ProvisionalBadge, useCount, useMetricName } from '../analyze/parts';
import { money } from '../analyze/shared';
import { streamName } from '../analyze/states';
import { providerLabel } from '../connections/providers';
import { FunnelFigures } from './FunnelTab';
import { Amounts, FreshnessNotice, GroupName, NeedsFinance } from './parts';
import { attributionReason, contentStageReason, deliveryReason, shareText } from './states';

// The figures a post or video shows first, when it has them. At most three are shown here; the
// Content page and the CSV keep the others.
const preferred = ['views', 'reach', 'likes', 'comments', 'shares', 'saved', 'total_interactions', 'engagedViews', 'estimatedMinutesWatched'];
const MOST_MEASURES = 3;

interface ContentSaleTabProps {
  scope: ReportScope;
  version: ModelVersion | undefined;
}

/**
 * Content to sale (021-A7, D-122 GP-05): the funnel by content, with the posts and videos each
 * content reference names and their latest lifetime figures, where the range's verified net went,
 * the steps that are not credited to content, and the tracking checks. The platforms' figures are
 * never added to the steps or across platforms, and a figure that cannot be given is named, never 0.
 */
export function ContentSaleTab({ scope, version }: ContentSaleTabProps) {
  const intl = useIntl();
  const report = useQuery({ ...contentFunnelReportQuery(scope, version?.id), enabled: version !== undefined, retry: false });
  const data = report.data;
  return (
    <>
      <QueryStates query={report} />
      {data ? (
        <>
          <FreshnessNotice report={data} />
          <FunnelFigures report={data} />
          <Card title={<FormattedMessage id="attribution.content.table" />} subtitle={<FormattedMessage id="attribution.content.tableLead" />} flush>
            <ContentTable report={data} label={intl.formatMessage({ id: 'attribution.content.table' })} />
          </Card>
          <RevenueCard revenue={data.revenue} />
          <StagesCard stages={data.stages} />
          <HealthCard health={data.health} scope={scope} />
          <SourcesCard freshness={data.freshness} />
          <BasesCard bases={data.bases} />
        </>
      ) : null}
    </>
  );
}

/** A provider as a person knows it, or the API's own word for one this build does not know. */
function useProviderName(): (provider: string) => string {
  const intl = useIntl();
  return (provider) => {
    const { name } = providerLabel(provider);
    return name ? intl.formatMessage({ id: name }) : provider;
  };
}

// ------------------------------------------------------------------ Content --

function ContentTable({ report, label }: { report: ContentFunnelReport; label: string }) {
  const intl = useIntl();
  if (report.rows.length === 0) {
    return (
      <p className="a-pad u-secondary">
        <FormattedMessage id="attribution.credit.none" />
      </p>
    );
  }
  const finance = report.finance === 'available';
  return (
    <TableScroll label={label}>
      <table className="c-table">
        <thead>
          <tr>
            <th scope="col">
              <FormattedMessage id="attribution.group.content" />
            </th>
            <th scope="col">
              <FormattedMessage id="attribution.content.items" />
            </th>
            <th scope="col" className="is-num">
              <FormattedMessage id="attribution.funnel.pageViews" />
            </th>
            <th scope="col" className="is-num">
              <FormattedMessage id="attribution.column.leads" />
            </th>
            <th scope="col" className="is-num">
              <FormattedMessage id="attribution.column.revenue" />
            </th>
          </tr>
        </thead>
        <tbody>
          {report.rows.map((row) => (
            <tr key={`${row.recipient}:${row.group_ref ?? ''}`}>
              <th scope="row">
                <GroupName recipient={row.recipient} groupRef={row.group_ref} registered={row.registered} group="content" />
              </th>
              <td>
                <Items row={row} />
              </td>
              <td className="is-num">
                {row.visits.state === 'available' && row.visits.count !== null ? (
                  <span className="u-num">{intl.formatNumber(row.visits.count)}</span>
                ) : (
                  <NoValue>{intl.formatMessage({ id: 'attribution.funnel.notMeasured' })}</NoValue>
                )}
              </td>
              <td className="is-num">
                {row.leads ? <span className="u-num">{shareText(intl.locale, row.leads.credited_leads)}</span> : <NoValue>{intl.formatMessage({ id: 'attribution.none' })}</NoValue>}
              </td>
              <td className="is-num">
                {!finance || row.sales?.state === 'permission_unavailable' ? (
                  <NeedsFinance />
                ) : (
                  <Amounts items={(row.sales?.items ?? []).map((item) => ({ currency: item.currency, exponent: item.exponent, amount: item.credited_revenue }))} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  );
}

/** The posts and videos a content reference names, or that none of them is synchronized. */
function Items({ row }: { row: ContentFunnelRow }) {
  const intl = useIntl();
  // Direct and unknown credit, and campaign credit without a content reference, name no content.
  if (row.content_items === null || row.group_ref === null) return null;
  if (row.content_items.length === 0) return <NoValue>{intl.formatMessage({ id: 'attribution.content.items.missing' })}</NoValue>;
  return (
    <ul className="a-items">
      {row.content_items.map((item) => (
        <ItemLine key={`${item.connection_id}:${item.stream}:${item.content_id}`} item={item} />
      ))}
    </ul>
  );
}

function shownMeasures(item: ContentFunnelItem): ContentFunnelMeasure[] {
  const rank = (metric: string) => {
    const place = preferred.indexOf(metric);
    return place === -1 ? preferred.length : place;
  };
  return item.measures
    .filter((measure) => measure.availability === 'available' && typeof measure.value === 'number')
    .sort((a, b) => rank(a.metric) - rank(b.metric))
    .slice(0, MOST_MEASURES);
}

function ItemLine({ item }: { item: ContentFunnelItem }) {
  const intl = useIntl();
  const metricName = useMetricName();
  const count = useCount();
  const providerName = useProviderName();
  const stream = streamName(item.stream);
  const kind = item.product_type ?? (stream ? intl.formatMessage({ id: stream }) : null);
  const shown = shownMeasures(item);
  // A post or video whose figures were never read: every figure has no record.
  const unread = item.measures.length > 0 && item.measures.every((measure) => measure.availability === 'missing' && measure.reason === 'no_record');
  return (
    <li className="a-items__item">
      <span className="a-items__head">
        <span>{providerName(item.provider)}</span>
        {kind ? <span className="u-secondary">{kind}</span> : null}
        {item.published_date ? (
          <span className="u-secondary">
            <FormattedMessage
              id="attribution.content.item.published"
              values={{
                day: (
                  <time dateTime={item.published_date} className="a-nowrap">
                    <FormattedDate value={new Date(`${item.published_date}T00:00:00Z`)} day="numeric" month="short" year="numeric" timeZone="UTC" />
                  </time>
                ),
              }}
            />
          </span>
        ) : null}
      </span>
      <span className="a-items__values">
        {unread ? (
          <NoValue>{intl.formatMessage({ id: 'attribution.content.item.noRecord' })}</NoValue>
        ) : shown.length === 0 ? (
          <NoValue>{intl.formatMessage({ id: 'attribution.content.item.noValues' })}</NoValue>
        ) : (
          shown.map((measure) => (
            <span key={measure.metric}>
              {metricName(measure.metric)} <span className="u-num">{count(measure.value as number)}</span>
            </span>
          ))
        )}
        {shown.some((measure) => measure.provisional) ? <ProvisionalBadge /> : null}
      </span>
    </li>
  );
}

// ------------------------------------------------------------------ Revenue --

const ledgerParts = ['captured', 'refunded', 'charged_back', 'reversed', 'corrected'] as const;

/** Where the range's verified net went: to content, elsewhere, or not credited yet. */
function RevenueCard({ revenue }: { revenue: ContentFunnelRevenue }) {
  const intl = useIntl();
  let body: ReactNode;
  if (revenue.state === 'permission_unavailable') {
    body = (
      <p className="u-secondary">
        <FormattedMessage id="attribution.content.revenue.needsFinance" />
      </p>
    );
  } else if (revenue.state !== 'available') {
    body = <NoValue>{intl.formatMessage({ id: attributionReason(revenue.reason) })}</NoValue>;
  } else if (!revenue.items || revenue.items.length === 0) {
    body = (
      <p className="u-secondary">
        <FormattedMessage id="attribution.content.revenue.none" />
      </p>
    );
  } else {
    body = revenue.items.map((item) => (
      <div key={`${item.currency}:${item.exponent}`} className="l-stack l-stack--tight">
        <dl className="a-figures a-figures--flush">
          {(
            [
              ['attribution.content.revenue.net', item.ledger_net],
              ['attribution.content.revenue.content', item.content_credit],
              ['attribution.content.revenue.other', item.unassigned_credit],
              ['attribution.content.revenue.unreconciled', item.unreconciled],
            ] as const
          ).map(([label, amount]) => (
            <div key={label} className="a-figures__item">
              <dt>
                <FormattedMessage id={label} />
              </dt>
              <dd className="u-num">{money(intl, amount, item.currency, item.exponent)}</dd>
            </div>
          ))}
        </dl>
        <ul className="a-notes l-cluster">
          {ledgerParts.map((part) => (
            <li key={part}>
              <FormattedMessage id={`analyze.revenue.field.${part}`} /> <span className="u-num">{money(intl, item[part], item.currency, item.exponent)}</span>
            </li>
          ))}
        </ul>
        {item.state === 'reconciled' ? (
          <p className="u-secondary">
            <FormattedMessage id="attribution.content.revenue.reconciled" />
          </p>
        ) : (
          <Notice tone="warning">
            <FormattedMessage id={attributionReason(item.reason)} />
          </Notice>
        )}
      </div>
    ));
  }
  return (
    <Card title={<FormattedMessage id="attribution.content.revenue.title" />} subtitle={<FormattedMessage id="attribution.content.revenue.lead" />}>
      {body}
    </Card>
  );
}

// ------------------------------------------------------------------- Stages --

/** Bookings and qualified leads: counted for the client, or named as not available, never 0. */
function StagesCard({ stages }: { stages: ContentFunnelStages }) {
  const intl = useIntl();
  const bookings = stages.bookings;
  return (
    <Card title={<FormattedMessage id="attribution.content.stages.title" />} subtitle={<FormattedMessage id="attribution.content.stages.lead" />}>
      <dl className="a-figures a-figures--flush">
        <div className="a-figures__item">
          <dt>
            <FormattedMessage id="attribution.content.stages.bookings" />
          </dt>
          <dd>
            {bookings.state === 'available' && bookings.count !== null ? (
              <span className="u-num">{intl.formatNumber(bookings.count)}</span>
            ) : (
              <NoValue>{intl.formatMessage({ id: 'attribution.content.stages.noSource' })}</NoValue>
            )}
          </dd>
        </div>
        <div className="a-figures__item">
          <dt>
            <FormattedMessage id="attribution.content.stages.byContent" />
          </dt>
          <dd>
            <NoValue>{intl.formatMessage({ id: contentStageReason(bookings.by_content.reason) })}</NoValue>
          </dd>
        </div>
        <div className="a-figures__item">
          <dt>
            <FormattedMessage id="attribution.content.stages.qualified" />
          </dt>
          <dd>
            <NoValue>{intl.formatMessage({ id: contentStageReason(stages.qualified_leads.reason) })}</NoValue>
          </dd>
        </div>
      </dl>
    </Card>
  );
}

// ------------------------------------------------------------------- Health --

interface Check {
  state: string;
  total: number | null;
}

/** A check's result: what it found, nothing found, a check this reader may not see, or one not made. */
function CheckState({ check }: { check: Check }) {
  const intl = useIntl();
  if (check.state === 'permission_unavailable') {
    return (
      <Badge icon="lock">
        <FormattedMessage id="attribution.content.health.managers" />
      </Badge>
    );
  }
  if (check.state !== 'available') {
    return (
      <Badge icon="circle-slash">
        <FormattedMessage id="attribution.funnel.notMeasured" />
      </Badge>
    );
  }
  if (!check.total) {
    return (
      <Badge tone="success" icon="circle-check">
        <FormattedMessage id="attribution.content.health.clear" />
      </Badge>
    );
  }
  return (
    <Badge tone="warning" icon="triangle-alert">
      <span className="u-num">{intl.formatNumber(check.total)}</span>
    </Badge>
  );
}

function HealthCard({ health, scope }: { health: ContentFunnelHealth; scope: ReportScope }) {
  const intl = useIntl();
  const providerName = useProviderName();
  const params = { agencyId: scope.agencyId, clientId: scope.clientId };
  const sources = health.sources_without_events;
  const forms = health.forms_with_failed_deliveries;
  const stale = health.stale_connections;
  const links = health.links_without_visits;
  return (
    <Card title={<FormattedMessage id="attribution.content.health.title" />} subtitle={<FormattedMessage id="attribution.content.health.lead" />}>
      <ul className="a-checks">
        <li className="l-stack l-stack--tight">
          <div className="l-cluster a-checks__line">
            <span>
              <FormattedMessage id="attribution.content.health.sources" />
            </span>
            <CheckState check={sources} />
          </div>
          {sources.items && sources.items.length > 0 ? (
            <ul className="a-notes">
              {sources.items.map((item) => (
                <li key={item.source_id}>
                  <FormattedMessage id={`attribution.content.source.${item.kind}`} /> <span className="u-ltr">{item.source_id.slice(0, 8)}</span>
                </li>
              ))}
              <li>
                <Link to="/agencies/$agencyId/clients/$clientId/tracking" params={params}>
                  <FormattedMessage id="tracking.title" />
                </Link>
              </li>
            </ul>
          ) : null}
        </li>
        <li className="l-stack l-stack--tight">
          <div className="l-cluster a-checks__line">
            <span>
              <FormattedMessage id="attribution.content.health.forms" />
            </span>
            <CheckState check={forms} />
          </div>
          <p className="a-notes">
            <FormattedMessage id="attribution.content.health.formsLead" />
          </p>
          {forms.items && forms.items.length > 0 ? (
            <ul className="a-notes">
              {forms.items.map((item) => (
                <li key={item.source_id}>
                  <FormattedMessage id={`attribution.content.form.${item.kind}`} /> <span className="u-ltr">{item.source_id.slice(0, 8)}</span>:{' '}
                  {item.deliveries
                    .map((entry) => `${intl.formatNumber(entry.count)} ${intl.formatMessage({ id: deliveryReason(entry.reason) })}`)
                    .join(intl.formatMessage({ id: 'attribution.content.separator' }))}
                </li>
              ))}
              <li>
                <Link to="/agencies/$agencyId/clients/$clientId/integrations" params={params}>
                  <FormattedMessage id="integrations.title" />
                </Link>
              </li>
            </ul>
          ) : null}
        </li>
        <li className="l-stack l-stack--tight">
          <div className="l-cluster a-checks__line">
            <span>
              <FormattedMessage id="attribution.content.health.stale" />
            </span>
            <CheckState check={stale} />
          </div>
          {stale.items.length > 0 ? (
            <ul className="a-notes">
              {stale.items.map((item) => (
                <li key={item.connection_id} className="l-cluster">
                  <span>{providerName(item.provider)}</span>
                  {item.streams.map((entry) => {
                    const name = streamName(entry.stream);
                    return (
                      <span key={entry.stream} className="l-cluster">
                        <span>{name ? intl.formatMessage({ id: name }) : entry.stream}</span>
                        <FreshnessBadge state={entry.freshness} />
                      </span>
                    );
                  })}
                </li>
              ))}
              <li>
                <Link to="/agencies/$agencyId/clients/$clientId/connections" params={params}>
                  <FormattedMessage id="connections.title" />
                </Link>
              </li>
            </ul>
          ) : null}
        </li>
        <li className="l-stack l-stack--tight">
          <div className="l-cluster a-checks__line">
            <span>
              <FormattedMessage id="attribution.content.health.links" />
            </span>
            <CheckState check={links} />
          </div>
          {links.state === 'unsupported' ? (
            <p className="a-notes">
              <FormattedMessage id={contentStageReason(links.reason)} />
            </p>
          ) : null}
        </li>
      </ul>
    </Card>
  );
}

// ------------------------------------------------------------------ Sources --

/** Where the figures come from: the sales ledger and each account whose posts the table shows. */
function SourcesCard({ freshness }: { freshness: ContentFunnelFreshness }) {
  const intl = useIntl();
  const providerName = useProviderName();
  const ledger = freshness.ledger;
  return (
    <Card title={<FormattedMessage id="attribution.content.freshness.title" />}>
      <ul className="a-checks">
        <li className="l-cluster a-checks__line">
          <span>
            <FormattedMessage id="attribution.content.freshness.ledger" />
          </span>
          {ledger.state === 'permission_unavailable' ? (
            <NeedsFinance />
          ) : ledger.ledger === 'unavailable' ? (
            <NoValue>{intl.formatMessage({ id: attributionReason('ledger_unavailable') })}</NoValue>
          ) : ledger.updated_at ? (
            <span className="u-secondary">
              <FormattedMessage id="attribution.content.freshness.ledgerUpdated" values={{ when: <RelativeTime value={ledger.updated_at} /> }} />
            </span>
          ) : (
            <NoValue>{intl.formatMessage({ id: 'attribution.content.freshness.ledgerNever' })}</NoValue>
          )}
        </li>
        {freshness.connections.map((connection) => (
          <li key={connection.connection_id} className="l-stack l-stack--tight">
            <div className="l-cluster a-checks__line">
              <span>{providerName(connection.provider)}</span>
              <span className="u-secondary">
                {connection.last_successful_sync_at ? (
                  <FormattedMessage id="analyze.synced" values={{ when: <RelativeTime value={connection.last_successful_sync_at} /> }} />
                ) : (
                  <FormattedMessage id="analyze.neverSynced" />
                )}
              </span>
            </div>
            <div className="l-cluster">
              {connection.streams.map((entry) => {
                const name = streamName(entry.stream);
                return (
                  <span key={entry.stream} className="l-cluster">
                    <span className="u-secondary">{name ? intl.formatMessage({ id: name }) : entry.stream}</span>
                    <FreshnessBadge state={entry.freshness} />
                  </span>
                );
              })}
            </div>
          </li>
        ))}
      </ul>
      {freshness.connections.length === 0 ? (
        <p className="u-secondary">
          <FormattedMessage id="attribution.content.freshness.none" />
        </p>
      ) : null}
    </Card>
  );
}

// -------------------------------------------------------------------- Bases --

const basisWords: Record<string, MessageId> = {
  received_date: 'attribution.funnel.basis.received',
  conversion_date: 'attribution.funnel.basis.conversion',
  latest_lifetime: 'attribution.content.basis.lifetime',
  first_received_date: 'attribution.content.basis.bookings',
};

const stepWords: Record<keyof ContentFunnelReport['bases'], MessageId> = {
  visits: 'attribution.funnel.step.visits',
  leads: 'attribution.funnel.step.leads',
  sales: 'attribution.funnel.step.sales',
  revenue: 'attribution.content.step.revenue',
  social: 'attribution.content.step.social',
  bookings: 'attribution.content.step.bookings',
};

/** How each step is counted: its own day and basis, so the steps are never divided into one another. */
function BasesCard({ bases }: { bases: ContentFunnelReport['bases'] }) {
  return (
    <Card title={<FormattedMessage id="attribution.funnel.bases.title" />}>
      <dl className="a-figures a-figures--flush">
        {(Object.keys(stepWords) as Array<keyof typeof stepWords>).map((step) => (
          <div key={step} className="a-figures__item">
            <dt>
              <FormattedMessage id={stepWords[step]} />
            </dt>
            <dd className="a-figures__text">
              <FormattedMessage id={basisWords[bases[step]] ?? 'attribution.content.reason.other'} />
            </dd>
          </div>
        ))}
      </dl>
      <p className="u-secondary">
        <FormattedMessage id="attribution.funnel.bases.lead" />
      </p>
      <p className="u-secondary">
        <FormattedMessage id="attribution.content.bases.lead" />
      </p>
    </Card>
  );
}
