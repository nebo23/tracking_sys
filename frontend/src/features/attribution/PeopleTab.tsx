import { useInfiniteQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { FormattedMessage, useIntl } from 'react-intl';

import { peopleQuery, personLabel, personStages, type PersonStage } from '@/api/identity';
import { InlineSelect } from '@/components/Choice';
import { ListNone, QueryStates } from '@/components/ListStates';
import { TableScroll } from '@/components/TableScroll';
import { Moment } from '@/components/Time';

import { Card } from '../analyze/parts';
import { FlagNotes, StageBadge, identityRefused } from './people';

type StageChoice = PersonStage | 'all';

interface PeopleTabProps {
  agencyId: string;
  clientId: string;
  stage: PersonStage | undefined;
  onStage: (stage: PersonStage | undefined) => void;
}

/**
 * People (C11; D6 of the entry review of the remaining screens): the client's identified people by
 * their pseudonymous labels, with their stage, filtered by stage. It only reads, and never shows an
 * email address, a phone number or a customer reference: the API returns none.
 */
export function PeopleTab({ agencyId, clientId, stage, onStage }: PeopleTabProps) {
  const intl = useIntl();
  const people = useInfiniteQuery(peopleQuery(agencyId, clientId, stage));
  const refused = people.isError && identityRefused(people.error);
  const items = people.data?.pages.flatMap((page) => page.items) ?? [];
  const choices: StageChoice[] = ['all', ...personStages];

  return (
    <Card
      title={<FormattedMessage id="people.title" />}
      subtitle={<FormattedMessage id="people.lead" />}
      actions={
        <InlineSelect<StageChoice>
          label={intl.formatMessage({ id: 'people.stage.label' })}
          value={stage ?? 'all'}
          onChange={(next) => onStage(next === 'all' ? undefined : next)}
          options={choices.map((item) => ({ value: item, label: intl.formatMessage({ id: item === 'all' ? 'people.stage.all' : `people.stage.${item}` }) }))}
        />
      }
      footer={
        people.hasNextPage ? (
          <button type="button" className="c-btn c-btn--secondary c-btn--sm" disabled={people.isFetchingNextPage} onClick={() => void people.fetchNextPage()}>
            <FormattedMessage id="people.more" />
          </button>
        ) : undefined
      }
      flush
    >
      {refused ? (
        <ListNone>
          <FormattedMessage id="people.refused" />
        </ListNone>
      ) : (
        <QueryStates query={people} />
      )}
      {people.isSuccess && items.length === 0 ? (
        <ListNone>
          <FormattedMessage id={stage === 'customer' ? 'people.none.customer' : stage ? 'people.none.stage' : 'people.none'} />
        </ListNone>
      ) : null}
      {items.length > 0 ? (
        <TableScroll label={intl.formatMessage({ id: 'people.title' })}>
          <table className="c-table">
            <thead>
              <tr>
                <th scope="col">
                  <FormattedMessage id="people.column.person" />
                </th>
                <th scope="col">
                  <FormattedMessage id="people.column.stage" />
                </th>
                <th scope="col">
                  <FormattedMessage id="people.column.notes" />
                </th>
                <th scope="col">
                  <FormattedMessage id="people.column.changed" />
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((person) => (
                <tr key={person.id}>
                  <th scope="row">
                    <Link
                      className="c-table__primary"
                      to="/agencies/$agencyId/clients/$clientId/attribution/people/$personId"
                      params={{ agencyId, clientId, personId: person.id }}
                    >
                      <FormattedMessage id="people.person" values={{ label: <bdi dir="ltr">{personLabel(person.id)}</bdi> }} />
                    </Link>
                  </th>
                  <td>
                    <StageBadge stage={person.stage} />
                  </td>
                  {person.flags.length > 0 ? (
                    <td>
                      <FlagNotes items={person.flags} />
                    </td>
                  ) : (
                    <td className="is-absent">
                      <span aria-hidden="true">—</span>
                    </td>
                  )}
                  <td>
                    <Moment value={person.updated_at} />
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
