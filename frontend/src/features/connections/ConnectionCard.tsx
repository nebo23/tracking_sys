import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { connectionProvidersQuery, connectionsKey, coverageQuery, reconnect, type Connection, type CostState, type Coverage, type StreamCoverage, type SyncState } from '@/api/connections';
import { describeError, type ErrorMessage } from '@/api/errors';
import { Badge } from '@/components/Badge';
import { Icon } from '@/components/Icon';
import { ErrorNotice, Notice } from '@/components/Notice';
import { Skeleton } from '@/components/Skeleton';
import { Day, dayFormat, Moment, RelativeTime } from '@/components/Time';
import { cx } from '@/lib/cx';

import { allowanceName, coverageBar, runFailure, runReason, statusReason } from './coverage';
import { DisconnectDialog } from './DisconnectDialog';
import { connectionErrors } from './errors';
import { leaveForProvider } from './leaveForProvider';
import { ProviderMark, useProviderName } from './ProviderMark';
import { isStore, providerOf } from './providers';
import { ReconnectDialog } from './ReconnectDialog';
import { StorePayments } from './StorePayments';
import { StreamLabel, SyncDialog, type SyncRequested } from './SyncDialog';
import { anythingToRequest, coveragePollInterval, hasOpenRun } from './syncRules';

export function StatusBadge({ connection }: { connection: Connection }) {
  if (connection.status === 'reconnect_required') {
    return (
      <Badge tone="danger" icon="circle-alert">
        <FormattedMessage id="connections.status.reconnect_required" />
      </Badge>
    );
  }
  if (connection.status === 'disconnecting') {
    return (
      <Badge icon="unplug">
        <FormattedMessage id="connections.status.disconnecting" />
      </Badge>
    );
  }
  return (
    <Badge tone="success" icon="circle-check">
      <FormattedMessage id="connections.status.active" />
    </Badge>
  );
}

function Freshness({ coverage }: { coverage: Coverage }) {
  if (coverage.freshness === 'fresh') {
    return (
      <Badge tone="success">
        <FormattedMessage id="state.fresh" />
      </Badge>
    );
  }
  if (coverage.freshness === 'stale') {
    return (
      <Badge tone="warning" icon="clock">
        <FormattedMessage id="state.stale" />
      </Badge>
    );
  }
  return (
    <Badge icon="cloud-off">
      <FormattedMessage id="state.not_synced" />
    </Badge>
  );
}

/** A run's state, with why it waits or failed and when it is tried again. */
function RunState({ sync }: { sync: SyncState }) {
  const { state, reason, next_attempt_at: next } = sync;
  if (state === 'idle') return null;
  // A failed run always says why, in the general sentence when its reason has none of its own.
  const why = state === 'failed' ? runFailure(reason) : runReason(reason);
  return (
    <>
      <span className="l-cluster">
        {state === 'running' ? <span className="c-spinner" aria-hidden="true" /> : null}
        {state === 'failed' ? (
          <Badge tone="danger" icon="circle-alert">
            <FormattedMessage id="connections.run.failed" />
          </Badge>
        ) : (
          <span>
            <FormattedMessage id={`connections.run.${state}`} />
          </span>
        )}
      </span>
      {why || next ? (
        <span className="c-table__sub">
          {why ? <FormattedMessage id={why} /> : null}
          {why && next ? ' ' : null}
          {next ? <FormattedMessage id="connections.run.next" values={{ time: <Moment value={next} /> }} /> : null}
        </span>
      ) : null}
    </>
  );
}

/** The latest run of the connection, when it is anything other than finished and quiet. */
function Run({ coverage }: { coverage: Coverage }) {
  if (coverage.sync.state === 'idle') return null;
  return (
    <>
      <dt>
        <FormattedMessage id="connections.run" />
      </dt>
      <dd>
        <RunState sync={coverage.sync} />
      </dd>
    </>
  );
}

const waitingStates: ReadonlySet<SyncState['state']> = new Set(['queued', 'running', 'delayed', 'budget_stopped']);

/**
 * An account that is authorized but has never been read: the authorization worked and there is
 * no data yet. It says whether a first read is under way, failed, or still to be asked for.
 */
