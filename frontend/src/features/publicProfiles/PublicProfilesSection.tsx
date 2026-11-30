import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { connectionsKey, reconnect, type Connection } from '@/api/connections';
import { describeError, type ErrorMessage } from '@/api/errors';
import {
  addPublicProfile,
  publicProfilesKey,
  publicProfilesQuery,
  removePublicProfile,
  requestPublicRead,
  type PublicProfile,
  type PublicProfileList,
} from '@/api/publicProfiles';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';
import { Field } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { Icon } from '@/components/Icon';
import { ErrorNotice, Notice } from '@/components/Notice';
import { Skeleton } from '@/components/Skeleton';
import { TableScroll } from '@/components/TableScroll';
import { Moment, RelativeTime } from '@/components/Time';
import type { MessageId } from '@/i18n';
import { cx } from '@/lib/cx';

import { ConnectDialog } from '../connections/ConnectDialog';
import { DisconnectDialog } from '../connections/DisconnectDialog';
import { connectionErrors } from '../connections/errors';
import { leaveForProvider } from '../connections/leaveForProvider';
import { ProviderMark, useProviderName } from '../connections/ProviderMark';
import { Count, ProfileState, profileAddress, publicProfileErrors, typedUsername, USERNAME } from './shared';

interface PublicProfilesSectionProps {
  agencyId: string;
  clientId: string;
  clientName: string;
  manager: boolean;
  /** This client's reader connections, shown here rather than with the accounts. */
  readers: readonly Connection[];
}

/**
 * Public profiles (021-IG-P, D-122 IP-6): public Instagram Business and Creator accounts the
 * client follows by username, read once a day with the agency's reader. Public data from
 * Instagram, beside but apart from the insights of the connected accounts. Owners and Admins add,
 * read and remove profiles and connect the reader.
 */
