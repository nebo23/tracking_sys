import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { connectionsKey, requestSync, type Coverage, type StreamCoverage, type SyncInput, type SyncRequest } from '@/api/connections';
import { describeError, type ErrorMessage } from '@/api/errors';
import { Badge } from '@/components/Badge';
import { Field } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { ErrorNotice, Notice } from '@/components/Notice';
import { dayFormat } from '@/components/Time';

import { streamName } from './coverage';
import { connectionErrors } from './errors';
import { hasOpenRun, kindBlock, maxBackfillDays, parseDays, syncBody, type DaysError, type SyncKind } from './syncRules';

/** What a card says after the API accepted a request: the run it returned, never a finished read. */
export interface SyncRequested {
  request: SyncRequest;
  input: SyncInput;
}

interface SyncDialogProps {
  agencyId: string;
  clientId: string;
  connectionId: string;
  providerName: string;
  /** The coverage the card shows; the streams, their ranges and their runs come from the API. */
  coverage: Coverage;
  onRequested: (requested: SyncRequested) => void;
  onClose: () => void;
}

/** The name of a stream as a person reads it, or the API's own word for a stream Connect does not know. */
export function StreamLabel({ stream }: { stream: string }) {
  const known = streamName(stream);
  return known ? <FormattedMessage id={known} /> : <span className="u-mono u-ltr">{stream}</span>;
}

function StoredRange({ stream }: { stream: StreamCoverage }) {
  const intl = useIntl();
  const day = (value: string) => intl.formatDate(value, dayFormat);
  if (stream.covered_from && stream.complete_through) {
    return <FormattedMessage id="connections.sync.stored" values={{ from: day(stream.covered_from), through: day(stream.complete_through) }} />;
  }
  return <FormattedMessage id="connections.sync.stored.none" />;
}

const kinds: readonly SyncKind[] = ['incremental', 'backfill'];

/**
 * Asks for one read of one stream: its new data, or a number of days of older history. The
 * streams, their stored ranges and their limits are the ones the API returned for this
 * connection. A stream with a run that is still open cannot be chosen, and older history is
 * offered only where there is a stored range to extend. The API decides in every case.
 */