function Pending({ coverage, manager }: { coverage: Coverage; manager: boolean }) {
  const waiting = waitingStates.has(coverage.sync.state) || coverage.streams.some(hasOpenRun);
  const failed = coverage.sync.state === 'failed' || coverage.streams.some((stream) => stream.sync.state === 'failed');
  const next = waiting
    ? 'connections.pending.underWay'
    : failed
      ? 'connections.pending.failed'
      : manager
        ? 'connections.pending.idle.manager'
        : 'connections.pending.idle.member';
  return (
    <Notice quiet title={<FormattedMessage id="connections.pending.title" />}>
      <FormattedMessage id={next} />
    </Notice>
  );
}

/** One stream's stored range. A connection with several streams also shows each stream's latest run. */
function Stream({ stream, ownRun }: { stream: StreamCoverage; ownRun: boolean }) {
  const intl = useIntl();
  const bar = coverageBar(stream, Date.now());
  const day = (value: string) => intl.formatDate(value, dayFormat);
  const range =
    stream.covered_from && stream.complete_through
      ? intl.formatMessage(
          { id: 'connections.stream.range' },
          { from: day(stream.covered_from), through: day(stream.complete_through) },
        )
      : null;
  return (
    <>
      <dt>
        <StreamLabel stream={stream.stream} />
      </dt>
      <dd>
        {bar ? (
          <div className="c-coverage" role="img" aria-label={range ?? undefined}>
            <span className="c-coverage__range" style={{ insetInlineStart: `${bar.start}%`, inlineSize: `${bar.size}%` }} />
          </div>
        ) : null}
        <span className="l-cluster">
          {stream.state === 'complete' ? (
            <Badge tone="success">
              <FormattedMessage id="state.complete" />
            </Badge>
          ) : null}
          {stream.state === 'partial' ? (
            <Badge tone="warning" icon="circle-dot">
              <FormattedMessage id="state.partial" />
            </Badge>
          ) : null}
          {stream.state === 'not_synced' ? (
            <Badge icon="cloud-off">
              <FormattedMessage id="state.not_synced" />
            </Badge>
          ) : null}
          {range ? <span className="u-tertiary">{range}</span> : null}
        </span>
        {ownRun ? <RunState sync={stream.sync} /> : null}
      </dd>
    </>
  );
}

function Allowance({ cost }: { cost: Pick<CostState, 'consumed' | 'allocation' | 'state'>; }) {
  const intl = useIntl();
  const share = cost.allocation > 0 ? Math.min(100, Math.round((cost.consumed / cost.allocation) * 100)) : 0;
  const label = intl.formatMessage({ id: 'connections.allowance.used' }, { used: cost.consumed, of: cost.allocation });
  const exhausted = cost.state === 'exhausted';
  return (
    <>
      <span className={cx('c-meter', exhausted ? 'c-meter--danger' : share >= 80 && 'c-meter--warning')} role="img" aria-label={label}>
        <span className="c-meter__fill" style={{ inlineSize: `${share}%` }} />
      </span>
      <span className="c-table__sub">{label}</span>
    </>
  );
}

interface ConnectionCardProps {
  agencyId: string;
  clientId: string;
  connection: Connection;
  /** True for an owner or admin. The API's own flags decide each action in any case. */
  manager: boolean;
}