export function PublicProfilesSection({ agencyId, clientId, clientName, manager, readers }: PublicProfilesSectionProps) {
  const queryClient = useQueryClient();
  const list = useQuery(publicProfilesQuery(agencyId, clientId));
  const [adding, setAdding] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [removing, setRemoving] = useState<PublicProfile | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const [queued, setQueued] = useState<string | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: publicProfilesKey(agencyId, clientId) });

  const read = useMutation({
    mutationFn: (profile: PublicProfile) => requestPublicRead(agencyId, clientId, profile.id),
    async onSuccess(_, profile) {
      setQueued(profile.username);
      await refresh();
    },
    async onError(failure) {
      setProblem(describeError(failure, publicProfileErrors));
      await refresh();
    },
  });

  const data = list.data;
  const full = data ? data.profiles.length >= data.limits.client : false;

  return (
    <section className="c-card" aria-labelledby="public-profiles-title">
      <div className="c-card__header">
        <div>
          <h2 className="c-card__title" id="public-profiles-title">
            <FormattedMessage id="publicProfiles.title" />
          </h2>
          <p className="c-card__subtitle">
            <FormattedMessage id="publicProfiles.lead" />
          </p>
        </div>
        {manager && data && data.profiles.length > 0 ? (
          <div className="l-cluster">
            <button type="button" className="c-btn c-btn--secondary c-btn--sm" disabled={full} onClick={() => setAdding(true)}>
              <Icon name="plus" size="sm" />
              <FormattedMessage id="publicProfiles.add" />
            </button>
          </div>
        ) : null}
      </div>
      <div className="c-card__body l-stack">
        <ErrorNotice message={problem} />
        {queued ? (
          <Notice tone="success" quiet>
            <FormattedMessage id="publicProfiles.read.queued" values={{ username: <span className="u-ltr">@{queued}</span> }} />
          </Notice>
        ) : null}
        {list.isPending ? <Skeleton lines={3} /> : null}
        {list.isError ? (
          <ErrorNotice
            message={describeError(list.error, publicProfileErrors)}
            action={
              <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => void list.refetch()}>
                <FormattedMessage id="common.retry" />
              </button>
            }
          />
        ) : null}
        {data ? (
          <ReaderState agencyId={agencyId} clientId={clientId} list={data} readers={readers} manager={manager} onConnect={() => setConnecting(true)} />
        ) : null}
        {data && data.profiles.length === 0 ? (
          <EmptyState
            level={3}
            icon="users"
            title={<FormattedMessage id="publicProfiles.empty.title" />}
            action={
              manager ? (
                <button type="button" className="c-btn c-btn--primary" onClick={() => setAdding(true)}>
                  <Icon name="plus" size="sm" />
                  <FormattedMessage id="publicProfiles.add" />
                </button>
              ) : null
            }
          >
            <FormattedMessage id={manager ? 'publicProfiles.empty.manager' : 'publicProfiles.empty.member'} values={{ client: clientName }} />
          </EmptyState>
        ) : null}
        {data && data.profiles.length > 0 ? (
          <ProfilesTable
            profiles={data.profiles}
            manager={manager}
            reading={read.isPending ? read.variables?.id : undefined}
            onRead={(profile) => {
              setProblem(null);
              setQueued(null);
              read.mutate(profile);
            }}
            onRemove={(profile) => {
              setProblem(null);
              setRemoving(profile);
            }}
          />
        ) : null}
        {data && data.profiles.some((profile) => profile.state === 'unavailable') ? (
          <p className="u-secondary">
            <FormattedMessage id="publicProfiles.unavailable.note" />
          </p>
        ) : null}
        {data ? (
          <p className="u-tertiary">
            {data.limits.agency_used === null ? (
              <FormattedMessage id="publicProfiles.limits" values={{ count: data.profiles.length, limit: data.limits.client }} />
            ) : (
              <FormattedMessage
                id="publicProfiles.limits.agency"
                values={{ count: data.profiles.length, limit: data.limits.client, used: data.limits.agency_used, total: data.limits.agency }}
              />
            )}
          </p>
        ) : null}
      </div>

      {adding ? <AddProfileDialog agencyId={agencyId} clientId={clientId} onClose={() => setAdding(false)} /> : null}
      {connecting ? (
        <ConnectDialog agencyId={agencyId} clientId={clientId} clientName={clientName} offering="readers" onClose={() => setConnecting(false)} />
      ) : null}
      {removing ? (
        <ConfirmDialog
          title="publicProfiles.remove.title"
          values={{ username: `@${removing.username}` }}
          text="publicProfiles.remove.text"
          submit="publicProfiles.remove.submit"
          keep="publicProfiles.remove.keep"
          danger
          errors={publicProfileErrors}
          onConfirm={async () => {
            await removePublicProfile(agencyId, clientId, removing.id);
            await refresh();
          }}
          onClose={() => setRemoving(null)}
        />
      ) : null}
    </section>
  );
}

interface ReaderStateProps {
  agencyId: string;
  clientId: string;
  list: PublicProfileList;
  readers: readonly Connection[];
  manager: boolean;
  onConnect: () => void;
}

/** Whether the agency's reader can read, and what an Owner or Admin can do about it here. */
function ReaderState({ agencyId, clientId, list, readers, manager, onConnect }: ReaderStateProps) {
  const reader = list.reader;
  // The API names the reader only to the client that holds it; this client's own reader connection
  // is the one its connection list shows.
  const own = readers.find((connection) => connection.id === reader.connection_id) ?? readers.find((connection) => connection.status !== 'disconnected');

  if (reader.state === 'connected') {
    return (
      <div className="l-spread">
        <span className="l-cluster">
          <ProviderMark provider={own?.provider ?? 'instagram_public'} />
          <span>
            {reader.account ? (
              <FormattedMessage id="publicProfiles.reader.own" values={{ account: <span className="u-ltr">@{reader.account}</span> }} />
            ) : (
              <FormattedMessage id="publicProfiles.reader.agency" />
            )}
          </span>
        </span>
        {own && reader.connection_id === own.id ? <ReaderActions agencyId={agencyId} clientId={clientId} connection={own} manager={manager} /> : null}
      </div>
    );
  }

  if (reader.state === 'reconnect_required') {
    const here = own?.status === 'reconnect_required' ? own : undefined;
    const text: MessageId = !manager
      ? 'publicProfiles.reader.reconnect.member'
      : here
        ? 'publicProfiles.reader.reconnect.manager'
        : 'publicProfiles.reader.reconnect.elsewhere';
    return (
      <Notice
        tone="warning"
        title={<FormattedMessage id="publicProfiles.reader.reconnect.title" />}
        action={here ? <ReaderActions agencyId={agencyId} clientId={clientId} connection={here} manager={manager} /> : undefined}
      >
        <FormattedMessage id={text} />
      </Notice>
    );
  }

  return (
    <Notice
      tone="info"
      title={<FormattedMessage id="publicProfiles.reader.missing.title" />}
      action={
        manager ? (
          <button type="button" className="c-btn c-btn--primary c-btn--sm" onClick={onConnect}>
            <FormattedMessage id="publicProfiles.reader.connect" />
          </button>
        ) : undefined
      }
    >
      <FormattedMessage id={manager ? 'publicProfiles.reader.missing.manager' : 'publicProfiles.reader.missing.member'} />
    </Notice>
  );
}

