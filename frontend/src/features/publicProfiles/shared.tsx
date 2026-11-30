import { FormattedDate, FormattedMessage, useIntl } from 'react-intl';

import type { PublicCount, PublicMedia, PublicProfile } from '@/api/publicProfiles';
import { Badge, type BadgeTone } from '@/components/Badge';
import type { IconName } from '@/components/Icon';
import { dayFormat } from '@/components/Time';
import type { MessageId } from '@/i18n';

// Instagram public profiles (021-IG-P, D-122): what the Connections section and the Analyze panel
// share. Public data from Instagram, never insights of a connected account.

/** An Instagram username as the API takes it: 1 to 30 letters, digits, periods and underscores, in lowercase. */
export const USERNAME = /^[a-z0-9._]{1,30}$/;

/** What a person typed, as a username: without spaces or a leading @, in lowercase. */
export const typedUsername = (typed: string): string => typed.trim().replace(/^@/, '').toLowerCase();

/** The public page of an account on Instagram. */
export const profileAddress = (username: string): string => `https://www.instagram.com/${encodeURIComponent(username)}/`;

// The sentences for the refusals of the public-profile routes (contracts/openapi.json).
export const publicProfileErrors: Partial<Record<string, MessageId>> = {
  invalid_username: 'publicProfiles.error.invalid_username',
  validation_failed: 'publicProfiles.error.invalid_username',
  invalid_platform: 'publicProfiles.error.invalid_username',
  profile_exists: 'publicProfiles.error.profile_exists',
  profile_limit_reached: 'publicProfiles.error.profile_limit_reached',
  profile_not_found: 'publicProfiles.error.profile_not_found',
  reader_missing: 'publicProfiles.error.reader_missing',
  reader_reconnect_required: 'publicProfiles.error.reader_reconnect_required',
  read_too_soon: 'publicProfiles.error.read_too_soon',
  access_denied: 'publicProfiles.error.access_denied',
};

// Why a count has no value: its owner hides it, or Instagram does not return it.
const missingWords: Record<Exclude<PublicCount['state'], 'observed'>, MessageId> = {
  hidden: 'publicProfiles.count.hidden',
  not_returned: 'publicProfiles.count.not_returned',
};

/**
 * A count as people read it: the number, or why there is none. A count the account's owner hides
 * and a count Instagram does not return are named, never shown as 0.
 */
export function usePublicCount(): (count: PublicCount) => string {
  const intl = useIntl();
  return (count) =>
    count.state === 'observed'
      ? count.value === null
        ? intl.formatMessage({ id: 'publicProfiles.count.not_returned' })
        : intl.formatNumber(count.value, { maximumFractionDigits: 0 })
      : intl.formatMessage({ id: missingWords[count.state] });
}

/** A count in a table cell or a figure: the number, or the reason in the style of a missing value. */
export function Count({ count }: { count: PublicCount }) {
  const words = usePublicCount();
  if (count.state === 'observed' && count.value !== null) return <span className="u-num">{words(count)}</span>;
  return <span className="a-novalue">{words(count)}</span>;
}

const states: Record<PublicProfile['state'], { tone: BadgeTone; icon: IconName; id: MessageId }> = {
  pending: { tone: 'neutral', icon: 'hourglass', id: 'publicProfiles.state.pending' },
  active: { tone: 'success', icon: 'circle-check', id: 'publicProfiles.state.active' },
  unavailable: { tone: 'warning', icon: 'circle-slash', id: 'publicProfiles.state.unavailable' },
  reader_missing: { tone: 'warning', icon: 'plug', id: 'publicProfiles.state.reader_missing' },
  reader_reconnect_required: { tone: 'warning', icon: 'triangle-alert', id: 'publicProfiles.state.reader_reconnect_required' },
};

/** A profile's state, by an icon and a word. */
export function ProfileState({ state }: { state: PublicProfile['state'] }) {
  const shown = states[state];
  return (
    <Badge tone={shown.tone} icon={shown.icon}>
      <FormattedMessage id={shown.id} />
    </Badge>
  );
}

const kinds: Record<string, MessageId> = {
  REELS: 'publicProfiles.media.reel',
  IMAGE: 'publicProfiles.media.image',
  VIDEO: 'publicProfiles.media.video',
  CAROUSEL_ALBUM: 'publicProfiles.media.carousel',
};

/** A calendar day the API states in UTC, such as the day of an observation. */
export function UtcDay({ value }: { value: string }) {
  return (
    <time dateTime={value} className="a-nowrap">
      <FormattedDate value={new Date(`${value}T00:00:00Z`)} {...dayFormat} timeZone="UTC" />
    </time>
  );
}

/** What a post is: a reel, or a photo, a video or a carousel. */
export function mediaKind(media: Pick<PublicMedia, 'media_type' | 'product_type'>): MessageId {
  if (media.product_type === 'REELS') return 'publicProfiles.media.reel';
  return (media.media_type ? kinds[media.media_type] : undefined) ?? 'publicProfiles.media.post';
}