export function SyncDialog({ agencyId, clientId, connectionId, providerName, coverage, onRequested, onClose }: SyncDialogProps) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const streams = coverage.streams;
  const [chosen, setChosen] = useState<string | undefined>(() => (streams.find((stream) => !hasOpenRun(stream)) ?? streams[0])?.stream);
  const [kind, setKind] = useState<SyncKind>('incremental');
  const [daysText, setDaysText] = useState('');
  const [daysError, setDaysError] = useState<DaysError | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const daysRef = useRef<HTMLInputElement>(null);

  // The streams can change while the dialog is open, when the card reads its coverage again.
  const selected = streams.find((stream) => stream.stream === chosen);
  const max = selected ? maxBackfillDays(selected) : 0;
  const refresh = () => queryClient.invalidateQueries({ queryKey: connectionsKey(agencyId, clientId) });

  const request = useMutation({
    mutationFn: (input: SyncInput) => requestSync(agencyId, clientId, connectionId, input),
    async onSuccess(answer, input) {
      onRequested({ request: answer, input });
      onClose();
      await refresh();
    },
    async onError(failure) {
      setProblem(describeError(failure, connectionErrors));
      await refresh();
    },
  });

  const choose = (stream: StreamCoverage) => {
    setChosen(stream.stream);
    setDaysError(null);
    setProblem(null);
    if (kindBlock(stream, kind) !== null) setKind('incremental');
  };

  const submit = () => {
    setProblem(null);
    if (!selected) return;
    const block = kindBlock(selected, kind);
    if (block !== null) {
      // The coverage changed after the choice was made: say why, and send nothing.
      setProblem({ id: block });
      return;
    }
    let days: number | null = null;
    if (kind === 'backfill') {
      const parsed = parseDays(daysText, max);
      setDaysError(parsed.error);
      if (parsed.error !== null) {
        daysRef.current?.focus();
        return;
      }
      days = parsed.days;
    }
    request.mutate(syncBody(selected.stream, kind, days));
  };

  const block = selected ? kindBlock(selected, 'backfill') : null;

  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="connections.sync.title" values={{ provider: providerName }} />}
      submitLabel={<FormattedMessage id="connections.sync.submit" />}
      busy={request.isPending}
      onSubmit={submit}
      wide
    >
      <p className="u-secondary">
        <FormattedMessage id="connections.sync.lead" />
      </p>
      <ErrorNotice message={problem} />

      <fieldset className="a-fieldset">
        <legend className="c-field__label">
          <FormattedMessage id="connections.sync.stream" />
        </legend>
        <div className="l-stack l-stack--tight">
          {streams.map((stream) => {
            const open = hasOpenRun(stream);
            return (
              <label key={stream.stream} className="c-choice a-choice--card">
                <input
                  className="c-radio"
                  type="radio"
                  name="sync-stream"
                  value={stream.stream}
                  checked={stream.stream === chosen}
                  disabled={open}
                  onChange={() => choose(stream)}
                />
                <span className="u-strong">
                  <StreamLabel stream={stream.stream} />
                </span>
                {open ? (
                  <Badge icon="clock">
                    <FormattedMessage id={`connections.run.${stream.sync.state as 'queued' | 'running' | 'delayed' | 'budget_stopped'}`} />
                  </Badge>
                ) : null}
                <span className="u-secondary a-choice__more">
                  <StoredRange stream={stream} />
                  {' · '}
                  {stream.history_limit_days <= 1 ? (
                    <FormattedMessage id="connections.sync.limit.snapshot" />
                  ) : (
                    <FormattedMessage id="connections.sync.limit" values={{ days: stream.history_limit_days }} />
                  )}
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      {selected && hasOpenRun(selected) ? (
        <Notice tone="warning" quiet>
          <FormattedMessage id={kindBlock(selected, kind) ?? 'connections.sync.block.same'} />
        </Notice>
      ) : null}

      <fieldset className="a-fieldset">
        <legend className="c-field__label">
          <FormattedMessage id="connections.sync.kind" />
        </legend>
        <div className="l-stack l-stack--tight">
          {kinds.map((option) => {
            const unavailable = option === 'backfill' && block !== null && !(selected && hasOpenRun(selected));
            return (
              <label key={option} className="c-choice a-choice--card">
                <input
                  className="c-radio"
                  type="radio"
                  name="sync-kind"
                  value={option}
                  checked={kind === option}
                  disabled={unavailable}
                  aria-describedby={unavailable ? 'sync-kind-blocked' : undefined}
                  onChange={() => {
                    setKind(option);
                    setDaysError(null);
                    setProblem(null);
                  }}
                />
                <span className="u-strong">
                  <FormattedMessage id={`connections.sync.kind.${option}`} />
                </span>
                <span className="u-secondary a-choice__more">
                  <FormattedMessage id={`connections.sync.kind.${option}.more`} />
                </span>
              </label>
            );
          })}
        </div>
        {block !== null && !(selected && hasOpenRun(selected)) ? (
          <p className="c-field__hint" id="sync-kind-blocked">
            <FormattedMessage id={block} />
          </p>
        ) : null}
      </fieldset>

      {kind === 'backfill' && selected?.covered_from ? (
        <Field
          id="sync-days"
          ref={daysRef}
          size="md"
          label={<FormattedMessage id="connections.sync.days" />}
          hint={
            <FormattedMessage
              id="connections.sync.days.hint"
              values={{ max, from: intl.formatDate(selected.covered_from, dayFormat), provider: providerName }}
            />
          }
          inputMode="numeric"
          autoComplete="off"
          maxLength={6}
          required
          value={daysText}
          onChange={(value) => {
            setDaysText(value);
            if (daysError) setDaysError(null);
          }}
          error={daysError}
        />
      ) : null}
    </FormDialog>
  );
}