/** Reconnecting and disconnecting this client's reader. A reader needs no agent approval. */
function ReaderActions({ agencyId, clientId, connection, manager }: { agencyId: string; clientId: string; connection: Connection; manager: boolean }) {
  const queryClient = useQueryClient();
  const providerName = useProviderName()(connection.provider);
  const [disconnecting, setDisconnecting] = useState(false);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const again = useMutation({
    mutationFn: () => reconnect(agencyId, clientId, connection.id, null),
    onSuccess: ({ authorization_url: address }) => setProblem(leaveForProvider(address, { agencyId, clientId, reader: true })),
    async onError(failure) {
      setProblem(describeError(failure, connectionErrors));
      await queryClient.invalidateQueries({ queryKey: connectionsKey(agencyId, clientId) });
    },
  });
  if (!manager) return null;
  const account = connection.account?.label ? `@${connection.account.label}` : providerName;
  return (
    <span className="l-cluster">
      {connection.actions.reconnect ? (
        <button
          type="button"
          className={cx('c-btn c-btn--primary c-btn--sm', again.isPending && 'is-loading')}
          aria-busy={again.isPending || undefined}
          onClick={() => {
            setProblem(null);
            if (!again.isPending) again.mutate();
          }}
        >
          {again.isPending ? <span className="c-spinner" aria-hidden="true" /> : null}
          <FormattedMessage id="connections.reconnect" />
        </button>
      ) : null}
      {connection.actions.disconnect ? (
        <button type="button" className="c-btn c-btn--ghost c-btn--sm" onClick={() => setDisconnecting(true)}>
          <FormattedMessage id="connections.disconnect" />
        </button>
      ) : null}
      <ErrorNotice message={problem} />
      {disconnecting ? (
        <DisconnectDialog agencyId={agencyId} clientId={clientId} connection={connection} name={account} onClose={() => setDisconnecting(false)} />
      ) : null}
    </span>
  );
}

interface ProfilesTableProps {
  profiles: readonly PublicProfile[];
  manager: boolean;
  /** The profile whose read is being requested. */
  reading: string | undefined;
  onRead: (profile: PublicProfile) => void;
  onRemove: (profile: PublicProfile) => void;
}

