import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useRef, useState, type ReactNode } from 'react';
import { FormattedMessage, useIntl, type IntlShape } from 'react-intl';

import { describeError, type ErrorMessage } from '@/api/errors';
import {
  erasePerson,
  erasureKinds,
  identityReviewQuery,
  peopleKey,
  personLabel,
  resolveErasure,
  type ErasureKind,
  type IdentityReview,
  type PersonErasure,
} from '@/api/identity';
import { exportsKey } from '@/api/reportDelivery';
import { trackingKey } from '@/api/tracking';
import { useClient } from '@/app/tenant';
import { Checkbox } from '@/components/Choice';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Field } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { Icon } from '@/components/Icon';
import { ListFailed } from '@/components/ListStates';
import { ErrorNotice, Notice } from '@/components/Notice';
import { PageHeading, usePageTitle } from '@/components/PageHeading';
import { TableScroll } from '@/components/TableScroll';
import type { MessageId } from '@/i18n';
import { focusFirstInvalid } from '@/lib/focusFirstInvalid';

import { Card } from '../analyze/parts';
import { erasureTargets } from '../tracking/rules';

/**
 * Privacy and data (B12; D7 of the entry review of the remaining screens), for Owners and Admins:
 * erase an identified person at their request, settle the erasures that wait for a decision, and
 * read what Connect keeps for the client and for how long. Visitors who were never identified are
 * erased by their token on Website tracking, which also lists every erasure of the client.
 */
export function PrivacyPage() {
  usePageTitle('privacy.title');
  const { client } = useClient();
  return (
    <>
      <div className="c-pagehead">
        <div>
          <PageHeading>
            <FormattedMessage id="privacy.title" />
          </PageHeading>
          <p className="c-pagehead__lead">
            <FormattedMessage id="privacy.lead" values={{ client: <bdi>{client.name}</bdi> }} />
          </p>
        </div>
      </div>
      <div className="l-stack l-stack--loose">
        <EraseCard />
        <WaitingCard />
        <KeptCard />
      </div>
    </>
  );
}

/** What an erasure did, in words: the targets it finished, joined in the language of the page. */
export function erasedWhat(intl: IntlShape, targets: Record<string, string>): string {
  return Object.entries(targets)
    .filter(([, outcome]) => outcome === 'done')
    .map(([target]) => {
      const known = erasureTargets.find((item) => item === target);
      return known ? intl.formatMessage({ id: `tracking.erasure.target.${known}` }) : target;
    })
    .join(intl.formatMessage({ id: 'tracking.erasures.join' }));
}

/** The sentence for the state an erasure reached. */
export function ErasureOutcome({ erasure }: { erasure: PersonErasure }) {
  const intl = useIntl();
  const what = erasedWhat(intl, erasure.target_outcomes);
  if (erasure.status === 'completed' || erasure.status === 'verified') {
    return (
      <Notice tone="success">
        <FormattedMessage id="privacy.outcome.done" values={{ what }} />
      </Notice>
    );
  }
  if (erasure.status === 'partially_completed') {
    return (
      <Notice tone="warning">
        <FormattedMessage id="privacy.outcome.partly" values={{ what }} />
      </Notice>
    );
  }
  const waiting: Record<string, MessageId> = {
    on_hold: 'privacy.outcome.held',
    paused_for_clarification: 'privacy.outcome.paused',
    rejected: 'privacy.outcome.rejected',
  };
  return (
    <Notice tone="info">
      <FormattedMessage id={waiting[erasure.status] ?? 'privacy.outcome.recorded'} />
    </Notice>
  );
}

/** After an erasure, the client's people, the requests that wait, the erasures and the saved exports are read again. */
export async function afterErasure(queryClient: QueryClient, agencyId: string, clientId: string): Promise<void> {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: peopleKey(agencyId, clientId) }),
    queryClient.invalidateQueries({ queryKey: trackingKey(agencyId, clientId, 'erasures') }),
    // An erasure revokes every saved export of the client (016-C, D-095 D7).
    queryClient.invalidateQueries({ queryKey: exportsKey(agencyId, clientId) }),
  ]);
}

