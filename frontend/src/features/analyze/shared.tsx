import { useMutation, useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState, type ReactNode } from 'react';
import { FormattedMessage, useIntl, type IntlShape } from 'react-intl';

import { connectionProvidersQuery, connectionsQuery, type Connection, type ConnectionProviderItem, type ProviderFamily } from '@/api/connections';
import { describeError, isApiError, type ErrorMessage } from '@/api/errors';
import type { ReportExport } from '@/api/reportDelivery';
import { exportable, reportCsv, type Amount, type CsvFamily, type ReportScope } from '@/api/reports';
import { InlineSelect } from '@/components/Choice';
import { Icon } from '@/components/Icon';
import { ErrorNotice, Notice } from '@/components/Notice';
import { PageHeading } from '@/components/PageHeading';
import { Moment } from '@/components/Time';
import { familyOf, providerLabel } from '@/features/connections/providers';
import { SaveExportButton } from '@/features/reports/SaveExport';

import { daysIn, endsToday, isDate, presetOf, presetRange, presets, rangeFromSearch, rangeProblem, toReportRange, type DayRange, type Preset } from './range';
import type { AnalyzeSearch } from './search';

// ------------------------------------------------------------------ The address --

export { analyzeSearch, type AnalyzeSearch } from './search';

export interface AnalyzeState {
  range: DayRange;
  scope: ReportScope;
}

/**
 * The days and the comparison of a page, from its address and the person's client. `published` is
 * the last day the page's source has published, when it trails the last complete day (D-132).
 */
export function reportScope(agencyId: string, clientId: string, search: AnalyzeSearch, now: Date = new Date(), published?: string | null): AnalyzeState {
  const range = rangeFromSearch(search, now, published);
  return { range, scope: { agencyId, clientId, range: toReportRange(range), compare: search.compare === true } };
}

// ------------------------------------------------------------------- Connections --

const readable = (connection: Connection) => connection.status === 'active' || connection.status === 'reconnect_required';

// The family of each provider comes from the API's catalog (021-H1); the catalog is a help, not a
// gate: while it loads or fails, this build's presentation names the families it knows.
function useFamilyConnections(agencyId: string, clientId: string, family: ProviderFamily) {
  const catalog = useQuery({ ...connectionProvidersQuery(agencyId, clientId), retry: false });
  const known: readonly ConnectionProviderItem[] | undefined = catalog.data;
  return useQuery({
    ...connectionsQuery(agencyId, clientId),
    select: (connections) => connections.filter((connection) => familyOf(connection.provider, known) === family && readable(connection)),
  });
}

/** The client's social accounts that a report can read, such as Instagram and YouTube. */
export function useSocialConnections(agencyId: string, clientId: string) {
  return useFamilyConnections(agencyId, clientId, 'social');
}

/** The client's advertising accounts whose spend a report can read. */
export function useSpendConnections(agencyId: string, clientId: string) {
  return useFamilyConnections(agencyId, clientId, 'advertising');
}

/** The connection the address names when it is one of these, otherwise the first. */
export function chosenConnection(connections: readonly Connection[] | undefined, chosen: string | undefined): Connection | undefined {
  return connections?.find((connection) => connection.id === chosen) ?? connections?.[0];
}

/** A connection as a person knows it: its provider, or the API's own word for one this build does not know, and the account's own label. */
export function accountName(connection: Connection, intl: IntlShape): string {
  const { name } = providerLabel(connection.provider);
  const provider = name ? intl.formatMessage({ id: name }) : connection.provider;
  const account = connection.account?.label ?? connection.account?.external_account_id;
  return account ? `${provider} (${account})` : provider;
}

// -------------------------------------------------------------------------- Money --

/**
 * An amount as the API states it: its decimal text in its currency, formatted, never recomputed
 * through a floating-point number (016-A, "Answer").
 */
export function money(intl: IntlShape, amount: Amount | null | undefined, currency: string, exponent: number): string {
  if (!amount) return '';
  try {
    const format = new Intl.NumberFormat(intl.locale, {
      style: 'currency',
      currency,
      minimumFractionDigits: exponent,
      maximumFractionDigits: exponent,
      numberingSystem: 'latn',
    });
    // Intl formats a decimal string exactly; the type definitions only name numbers.
    return format.format(amount.decimal as unknown as number);
  } catch {
    return `${amount.decimal} ${currency}`;
  }
}

// Marks that order text in both directions; a unit drawn on its own does not need them.
const BIDI_MARKS = /[\u200e\u200f\u061c]/g;