/** One connected account: what it is, whether it works, how much is stored, and what can be done. */
export function ConnectionCard({ agencyId, clientId, connection, manager }: ConnectionCardProps) {
  const queryClient = useQueryClient();
  const providerName = useProviderName()(connection.provider);
  const provider = providerOf(connection.provider);
  const store = isStore(connection.provider);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  // The news of an accepted request, with the time of the coverage the card held when it came.
  const [requested, setRequested] = useState<(SyncRequested & { basis: number }) | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  // The approval version the provider's catalog entry names, while its dialog is open.
  const [approving, setApproving] = useState<string | null>(null);
  const scope = { agencyId, clientId };

  const coverage = useQuery({
    ...coverageQuery(agencyId, clientId, connection.id),
    refetchInterval: (query) => coveragePollInterval(query.state.data),
    // A background tab can miss a long delay's timer; refresh stale open-run coverage on return.
    refetchOnWindowFocus: (query) => coveragePollInterval(query.state.data) !== false,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: connectionsKey(agencyId, clientId) });

  // The acknowledgment describes the state returned when the request was accepted. End it when
  // newer coverage names a different state or kind; the stream row supplies the current status.
  if (requested && coverage.isSuccess && coverage.dataUpdatedAt !== requested.basis) {
    const stream = coverage.data.streams.find((item) => item.stream === requested.request.stream);
    if (!stream || stream.sync.state !== requested.request.status || stream.sync.kind !== requested.request.kind) setRequested(null);
  }

  const again = useMutation({
    mutationFn: () => reconnect(agencyId, clientId, connection.id, null),
    onSuccess: ({ authorization_url: address }) =>
      setProblem(leaveForProvider(address, store ? { ...scope, store: true } : scope)),
    async onError(failure) {
      setProblem(describeError(failure, connectionErrors));
      await refresh();
    },
  });

  const startReconnect = async () => {
    setProblem(null);
    // A provider that needs the account holder's approval asks for it again, in the version its
    // catalog entry names (021-H1). Without the catalog the API answers what is missing.
    const catalog = await queryClient.fetchQuery(connectionProvidersQuery(agencyId, clientId)).catch(() => null);
    const approval = catalog?.find((item) => item.provider === connection.provider)?.requirements.approval ?? null;
    if (approval !== null) setApproving(approval);
    else if (!again.isPending) again.mutate();
  };

  const startSync = () => {
    setProblem(null);
    setRequested(null);
    setSyncing(true);
  };

  const account = connection.account?.label ?? connection.account?.external_account_id;
  // A store that Shopify lets read only its recent orders (D-118 A2).
  const limited = coverage.isSuccess ? coverage.data.streams.find((stream) => stream.history_limited) : undefined;
  const titleId = `connection-${connection.id}`;
  const canSync = manager && connection.status === 'active';
  const actions: ReactNode[] = [];
  if (canSync) {
    // The streams, their ranges and their runs come with the coverage; without it nothing is offered.
    const offered = coverage.isSuccess && anythingToRequest(coverage.data);
    actions.push(
      <button key="sync" type="button" className="c-btn c-btn--secondary c-btn--sm" disabled={!offered} onClick={startSync}>
        <Icon name="refresh-cw" size="sm" />
        <FormattedMessage id="connections.sync" />
      </button>,
    );
  }
  if (connection.actions.reconnect) {
    actions.push(
      <button
        key="reconnect"
        type="button"
        className={cx('c-btn c-btn--primary c-btn--sm', again.isPending && 'is-loading')}
        aria-busy={again.isPending || undefined}
        onClick={() => void startReconnect()}
      >
        {again.isPending ? <span className="c-spinner" aria-hidden="true" /> : null}
        <FormattedMessage id="connections.reconnect" />
      </button>,
    );
  }
  if (connection.actions.disconnect) {
    actions.push(
      <button key="disconnect" type="button" className="c-btn c-btn--ghost c-btn--sm u-end" onClick={() => setDisconnecting(true)}>
        <FormattedMessage id="connections.disconnect" />
      </button>,
    );
  }

  return (
    <article className="c-card" aria-labelledby={titleId}>
      <div className="c-card__header">
        <div className="l-cluster">
          <span className="c-avatar c-avatar--lg c-avatar--provider">
            <ProviderMark provider={connection.provider} large />
          </span>
          <div>
            <h2 className="c-card__title" id={titleId}>
              {providerName}
            </h2>
            {/* A stand-in contacts nobody; each card says so for its own provider. */}
            {provider?.synthetic ? (
              <Badge>
                <FormattedMessage id="provider.synthetic.badge" />
              </Badge>
            ) : null}
            <p className="c-card__subtitle">
              {account ? (
                <>
                  <span className="u-ltr">{account}</span>
                  {', '}
                </>
              ) : null}
              <FormattedMessage id="connections.connectedOn" values={{ date: <Day value={connection.connected_at} /> }} />
            </p>
          </div>
        </div>
        <StatusBadge connection={connection} />
      </div>

      <div className="c-card__body l-stack">
        <ErrorNotice message={problem} />
        {requested ? (
          <Notice tone="success">
            {requested.input.kind === 'backfill' ? (
              <FormattedMessage
                id="connections.sync.requested.backfill"
                values={{ days: requested.input.days ?? 0, stream: <StreamLabel stream={requested.request.stream} />, status: requested.request.status }}
              />
            ) : (
              <FormattedMessage
                id="connections.sync.requested.incremental"
                values={{ stream: <StreamLabel stream={requested.request.stream} />, status: requested.request.status }}
              />
            )}
          </Notice>
        ) : null}

        {connection.status === 'reconnect_required' ? (
          <Notice
            tone="danger"
            quiet
            title={
              <FormattedMessage
                id={statusReason(connection.status_reason, 'connections.reason.credential_expired')}
                values={{ provider: providerName }}
              />
            }
          >
            <FormattedMessage id={manager ? 'connections.reconnect.manager' : 'connections.reconnect.member'} />
          </Notice>
        ) : null}

        {connection.status === 'disconnecting' && connection.disconnect ? (
          <Notice
            quiet
            title={<FormattedMessage id={statusReason(connection.status_reason, 'connections.reason.user_requested')} values={{ provider: providerName }} />}
          >
            <FormattedMessage id="connections.disconnecting.until" values={{ date: <Moment value={connection.disconnect.purge_due_at} /> }} />
          </Notice>
        ) : null}

        {coverage.isPending ? <Skeleton /> : null}
        {coverage.isError ? (
          <ErrorNotice
            message={describeError(coverage.error, connectionErrors)}
            action={
              <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => void coverage.refetch()}>
                <FormattedMessage id="common.retry" />
              </button>
            }
          />
        ) : null}
        {coverage.isSuccess && connection.status === 'active' && coverage.data.freshness === 'never_synced' ? (
          <Pending coverage={coverage.data} manager={manager} />
        ) : null}
        {/* A store that Shopify lets read only its recent orders says so (D-118 A2). */}
        {store && limited ? (
          <Notice tone="warning" quiet title={<FormattedMessage id="connections.store.limited.title" values={{ days: limited.history_limit_days }} />}>
            <FormattedMessage id="connections.store.limited.text" values={{ days: limited.history_limit_days }} />
          </Notice>
        ) : null}
        {coverage.isSuccess ? (
          <dl className="c-dl">
            <dt>
              <FormattedMessage id="connections.lastSync" />
            </dt>
            <dd>
              <span className="l-cluster">
                {coverage.data.last_successful_sync_at ? <RelativeTime value={coverage.data.last_successful_sync_at} /> : null}
                <Freshness coverage={coverage.data} />
              </span>
            </dd>
            <Run coverage={coverage.data} />
            {coverage.data.streams.map((stream) => (
              <Stream key={stream.stream} stream={stream} ownRun={coverage.data.streams.length > 1} />
            ))}
            {coverage.data.cost.buckets.length > 1 ? (
              coverage.data.cost.buckets.map((bucket) => (
                <div key={bucket.bucket} className="a-contents">
                  <dt>
                    <FormattedMessage
                      id={allowanceName(bucket.bucket) ?? 'connections.allowance.bucket'}
                      values={{ bucket: <span className="u-mono u-ltr">{bucket.bucket}</span> }}
                    />
                  </dt>
                  <dd>
                    <Allowance cost={bucket} />
                  </dd>
                </div>
              ))
            ) : (
              <>
                <dt>
                  <FormattedMessage id="connections.allowance" />
                </dt>
                <dd>
                  <Allowance cost={coverage.data.cost} />
                  {coverage.data.cost.reason ? (
                    <span className="c-table__sub">
                      <FormattedMessage id={`connections.allowance.${coverage.data.cost.reason}`} />
                    </span>
                  ) : null}
                </dd>
              </>
            )}
          </dl>
        ) : null}
        {store && connection.status !== 'disconnecting' ? (
          <StorePayments agencyId={agencyId} clientId={clientId} connection={connection} manager={manager} />
        ) : null}
      </div>

      {actions.length > 0 ? <div className="c-card__footer">{actions}</div> : null}

      {disconnecting ? (
        <DisconnectDialog
          agencyId={agencyId}
          clientId={clientId}
          connection={connection}
          name={account ? `${providerName} (${account})` : providerName}
          onClose={() => setDisconnecting(false)}
        />
      ) : null}
      {syncing && canSync && coverage.isSuccess ? (
        <SyncDialog
          agencyId={agencyId}
          clientId={clientId}
          connectionId={connection.id}
          providerName={providerName}
          coverage={coverage.data}
          onRequested={(news) =>
            setRequested({ ...news, basis: queryClient.getQueryState(coverageQuery(agencyId, clientId, connection.id).queryKey)?.dataUpdatedAt ?? 0 })
          }
          onClose={() => setSyncing(false)}
        />
      ) : null}
      {approving ? (
        <ReconnectDialog agencyId={agencyId} clientId={clientId} connection={connection} providerName={providerName} disclosure={approving} onClose={() => setApproving(null)} />
      ) : null}
    </article>
  );
}
