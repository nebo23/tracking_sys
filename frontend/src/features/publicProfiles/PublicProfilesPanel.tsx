import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { publicProfileQuery, publicProfilesQuery, type PublicMedia } from '@/api/publicProfiles';
import { InlineSelect } from '@/components/Choice';
import { EmptyState } from '@/components/EmptyState';
import { QueryStates } from '@/components/ListStates';
import { TableScroll } from '@/components/TableScroll';
import { Day, RelativeTime } from '@/components/Time';

import { Card } from '../analyze/parts';
import { Count, mediaKind, ProfileState, profileAddress, UtcDay } from './shared';

/**
 * Public profiles on Analyze, Content (021-IG-P, D-122 IP-6): the latest public counts of a tracked
 * account and its recent posts. Public data from Instagram, apart from the insights of the
 * client's connected accounts; a hidden or missing count is named, never drawn as 0.
 */
export function PublicProfilesPanel({ agencyId, clientId }: { agencyId: string; clientId: string }) {
  const intl = useIntl();
  const list = useQuery(publicProfilesQuery(agencyId, clientId));
  const profiles = list.data?.profiles ?? [];
  const [chosen, setChosen] = useState<string | null>(null);
  const profile = profiles.find((item) => item.id === chosen) ?? profiles[0];
  const detail = useQuery({ ...publicProfileQuery(agencyId, clientId, profile?.id ?? '', 30), enabled: profile?.latest != null });

  return (
    <Card
      title={<FormattedMessage id="analyze.public.title" />}
      subtitle={<FormattedMessage id="analyze.public.lead" />}
      actions={
        profiles.length > 1 && profile ? (
          <InlineSelect
            label={intl.formatMessage({ id: 'analyze.public.profile' })}
            value={profile.id}
            onChange={setChosen}
            options={profiles.map((item) => ({ value: item.id, label: `@${item.username}` }))}
          />
        ) : null
      }
    >
      <QueryStates query={list} />
      {list.data && profiles.length === 0 ? (
        <EmptyState
          level={3}
          icon="users"
          title={<FormattedMessage id="analyze.public.none.title" />}
          action={
            <Link className="c-btn c-btn--secondary" to="/agencies/$agencyId/clients/$clientId/connections" params={{ agencyId, clientId }}>
              <FormattedMessage id="analyze.public.none.action" />
            </Link>
          }
        >
          <FormattedMessage id="analyze.public.none.text" />
        </EmptyState>
      ) : null}
      {profile ? (
        <>
          <div className="l-cluster">
            <a className="u-strong u-ltr" href={profileAddress(profile.username)} target="_blank" rel="noopener noreferrer">
              @{profile.username}
              <span className="u-sr">
                {' '}
                <FormattedMessage id="common.newTab" />
              </span>
            </a>
            <ProfileState state={profile.state} />
          </div>
          {profile.latest ? (
            <>
              <dl className="c-dl">
                <dt>
                  <FormattedMessage id="analyze.public.followers" />
                </dt>
                <dd>
                  <Count count={profile.latest.followers} />
                </dd>
                <dt>
                  <FormattedMessage id="analyze.public.follows" />
                </dt>
                <dd>
                  <Count count={profile.latest.follows} />
                </dd>
                <dt>
                  <FormattedMessage id="analyze.public.media" />
                </dt>
                <dd>
                  <Count count={profile.latest.media} />
                </dd>
              </dl>
              <p className="u-tertiary">
                <FormattedMessage
                  id="analyze.public.asOf"
                  values={{ day: <UtcDay value={profile.latest.observed_on} />, read: <RelativeTime value={profile.latest.observed_at} /> }}
                />
              </p>
              <QueryStates query={detail} />
              {detail.data ? <RecentPosts media={detail.data.media} /> : null}
            </>
          ) : (
            <p className="u-secondary">
              <FormattedMessage id="analyze.public.notRead" />
            </p>
          )}
        </>
      ) : null}
    </Card>
  );
}

/** The most recent posts as the latest read saw them, each count with its state. */
function RecentPosts({ media }: { media: readonly PublicMedia[] }) {
  const intl = useIntl();
  if (media.length === 0) {
    return (
      <p className="u-secondary">
        <FormattedMessage id="analyze.public.noPosts" />
      </p>
    );
  }
  return (
    <TableScroll label={intl.formatMessage({ id: 'analyze.public.recent' })}>
      <table className="c-table c-table--compact">
        <caption className="u-sr">
          <FormattedMessage id="analyze.public.recent" />
        </caption>
        <thead>
          <tr>
            <th scope="col">
              <FormattedMessage id="analyze.public.column.post" />
            </th>
            <th scope="col">
              <FormattedMessage id="analyze.public.column.published" />
            </th>
            <th scope="col">
              <FormattedMessage id="analyze.public.column.likes" />
            </th>
            <th scope="col">
              <FormattedMessage id="analyze.public.column.comments" />
            </th>
            <th scope="col">
              <FormattedMessage id="analyze.public.column.views" />
            </th>
          </tr>
        </thead>
        <tbody>
          {media.map((item) => (
            <tr key={item.media_id}>
              <td>
                {item.permalink ? (
                  <a href={item.permalink} target="_blank" rel="noopener noreferrer">
                    <FormattedMessage id={mediaKind(item)} />
                    <span className="u-sr">
                      {' '}
                      <FormattedMessage id="common.newTab" />
                    </span>
                  </a>
                ) : (
                  <FormattedMessage id={mediaKind(item)} />
                )}
              </td>
              <td>{item.published_at ? <Day value={item.published_at} /> : <span className="a-novalue">—</span>}</td>
              <td>
                <Count count={item.likes} />
              </td>
              <td>
                <Count count={item.comments} />
              </td>
              <td>
                <Count count={item.views} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  );
}
