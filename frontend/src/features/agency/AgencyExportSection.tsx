import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { agencyExportQuery, downloadAgencyExport, requestAgencyExport, type AgencyExport } from '@/api/agencySettings';
import { describeError, isApiError, type ErrorMessage } from '@/api/errors';
import { PasswordField } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { QueryStates } from '@/components/ListStates';
import { ErrorNotice } from '@/components/Notice';
import { dayFormat } from '@/components/Time';
import { saveFile } from '@/features/analyze/shared';
import type { MessageId } from '@/i18n';

// The refusals of asking for the copy or downloading it, each in words (017-B, D-098).
export const exportErrors = {
  export_window_ended: 'closing.export.error.export_window_ended',
  invalid_credentials: 'settings.closure.error.invalid_credentials',
  reauthentication_required: 'closing.export.error.reauthentication_required',
  not_configured: 'closing.export.error.not_configured',
  agency_not_closing: 'closing.error.closure_not_open',
  export_not_ready: 'closing.export.error.export_not_ready',
  export_not_found: 'closing.export.gone',
  export_gone: 'closing.export.gone',
  access_denied: 'closing.export.error.access_denied',
} as const satisfies Record<string, MessageId>;

// Why the worker could not make the copy (the error codes of AgencyExportView).
const failures = {
  export_too_large: 'closing.export.failed.export_too_large',
  closure_completed: 'closing.export.failed.closure_completed',
  build_failed: 'closing.export.failed.build_failed',
} as const satisfies Record<string, MessageId>;

export type ExportStage = 'none' | 'pending' | 'ready' | 'failed' | 'gone';

/** What the latest copy is now: being made, ready to download, failed, or no longer kept. */
export function exportStage(item: AgencyExport | null, now: Date = new Date()): ExportStage {
  if (!item) return 'none';
  if (item.status === 'pending') return 'pending';
  if (item.status === 'failed') return 'failed';
  if (item.status === 'ready' && new Date(item.expires_at) > now) return 'ready';
  return 'gone';
}

/**
 * The copy of a closing agency's own data (017-B; D3 of the entry review of the remaining screens).
 * An Owner asks for it with the password until a day before the closing time and downloads the ZIP
 * file while it is kept. While the copy is being made, the page asks for its state again.
 */
export function AgencyExportSection({ agencyId }: { agencyId: string }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const state = useQuery({
    ...agencyExportQuery(agencyId),
    refetchInterval: (query) => (query.state.data?.export?.status === 'pending' ? 5_000 : false),
  });
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const download = useMutation({
    mutationFn: async () => saveFile(await downloadAgencyExport(agencyId), 'connect-agency-data.zip'),
    onError: async (error) => {
      setProblem(describeError(error, exportErrors));
      if (isApiError(error) && (error.status === 404 || error.status === 410)) {
        await queryClient.invalidateQueries({ queryKey: agencyExportQuery(agencyId).queryKey });
      }
    },
  });
  const day = (value: string) => intl.formatDate(new Date(value), dayFormat);
  const data = state.data;
  const item = data?.export ?? null;
  const stage = exportStage(item);
  const windowOpen = data?.window_ends_at ? new Date(data.window_ends_at) > new Date() : false;
  const size = (bytes: number) => intl.formatNumber(Math.max(0.1, bytes / 1_048_576), { maximumFractionDigits: 1 });

  return (
    <section className="a-closing__export l-stack" aria-labelledby="closing-export-title">
      <h2 className="c-card__title" id="closing-export-title">
        <FormattedMessage id="closing.export.title" />
      </h2>
      <p className="u-secondary">
        <FormattedMessage id="closing.export.lead" />
      </p>
      <QueryStates query={state} lines={2} />
      {data ? (
        <>
          {stage === 'pending' ? (
            <p role="status">
              <FormattedMessage id="closing.export.pending" />
            </p>
          ) : null}
          {stage === 'ready' && item ? (
            <p>
              <FormattedMessage
                id="closing.export.ready"
                values={{ size: size(item.byte_size ?? 0), rows: item.row_count ?? 0, day: <strong>{day(item.expires_at)}</strong> }}
              />
            </p>
          ) : null}
          {stage === 'failed' && item ? (
            <p>
              <FormattedMessage id={item.error_code ? failures[item.error_code] : 'closing.export.failed.build_failed'} />
            </p>
          ) : null}
          {stage === 'gone' ? (
            <p className="u-secondary">
              <FormattedMessage id="closing.export.gone" />
            </p>
          ) : null}
          <p className="u-secondary">
            {windowOpen && data.window_ends_at ? (
              <FormattedMessage id="closing.export.until" values={{ day: <strong>{day(data.window_ends_at)}</strong> }} />
            ) : (
              <FormattedMessage id="closing.export.ended" />
            )}
          </p>
          <ErrorNotice message={problem} />
          <div className="l-cluster">
            {stage === 'ready' ? (
              <button
                type="button"
                className="c-btn c-btn--primary"
                disabled={download.isPending}
                onClick={() => {
                  setProblem(null);
                  download.mutate();
                }}
              >
                <FormattedMessage id="closing.export.download" />
              </button>
            ) : null}
            {windowOpen && stage !== 'pending' ? (
              <button type="button" className="c-btn c-btn--secondary" onClick={() => setAsking(true)}>
                <FormattedMessage id={stage === 'none' ? 'closing.export.request' : 'closing.export.again'} />
              </button>
            ) : null}
          </div>
        </>
      ) : null}
      {asking ? <ExportDialog agencyId={agencyId} onClose={() => setAsking(false)} /> : null}
    </section>
  );
}

/** Asks for a new copy with the password; an account without one signs in with Google again. */
function ExportDialog({ agencyId, onClose }: { agencyId: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [password, setPassword] = useState('');
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const request = useMutation({
    mutationFn: () => requestAgencyExport(agencyId, password),
    onSuccess: (next) => {
      queryClient.setQueryData(agencyExportQuery(agencyId).queryKey, next);
      onClose();
    },
    onError: (error) => setProblem(describeError(error, exportErrors)),
  });
  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id="closing.export.dialog.title" />}
      submitLabel={<FormattedMessage id="closing.export.dialog.submit" />}
      busy={request.isPending}
      onSubmit={() => {
        if (request.isPending) return;
        setProblem(null);
        request.mutate();
      }}
    >
      <p>
        <FormattedMessage id="closing.export.dialog.text" />
      </p>
      <ErrorNotice message={problem} />
      <PasswordField
        id="export-password"
        size="md"
        label={<FormattedMessage id="settings.closure.dialog.password" />}
        hint={<FormattedMessage id="settings.closure.dialog.passwordHint" />}
        autoComplete="current-password"
        value={password}
        onChange={setPassword}
      />
    </FormDialog>
  );
}