// An example in a hint is read left to right in both languages.
const fieldHints: Record<ErasureKind, { id: MessageId; example?: string }> = {
  email: { id: 'privacy.erase.hint.email', example: 'name@example.com' },
  phone: { id: 'privacy.erase.hint.phone', example: '+20 100 123 4567' },
  customer_ref: { id: 'privacy.erase.hint.customer_ref' },
};
const kindWords: Record<ErasureKind, MessageId> = {
  email: 'people.keys.kind.email',
  phone: 'people.keys.kind.phone',
  customer_ref: 'people.keys.kind.customer_ref',
};
const invalid: Record<ErasureKind, MessageId> = {
  email: 'privacy.erase.error.invalid.email',
  phone: 'privacy.erase.error.invalid.phone',
  customer_ref: 'privacy.erase.error.invalid.customer_ref',
};

function EraseDialog({ onErased, onClose }: { onErased: (erasure: PersonErasure) => void; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const [kind, setKind] = useState<ErasureKind>('email');
  const [value, setValue] = useState('');
  const [objected, setObjected] = useState(false);
  const [error, setError] = useState<MessageId | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const erase = useMutation({
    mutationFn: () => erasePerson(agencyId, clientId, { identifier: { kind, value: value.trim() } }, objected),
    async onSuccess(erased) {
      await afterErasure(queryClient, agencyId, clientId);
      onErased(erased);
    },
    onError: (failure) =>
      setProblem(
        describeError(failure, {
          access_denied: 'privacy.erase.error.unknown',
          identifier_invalid: invalid[kind],
          phone_country_required: 'privacy.erase.error.country',
        }),
      ),
  });
  const submit = () => {
    const found: MessageId | null = value.trim() === '' ? 'field.error.required' : null;
    setError(found);
    setProblem(null);
    if (!focusFirstInvalid([found, field])) erase.mutate();
  };
  return (
    <FormDialog
      isOpen
      alert
      wide
      tone="danger"
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="privacy.erase.title" />}
      submitLabel={<FormattedMessage id="privacy.erase.submit" />}
      busy={erase.isPending}
      onSubmit={submit}
    >
      <p>
        <FormattedMessage id="privacy.erase.text" />
      </p>
      <ErrorNotice message={problem} />
      <fieldset className="a-fieldset">
        <legend className="c-field__label">
          <FormattedMessage id="privacy.erase.by" />
        </legend>
        <div className="l-cluster">
          {erasureKinds.map((option) => (
            <label key={option} className="c-choice">
              <input
                className="c-radio"
                type="radio"
                name="erase-person-by"
                value={option}
                checked={kind === option}
                onChange={() => {
                  setKind(option);
                  setError(null);
                  setProblem(null);
                }}
              />
              <span>
                <FormattedMessage id={kindWords[option]} />
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <Field
        id="erase-person-value"
        ref={field}
        size="md"
        dir="ltr"
        type={kind === 'email' ? 'email' : kind === 'phone' ? 'tel' : 'text'}
        autoComplete="off"
        spellCheck={false}
        label={<FormattedMessage id={kindWords[kind]} />}
        hint={<FormattedMessage id={fieldHints[kind].id} values={{ example: <bdi dir="ltr">{fieldHints[kind].example}</bdi> }} />}
        value={value}
        onChange={setValue}
        error={error}
      />
      <Checkbox id="erase-person-objected" checked={objected} onChange={setObjected}>
        <FormattedMessage id="privacy.erase.objected" />
      </Checkbox>
    </FormDialog>
  );
}

function EraseCard() {
  const { agencyId, clientId } = useClient();
  const [erasing, setErasing] = useState(false);
  const [erased, setErased] = useState<PersonErasure | null>(null);
  return (
    <Card
      title={<FormattedMessage id="privacy.erase.card" />}
      subtitle={
        <FormattedMessage
          id="privacy.erase.lead"
          values={{
            tracking: (text: ReactNode[]) => (
              <Link to="/agencies/$agencyId/clients/$clientId/tracking" params={{ agencyId, clientId }}>
                {text}
              </Link>
            ),
          }}
        />
      }
      actions={
        <button
          type="button"
          className="c-btn c-btn--secondary c-btn--sm"
          onClick={() => {
            setErased(null);
            setErasing(true);
          }}
        >
          <Icon name="trash-2" size="sm" />
          <FormattedMessage id="privacy.erase.open" />
        </button>
      }
    >
      {erased ? <ErasureOutcome erasure={erased} /> : (
        <p className="u-secondary">
          <FormattedMessage id="privacy.erase.none" />
        </p>
      )}
      {erasing ? (
        <EraseDialog
          onErased={(erasure) => {
            setErased(erasure);
            setErasing(false);
          }}
          onClose={() => setErasing(false)}
        />
      ) : null}
    </Card>
  );
}

type Decision = { requestId: string; subjectId: string } | { requestId: string; events: 'erase' | 'retain' };

function WaitingCard() {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const { agencyId, clientId } = useClient();
  const review = useQuery(identityReviewQuery(agencyId, clientId));
  const [deciding, setDeciding] = useState<Decision | null>(null);
  const [settled, setSettled] = useState<PersonErasure | null>(null);
  if (review.isError) {
    return (
      <Card title={<FormattedMessage id="privacy.waiting.title" />}>
        <ListFailed error={review.error} retry={() => void review.refetch()} />
      </Card>
    );
  }
  const requests = review.data?.erasure_requests ?? [];
  if (requests.length === 0 && !settled) return null;
  const keys: IdentityReview['contested_keys'] = review.data?.contested_keys ?? [];
  // The review read names no request's identifier, so a person is offered for a paused erasure
  // only when one erasure waits and one identifier is shared: then they can only belong together.
  // Otherwise the people are links to their pages, where an Owner erases the one who asked.
  const choosable = requests.filter((request) => request.status === 'paused_for_clarification').length === 1 && keys.length === 1;

  const decide = async (decision: Decision) => {
    const result = await resolveErasure(
      agencyId,
      clientId,
      decision.requestId,
      'subjectId' in decision ? { subject_id: decision.subjectId } : { unresolved_events: decision.events },
    );
    await afterErasure(queryClient, agencyId, clientId);
    setSettled(result);
    setDeciding(null);
  };

  return (
    <Card title={<FormattedMessage id="privacy.waiting.title" />} subtitle={<FormattedMessage id="privacy.waiting.lead" />}>
      {settled ? <ErasureOutcome erasure={settled} /> : null}
      {requests.map((request) => (
        <article key={request.id} className="a-waiting">
          {request.status === 'on_hold' ? (
            <>
              <h3 className="a-waiting__title">
                <FormattedMessage id="privacy.waiting.held.title" />
              </h3>
              <p className="u-secondary">
                <FormattedMessage id="privacy.waiting.held.text" />
              </p>
              <div className="l-cluster">
                <button type="button" className="c-btn c-btn--danger c-btn--sm" onClick={() => setDeciding({ requestId: request.id, events: 'erase' })}>
                  <FormattedMessage id="privacy.waiting.held.erase" />
                </button>
                <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setDeciding({ requestId: request.id, events: 'retain' })}>
                  <FormattedMessage id="privacy.waiting.held.keep" />
                </button>
              </div>
            </>
          ) : (
            <>
              <h3 className="a-waiting__title">
                <FormattedMessage id="privacy.waiting.paused.title" />
              </h3>
              {keys.length === 0 ? (
                <p className="u-secondary">
                  <FormattedMessage id="privacy.waiting.paused.merged" />
                </p>
              ) : (
                <>
                  <p className="u-secondary">
                    <FormattedMessage id={choosable ? 'privacy.waiting.paused.text' : 'privacy.waiting.paused.several'} />
                  </p>
                  {keys.map((key) => {
                    const shared = intl.formatMessage({ id: 'privacy.waiting.shared' }, { kind: intl.formatMessage({ id: kindWords[key.kind as ErasureKind] ?? 'people.keys.kind.other' }) });
                    return (
                      <TableScroll key={key.key_id} label={shared}>
                        <table className="c-table c-table--compact">
                          <caption className="a-waiting__caption">{shared}</caption>
                          <tbody>
                            {key.candidates.map((candidate) => (
                              <tr key={candidate}>
                                <th scope="row">
                                  <Link to="/agencies/$agencyId/clients/$clientId/attribution/people/$personId" params={{ agencyId, clientId, personId: candidate }}>
                                    <FormattedMessage id="people.person" values={{ label: <bdi dir="ltr">{personLabel(candidate)}</bdi> }} />
                                  </Link>
                                </th>
                                {choosable ? (
                                  <td className="is-num">
                                    <button type="button" className="c-btn c-btn--danger-quiet c-btn--sm" onClick={() => setDeciding({ requestId: request.id, subjectId: candidate })}>
                                      <FormattedMessage id="privacy.waiting.paused.choose" values={{ label: personLabel(candidate) }} />
                                    </button>
                                  </td>
                                ) : null}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </TableScroll>
                    );
                  })}
                </>
              )}
            </>
          )}
        </article>
      ))}
      {deciding ? (
        <ConfirmDialog
          title={'subjectId' in deciding ? 'privacy.waiting.confirm.person' : deciding.events === 'erase' ? 'privacy.waiting.confirm.erase' : 'privacy.waiting.confirm.keep'}
          values={'subjectId' in deciding ? { label: personLabel(deciding.subjectId) } : undefined}
          text={'subjectId' in deciding ? 'privacy.erase.text' : deciding.events === 'erase' ? 'privacy.waiting.confirm.eraseText' : 'privacy.waiting.confirm.keepText'}
          submit={'subjectId' in deciding ? 'privacy.erase.submit' : deciding.events === 'erase' ? 'privacy.waiting.held.erase' : 'privacy.waiting.held.keep'}
          keep="common.cancel"
          danger={'subjectId' in deciding || deciding.events === 'erase'}
          errors={{ clarification_required: 'privacy.waiting.error.clarification', request_state: 'privacy.waiting.error.state' }}
          onConfirm={() => decide(deciding)}
          onClose={() => setDeciding(null)}
        />
      ) : null}
    </Card>
  );
}

// What Connect keeps for a client and for how long: the provisional development periods of D-027
// (events, visitors and consent, counters, erasure records), D-025 (the records that refuse an
// erased person's data), D-067 (payment evidence and imports), D-068 (bookings, deals and WhatsApp
// referrals) and D-095 (saved exports).
const kept: Array<{ what: MessageId; how: MessageId }> = [
  { what: 'privacy.kept.events', how: 'privacy.kept.months13' },
  { what: 'privacy.kept.visitors', how: 'privacy.kept.months13Activity' },
  { what: 'privacy.kept.counters', how: 'privacy.kept.days30' },
  { what: 'privacy.kept.payments', how: 'privacy.kept.client' },
  { what: 'privacy.kept.imports', how: 'privacy.kept.months13' },
  { what: 'privacy.kept.business', how: 'privacy.kept.months13Update' },
  { what: 'privacy.kept.exports', how: 'privacy.kept.days7' },
  { what: 'privacy.kept.erasures', how: 'privacy.kept.client' },
  { what: 'privacy.kept.raw', how: 'privacy.kept.never' },
];

function KeptCard() {
  const intl = useIntl();
  return (
    <Card title={<FormattedMessage id="privacy.kept.title" />} subtitle={<FormattedMessage id="privacy.kept.lead" />} flush>
      <TableScroll label={intl.formatMessage({ id: 'privacy.kept.title' })}>
        <table className="c-table">
          <thead>
            <tr>
              <th scope="col">
                <FormattedMessage id="privacy.kept.column.what" />
              </th>
              <th scope="col">
                <FormattedMessage id="privacy.kept.column.how" />
              </th>
            </tr>
          </thead>
          <tbody>
            {kept.map((row) => (
              <tr key={row.what}>
                <td>
                  <FormattedMessage id={row.what} />
                </td>
                <td>
                  <FormattedMessage id={row.how} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableScroll>
    </Card>
  );
}
