import { Fragment, type ReactNode } from 'react';
import { FormattedMessage } from 'react-intl';

import { isApiError } from '@/api/errors';
import type { PersonFlag, PersonStage, Provenance } from '@/api/identity';
import { Badge, type BadgeTone } from '@/components/Badge';
import type { IconName } from '@/components/Icon';

// What the People tab and a person's page say alike (D6 of the entry review of the remaining
// screens): the stage as an icon and a word, the API's flags as sentences, and where a touch came from.

const stages: Record<PersonStage, { tone: BadgeTone; icon: IconName }> = {
  unlinked: { tone: 'neutral', icon: 'circle-dashed' },
  known: { tone: 'info', icon: 'user' },
  lead: { tone: 'brand', icon: 'user-plus' },
  customer: { tone: 'success', icon: 'badge-check' },
};

export function StageBadge({ stage }: { stage: PersonStage }) {
  const look = stages[stage] ?? stages.known;
  return (
    <Badge tone={look.tone} icon={look.icon}>
      <FormattedMessage id={`people.stage.${stage}`} />
    </Badge>
  );
}

const flags: readonly PersonFlag[] = ['lead_reported_unverified', 'purchase_reported', 'customer_status_unavailable'];

/** The flags of the API, each as its own sentence; a flag this screen does not know is left out. */
export function FlagNotes({ items }: { items: readonly PersonFlag[] }) {
  const known = flags.filter((flag) => items.includes(flag));
  if (known.length === 0) return null;
  return (
    <ul className="a-notes">
      {known.map((flag) => (
        <li key={flag}>
          <FormattedMessage id={`people.flag.${flag}`} />
        </li>
      ))}
    </ul>
  );
}

/** A code or a path, read left to right in both languages and kept apart from the sentence around it. */
const Code = ({ children }: { children: ReactNode }) => <bdi dir="ltr">{children}</bdi>;

/** The parts of a touch: the campaign and content codes of its link, and the page's path. */
export function touchParts(provenance: Provenance | null | undefined): ReactNode[] {
  if (!provenance) return [];
  const parts: ReactNode[] = [];
  if (provenance.campaign) parts.push(<FormattedMessage key="campaign" id="people.touch.campaign" values={{ code: <Code>{provenance.campaign}</Code> }} />);
  if (provenance.content) parts.push(<FormattedMessage key="content" id="people.touch.content" values={{ code: <Code>{provenance.content}</Code> }} />);
  if (!provenance.campaign && provenance.link_id) parts.push(<FormattedMessage key="link" id="people.touch.link" />);
  if (provenance.path) parts.push(<FormattedMessage key="path" id="people.touch.path" values={{ path: <Code>{provenance.path}</Code> }} />);
  return parts;
}

/** Parts of a sentence, each closed by a full stop, as the meta lines of the design system read. */
export function Sentences({ parts }: { parts: ReactNode[] }) {
  return (
    <>
      {parts.map((part, index) => (
        // The parts of one line keep their order; an index is their identity.
        <Fragment key={index}>
          {index > 0 ? ' ' : null}
          <FormattedMessage id="people.sentence" values={{ part }} />
        </Fragment>
      ))}
    </>
  );
}

/** A read the API refused because the person may not see this client's people. */
export const identityRefused = (error: unknown): boolean => isApiError(error) && error.status === 403;
