import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { describeError, type ErrorMessage } from '@/api/errors';
import { sitesQuery } from '@/api/links';
import { createProbe, readProbe, trackingKey, type IngestionSource, type IssuedProbe } from '@/api/tracking';
import { apiOrigin } from '@/app/config';
import { useClient } from '@/app/tenant';
import { Badge, type BadgeTone } from '@/components/Badge';
import { SelectField } from '@/components/Choice';
import { CopyField } from '@/components/CopyField';
import { Field } from '@/components/Field';
import type { IconName } from '@/components/Icon';
import { ErrorNotice, Notice } from '@/components/Notice';
import type { MessageId } from '@/i18n';

import {
  checkSiteAddress,
  observations,
  probeCommand,
  supportSummary,
  type CheckState,
  type Observation,
  type ObservationValue,
  type SiteCheck,
  type SummaryLine,
} from './rules';

const looks: Record<CheckState, { tone: BadgeTone; icon: IconName }> = {
  configured: { tone: 'info', icon: 'circle-check' },
  observed: { tone: 'success', icon: 'badge-check' },
  self_reported: { tone: 'neutral', icon: 'user' },
  not_tested: { tone: 'neutral', icon: 'circle-dashed' },
  blocked: { tone: 'warning', icon: 'triangle-alert' },
  unsupported: { tone: 'neutral', icon: 'circle-slash' },
  failed: { tone: 'danger', icon: 'circle-x' },
};

/** A state is said with an icon and a word, never by color alone. */
function StateBadge({ state }: { state: CheckState }) {
  return (
    <Badge tone={looks[state].tone} icon={looks[state].icon}>
      <FormattedMessage id={`tracking.check.state.${state}`} />
    </Badge>
  );
}

const POLL_MS = 3000;

/**
 * Checks of one browser source's installation (021-A2): its configuration from the API, an exact
 * comparison of a site address with its registered sites, the link destinations it does not cover,
 * an isolated probe from the site (H-01), the operator's own observations and a redacted summary.
 * Everything typed here lives in this dialog only and is gone when it closes. Owners and admins only.
 */