/**
 * A money amount split as the designs draw a figure: the number, and the currency as its unit, in
 * the order of the language (EGP 1,200.00 in English; the amount, then the pound, in Arabic). A figure
 * that writes its unit beside the amount takes these parts; money() would write the currency again.
 */
export function moneyParts(intl: IntlShape, amount: Amount | null | undefined, currency: string, exponent: number): { unit: string; amount: string; unitFirst: boolean } {
  if (!amount) return { unit: currency, amount: '', unitFirst: true };
  try {
    const format = new Intl.NumberFormat(intl.locale, {
      style: 'currency',
      currency,
      minimumFractionDigits: exponent,
      maximumFractionDigits: exponent,
      numberingSystem: 'latn',
    });
    // Intl formats a decimal string exactly; the type definitions only name numbers.
    const parts = format.formatToParts(amount.decimal as unknown as number);
    const unitAt = parts.findIndex((part) => part.type === 'currency');
    const numberAt = parts.findIndex((part) => part.type === 'integer');
    const unit = unitAt < 0 ? currency : (parts[unitAt]?.value ?? currency).replace(BIDI_MARKS, '').trim();
    const number = parts.filter((part) => part.type !== 'currency' && part.type !== 'literal').map((part) => part.value).join('');
    return { unit, amount: number, unitFirst: unitAt < 0 || unitAt < numberAt };
  } catch {
    return { unit: currency, amount: amount.decimal, unitFirst: true };
  }
}

/** A money figure with its currency as a unit, written once, in the order of the language. */
export function MoneyFigure({ amount, currency, exponent }: { amount: Amount | null | undefined; currency: string; exponent: number }) {
  const intl = useIntl();
  const parts = moneyParts(intl, amount, currency, exponent);
  const unit = <span className="c-stat__unit">{parts.unit}</span>;
  const number = <span className="u-num">{parts.amount}</span>;
  return parts.unitFirst ? (
    <>
      {unit}
      {number}
    </>
  ) : (
    <>
      {number}
      {unit}
    </>
  );
}

/**
 * A number written left to right inside text of either direction. A table cell keeps its own
 * display: `u-num` belongs on the number, never on the <td>.
 */
export function numeral(text: string | null | undefined): ReactNode {
  return text === null || text === undefined ? null : <span className="u-num">{text}</span>;
}

/** A percentage the API computed, with its sign. */
export function percent(intl: IntlShape, text: string | null | undefined): string | null {
  if (text === null || text === undefined) return null;
  const value = Number(text);
  if (!Number.isFinite(value)) return null;
  return intl.formatNumber(value / 100, { style: 'percent', maximumFractionDigits: 2, signDisplay: 'exceptZero' });
}

// --------------------------------------------------------------- Financial access --

/**
 * Revenue and spend need financial access (016-A). The interface cannot know a member's financial
 * flag before asking, so a refusal of a financial report is said in words and no amount is shown.
 */
export const financeRefused = (error: unknown): boolean => isApiError(error) && error.status === 403;

export function FinanceNotice() {
  return (
    <Notice tone="info">
      <FormattedMessage id="analyze.finance.refused" />
    </Notice>
  );
}

// ----------------------------------------------------------------- The page head --

interface AnalyzeHeadProps {
  title: ReactNode;
  lead: ReactNode;
  range: DayRange;
  compare: boolean;
  /** False where the page has no comparison, as for a content cohort. */
  comparable?: boolean;
  /** False where the view reads no days, as for the People tab: no range, comparison or notice of today. */
  ranged?: boolean;
  onRange: (range: DayRange) => void;
  onCompare: (compare: boolean) => void;
  csv?: { scope: ReportScope; family: CsvFamily; parameters: Record<string, string>; name: string } | null;
  /** The last day the page's source has published, when it ends the ranges (D-132). */
  published?: string | null;
  children?: ReactNode;
}