function ProfilesTable({ profiles, manager, reading, onRead, onRemove }: ProfilesTableProps) {
  const intl = useIntl();
  return (
    <TableScroll label={intl.formatMessage({ id: 'publicProfiles.table' })}>
      <table className="c-table">
        <thead>
          <tr>
            <th scope="col">
              <FormattedMessage id="publicProfiles.column.account" />
            </th>
            <th scope="col">
              <FormattedMessage id="publicProfiles.column.state" />
            </th>
            <th scope="col">
              <FormattedMessage id="publicProfiles.column.followers" />
            </th>
            <th scope="col">
              <FormattedMessage id="publicProfiles.column.posts" />
            </th>
            <th scope="col">
              <FormattedMessage id="publicProfiles.column.lastRead" />
            </th>
            {manager ? (
              <th scope="col">
                <span className="u-sr">
                  <FormattedMessage id="publicProfiles.column.actions" />
                </span>
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {profiles.map((profile) => (
            <tr key={profile.id}>
              <td>
                <a className="c-table__primary u-ltr" href={profileAddress(profile.username)} target="_blank" rel="noopener noreferrer">
                  @{profile.username}
                  <span className="u-sr">
                    {' '}
                    <FormattedMessage id="common.newTab" />
                  </span>
                </a>
              </td>
              <td>
                <ProfileState state={profile.state} />
              </td>
              <td>{profile.latest ? <Count count={profile.latest.followers} /> : <span className="a-novalue">—</span>}</td>
              <td>{profile.latest ? <Count count={profile.latest.media} /> : <span className="a-novalue">—</span>}</td>
              <td>
                <span className="l-stack l-stack--tight">
                  {profile.last_read_at ? (
                    <RelativeTime value={profile.last_read_at} />
                  ) : (
                    <span className="a-novalue">
                      <FormattedMessage id="publicProfiles.lastRead.never" />
                    </span>
                  )}
                  {profile.last_outcome === 'deferred' ? (
                    <span className="u-tertiary">
                      <FormattedMessage id="publicProfiles.lastRead.deferred" />
                    </span>
                  ) : null}
                </span>
              </td>
              {manager ? (
                <td>
                  <span className="l-cluster">
                    <button
                      type="button"
                      className={cx('c-btn c-btn--secondary c-btn--sm', reading === profile.id && 'is-loading')}
                      disabled={!profile.actions.read || reading !== undefined}
                      aria-label={intl.formatMessage({ id: 'publicProfiles.read.named' }, { username: profile.username })}
                      aria-describedby={profile.read_available_at ? `read-after-${profile.id}` : undefined}
                      onClick={() => onRead(profile)}
                    >
                      <Icon name="refresh-cw" size="sm" />
                      <FormattedMessage id="publicProfiles.read" />
                    </button>
                    {profile.read_available_at ? (
                      <span className="u-tertiary" id={`read-after-${profile.id}`}>
                        <FormattedMessage id="publicProfiles.read.availableAt" values={{ time: <Moment value={profile.read_available_at} /> }} />
                      </span>
                    ) : null}
                    {profile.actions.remove ? (
                      <button
                        type="button"
                        className="c-btn c-btn--ghost c-btn--sm"
                        aria-label={intl.formatMessage({ id: 'publicProfiles.remove.named' }, { username: profile.username })}
                        onClick={() => onRemove(profile)}
                      >
                        <Icon name="trash-2" size="sm" />
                        <FormattedMessage id="publicProfiles.remove" />
                      </button>
                    ) : null}
                  </span>
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  );
}

/** Adds a public account by its username; a refused name is said at the field. */
function AddProfileDialog({ agencyId, clientId, onClose }: { agencyId: string; clientId: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState('');
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const add = useMutation({
    mutationFn: (username: string) => addPublicProfile(agencyId, clientId, username),
    async onSuccess() {
      await queryClient.invalidateQueries({ queryKey: publicProfilesKey(agencyId, clientId) });
      onClose();
    },
    onError(failure) {
      const message = describeError(failure, publicProfileErrors);
      if (message.id === 'publicProfiles.error.invalid_username' || message.id === 'publicProfiles.error.profile_exists') {
        setError(message.id);
        field.current?.focus();
      } else {
        setProblem(message);
      }
    },
  });
  const submit = () => {
    const username = typedUsername(typed);
    setProblem(null);
    if (!USERNAME.test(username)) {
      setError('publicProfiles.add.invalid');
      field.current?.focus();
      return;
    }
    setError(null);
    add.mutate(username);
  };
  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="publicProfiles.add.title" />}
      submitLabel={<FormattedMessage id="publicProfiles.add.submit" />}
      busy={add.isPending}
      onSubmit={submit}
    >
      <ErrorNotice message={problem} />
      <Field
        id="public-profile-username"
        ref={field}
        size="md"
        label={<FormattedMessage id="publicProfiles.add.username" />}
        hint={<FormattedMessage id="publicProfiles.add.hint" />}
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        dir="ltr"
        maxLength={64}
        required
        value={typed}
        onChange={setTyped}
        error={error}
      />
    </FormDialog>
  );
}