export function InstallChecks({ source }: { source: IngestionSource }) {
  const intl = useIntl();
  const { agencyId, clientId } = useClient();
  const sites = source.allowed_origins ?? [];
  const [address, setAddress] = useState('');
  const [siteCheck, setSiteCheck] = useState<SiteCheck | null>(null);
  const [probeSite, setProbeSite] = useState(sites[0] ?? '');
  const [issued, setIssued] = useState<IssuedProbe | null>(null);
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const [seen, setSeen] = useState<Record<Observation, ObservationValue>>(
    () => Object.fromEntries(observations.map((item) => [item, 'unchecked'])) as Record<Observation, ObservationValue>,
  );
  const destinations = useQuery(sitesQuery(agencyId, clientId));

  const start = useMutation({
    mutationFn: () => createProbe(agencyId, clientId, source.id, probeSite),
    // The answer holds the one-time capability; it is handed on and not kept by the request.
    gcTime: 0,
    onSuccess: (value) => {
      setProblem(null);
      setIssued(value);
    },
    onError: (failure) =>
      setProblem(
        describeError(failure, {
          probe_limit: 'tracking.check.probe.limit',
          source_unavailable: 'tracking.check.probe.sourceOff',
        }),
      ),
  });
  const probeId = issued?.probe.id ?? null;
  const probe = useQuery({
    queryKey: trackingKey(agencyId, clientId, `probe-${probeId ?? 'none'}`),
    queryFn: () => readProbe(agencyId, clientId, probeId ?? ''),
    enabled: probeId !== null,
    gcTime: 0,
    refetchInterval: (query) => (query.state.data && query.state.data.status !== 'pending' ? false : POLL_MS),
  });
  const probeStatus = probe.data?.status ?? (issued ? 'pending' : null);

  const active = source.status === 'active';
  const probeState: CheckState = probeStatus === 'received' ? 'observed' : probeStatus === 'origin_mismatch' || probeStatus === 'expired' ? 'failed' : 'not_tested';
  const uncovered = (destinations.data ?? []).filter((item) => item.status === 'active' && !sites.includes(item.origin)).map((item) => item.origin);
  const destinationState: CheckState = destinations.isSuccess ? (uncovered.length === 0 ? 'configured' : 'blocked') : 'not_tested';

  const configuration: Array<[MessageId, SummaryLine]> = [
    [
      'tracking.check.step.source_state',
      {
        step: 'source_state',
        state: active ? 'configured' : 'blocked',
        reason: active ? undefined : 'disabled',
      },
    ],
    [
      'tracking.check.step.source_key',
      {
        step: 'source_key',
        state: source.public_key ? 'configured' : 'blocked',
        reason: source.public_key ? undefined : 'missing',
      },
    ],
    [
      'tracking.check.step.source_sites',
      {
        step: 'source_sites',
        state: sites.length > 0 ? 'configured' : 'blocked',
        reason: sites.length > 0 ? undefined : 'missing',
      },
    ],
    [
      'tracking.check.step.source_notice',
      {
        step: 'source_notice',
        state: source.notice_sha256 ? 'configured' : 'blocked',
        reason: source.notice_sha256 ? undefined : 'missing',
      },
    ],
  ];
  const lines: SummaryLine[] = [
    ...configuration.map(([, line]) => line),
    {
      step: 'site_address',
      state: siteCheck?.state ?? 'not_tested',
      reason: siteCheck?.reason,
    },
    {
      step: 'link_destinations',
      state: destinationState,
      reason: destinationState === 'blocked' ? 'not_covered' : undefined,
    },
    {
      step: 'probe',
      state: probeState,
      reason: probeStatus && probeStatus !== 'received' ? probeStatus : undefined,
    },
    ...observations.map((item): SummaryLine => ({
      step: item,
      state: seen[item] === 'unchecked' ? 'not_tested' : 'self_reported',
      reason: seen[item] === 'unchecked' ? undefined : seen[item],
    })),
  ];
  const observationOptions = (['unchecked', 'yes', 'no'] as const).map((value) => ({
    value,
    label: intl.formatMessage({ id: `tracking.check.seen.${value}` }),
  }));

  return (
    <div className="l-stack">
      <h3 className="c-section-title">
        <FormattedMessage id="tracking.check.title" />
      </h3>
      <Notice tone="info" quiet>
        <FormattedMessage id="tracking.check.lead" />
      </Notice>
      <ul className="a-checks">
        {configuration.map(([label, line]) => (
          <li key={line.step} className="l-cluster">
            <span>
              <FormattedMessage id={label} />
            </span>
            <StateBadge state={line.state} />
          </li>
        ))}
        <li className="l-cluster">
          <span>
            <FormattedMessage id="tracking.check.step.installed" />
          </span>
          <StateBadge state={probeState} />
        </li>
      </ul>

      <div className="l-stack l-stack--tight">
        <Field
          id={`check-address-${source.id}`}
          size="md"
          dir="ltr"
          autoComplete="off"
          spellCheck={false}
          label={<FormattedMessage id="tracking.check.address.label" />}
          hint={<FormattedMessage id="tracking.check.address.hint" />}
          value={address}
          onChange={(value) => {
            setAddress(value);
            setSiteCheck(null);
          }}
        />
        <div>
          <button type="button" className="c-btn c-btn--secondary c-btn--sm" onClick={() => setSiteCheck(checkSiteAddress(address, sites))}>
            <FormattedMessage id="tracking.check.address.submit" />
          </button>
        </div>
        {siteCheck ? (
          <p role="status" className="l-cluster">
            <StateBadge state={siteCheck.state} />
            <FormattedMessage
              id={siteCheck.state === 'configured' ? 'tracking.check.address.match' : `tracking.check.address.reason.${siteCheck.reason ?? 'malformed'}`}
            />
          </p>
        ) : null}
      </div>

      <div className="l-stack l-stack--tight">
        <h4 className="c-field__label">
          <FormattedMessage id="tracking.check.destinations.title" />
        </h4>
        {destinations.isSuccess ? (
          uncovered.length === 0 ? (
            <p className="l-cluster">
              <StateBadge state="configured" />
              <FormattedMessage id="tracking.check.destinations.covered" />
            </p>
          ) : (
            <>
              <p className="l-cluster">
                <StateBadge state="blocked" />
                <FormattedMessage id="tracking.check.destinations.uncovered" values={{ count: uncovered.length }} />
              </p>
              <span className="l-cluster a-chips">
                {uncovered.map((origin) => (
                  <span key={origin} className="c-chip u-mono u-ltr">
                    {origin.replace(/^https?:\/\//, '')}
                  </span>
                ))}
              </span>
            </>
          )
        ) : (
          <p className="c-field__hint">
            <FormattedMessage id="tracking.check.destinations.unread" />
          </p>
        )}
      </div>

      <div className="l-stack l-stack--tight">
        <h4 className="c-field__label">
          <FormattedMessage id="tracking.check.probe.title" />
        </h4>
        <p className="c-field__hint">
          <FormattedMessage id="tracking.check.probe.lead" />
        </p>
        <ErrorNotice message={problem} />
        {issued === null || probeStatus !== 'pending' ? (
          <div className="l-cluster">
            {sites.length > 1 ? (
              <SelectField
                label={<FormattedMessage id="tracking.check.probe.site" />}
                value={probeSite}
                onChange={setProbeSite}
                options={sites.map((origin) => ({
                  value: origin,
                  label: origin,
                }))}
              />
            ) : null}
            <button
              type="button"
              className="c-btn c-btn--secondary c-btn--sm"
              disabled={!active || probeSite === '' || start.isPending}
              onClick={() => {
                setIssued(null);
                start.mutate();
              }}
            >
              <FormattedMessage id={issued ? 'tracking.check.probe.again' : 'tracking.check.probe.start'} />
            </button>
          </div>
        ) : null}
        {issued && probeStatus === 'pending' ? (
          <>
            <CopyField
              id={`probe-command-${source.id}`}
              label={<FormattedMessage id="tracking.check.probe.command" values={{ site: issued.probe.origin }} />}
              hint={<FormattedMessage id="tracking.check.probe.commandHint" />}
              value={probeCommand(apiOrigin, source.public_key ?? '', issued.capability)}
              multiline
            />
            <p role="status" className="l-cluster">
              <Badge icon="loader-circle">
                <FormattedMessage id="tracking.check.probe.waiting" />
              </Badge>
            </p>
          </>
        ) : null}
        {probeStatus && probeStatus !== 'pending' ? (
          <p role="status" className="l-cluster">
            <StateBadge state={probeState} />
            <FormattedMessage id={`tracking.check.probe.result.${probeStatus}`} />
          </p>
        ) : null}
      </div>

      <fieldset className="a-fieldset l-stack l-stack--tight">
        <legend className="c-field__label">
          <FormattedMessage id="tracking.check.seen.title" />
        </legend>
        <p className="c-field__hint">
          <FormattedMessage id="tracking.check.seen.lead" />
        </p>
        {observations.map((item) => (
          <SelectField
            key={item}
            label={<FormattedMessage id={`tracking.check.seen.${item}`} />}
            value={seen[item]}
            onChange={(value) => setSeen((current) => ({ ...current, [item]: value }))}
            options={observationOptions}
          />
        ))}
      </fieldset>

      <CopyField
        id={`check-summary-${source.id}`}
        label={<FormattedMessage id="tracking.check.summary.label" />}
        hint={<FormattedMessage id="tracking.check.summary.hint" />}
        value={supportSummary(lines, new Date())}
        multiline
      />
    </div>
  );
}

const platforms = ['framer', 'webflow', 'wordpress'] as const;

/** Where each website builder takes the installation code (fact sheet 021-A2 section 2). */
export function PlatformGuides() {
  return (
    <div className="l-stack l-stack--tight">
      <h3 className="c-section-title">
        <FormattedMessage id="tracking.guide.title" />
      </h3>
      {platforms.map((platform) => (
        <details key={platform} className="a-guide">
          <summary className="u-strong">
            <FormattedMessage id={`tracking.guide.${platform}.name`} />
          </summary>
          <p>
            <FormattedMessage id={`tracking.guide.${platform}.steps`} />
          </p>
          <p className="c-field__hint">
            <FormattedMessage id={`tracking.guide.${platform}.note`} />
          </p>
        </details>
      ))}
      <Notice tone="info" quiet>
        <FormattedMessage id="tracking.guide.noSocial" />
      </Notice>
    </div>
  );
}