/** The head of an Analyze page: its title, the days it covers, the comparison and the CSV. */
export function AnalyzeHead({ title, lead, range, compare, comparable = true, ranged = true, onRange, onCompare, csv, published, children }: AnalyzeHeadProps) {
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const [saved, setSaved] = useState<ReportExport | null>(null);
  const download = useMutation({
    mutationFn: async () => {
      if (!csv) return;
      saveFile(await reportCsv(csv.scope, csv.family, csv.parameters), csv.name);
    },
    onMutate: () => setProblem(null),
    onError: (error) => setProblem(describeError(error)),
  });

  return (
    <>
      <div className="c-pagehead">
        <div>
          <PageHeading>{title}</PageHeading>
          <p className="c-pagehead__lead">{lead}</p>
        </div>
        <div className="l-cluster">
          {children}
          {/* A choice made before the source's last published day was known is drawn again with it. */}
          {ranged ? <RangeChoice key={published ?? ''} range={range} onChange={onRange} published={published} /> : null}
          {ranged && comparable ? (
            <label className="c-choice">
              <input className="c-switch" type="checkbox" checked={compare} onChange={(event) => onCompare(event.target.checked)} />
              <span>
                <FormattedMessage id="analyze.compare" />
              </span>
            </label>
          ) : null}
          {csv ? (
            <button type="button" className="c-btn c-btn--secondary" disabled={download.isPending} onClick={() => download.mutate()}>
              <Icon name="download" size="sm" />
              <FormattedMessage id="analyze.csv" />
            </button>
          ) : null}
          {/* The same report, kept for a few days and downloaded again from Reports (016-C). */}
          {csv && exportable(csv.family) ? <SaveExportButton choice={{ ...csv, family: csv.family }} onSaved={setSaved} /> : null}
        </div>
      </div>
      <ErrorNotice message={problem} />
      {saved && csv ? (
        <Notice
          tone="success"
          action={
            <Link
              to="/agencies/$agencyId/clients/$clientId/reports/exports/$exportId"
              params={{ agencyId: csv.scope.agencyId, clientId: csv.scope.clientId, exportId: saved.id }}
            >
              <FormattedMessage id="reports.save.view" />
            </Link>
          }
        >
          <FormattedMessage id="reports.save.saved" values={{ until: <Moment value={saved.expires_at} /> }} />
        </Notice>
      ) : null}
      {ranged && endsToday(range) ? (
        <Notice tone="info">
          <FormattedMessage id="analyze.range.todayNotice" />
        </Notice>
      ) : null}
    </>
  );
}

/** Hands a file to the person's browser to keep. */
export function saveFile(file: Blob, name: string): void {
  const address = URL.createObjectURL(file);
  const anchor = document.createElement('a');
  anchor.href = address;
  anchor.download = name;
  anchor.rel = 'noopener';
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(address);
}

type RangeOption = Preset | 'custom';

/**
 * The days of a page: a range that ends on the last complete day, or on the source's last
 * published day when it trails by its usual delay (D-132), or one of the person's own.
 */
export function RangeChoice({ range, onChange, published }: { range: DayRange; onChange: (range: DayRange) => void; published?: string | null }) {
  const intl = useIntl();
  const preset = presetOf(range, undefined, published);
  const [custom, setCustom] = useState(preset === null);
  const [draft, setDraft] = useState<DayRange>(range);
  const problem = rangeProblem(draft);
  const options = [...presets, 'custom' as const].map((value) => ({
    value,
    label: intl.formatMessage({ id: `analyze.range.${value}` }),
  }));
  const choose = (value: RangeOption) => {
    if (value === 'custom') {
      setDraft(range);
      setCustom(true);
      return;
    }
    setCustom(false);
    onChange(presetRange(value, undefined, published));
  };
  const days = intl.formatDateTimeRange(new Date(`${range.from}T00:00:00Z`), new Date(`${range.to}T00:00:00Z`), {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  });

  return (
    <div className="a-range l-cluster">
      <InlineSelect<RangeOption> label={intl.formatMessage({ id: 'analyze.range.label' })} value={custom ? 'custom' : (preset ?? 'custom')} onChange={choose} options={options} />
      <span className="u-secondary u-num">{days}</span>
      {custom ? (
        <form
          className="l-cluster"
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            if (problem === null) onChange(draft);
          }}
        >
          <label className="a-range__field">
            <span className="u-sr">
              <FormattedMessage id="analyze.range.from" />
            </span>
            <input
              className="c-input"
              type="date"
              value={draft.from}
              max={draft.to}
              onChange={(event) => setDraft((current) => ({ ...current, from: event.target.value }))}
              aria-invalid={problem !== null || undefined}
            />
          </label>
          <label className="a-range__field">
            <span className="u-sr">
              <FormattedMessage id="analyze.range.to" />
            </span>
            <input
              className="c-input"
              type="date"
              value={draft.to}
              min={draft.from}
              onChange={(event) => setDraft((current) => ({ ...current, to: event.target.value }))}
              aria-invalid={problem !== null || undefined}
            />
          </label>
          <button type="submit" className="c-btn c-btn--secondary c-btn--sm" disabled={problem !== null}>
            <FormattedMessage id="analyze.range.apply" />
          </button>
          {problem && isDate(draft.from) && isDate(draft.to) ? (
            <span className="c-field__error" role="status">
              <FormattedMessage id={`analyze.range.problem.${problem}`} values={{ days: daysIn(draft) }} />
            </span>
          ) : null}
        </form>
      ) : null}
    </div>
  );
}
