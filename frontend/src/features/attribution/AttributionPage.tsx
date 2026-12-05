import { useQuery } from '@tanstack/react-query';
import { getRouteApi } from '@tanstack/react-router';
import { Tab, TabList, TabPanel, Tabs } from 'react-aria-components';
import { FormattedMessage, useIntl } from 'react-intl';

import { modelVersionsQuery, roasReportQuery, type CsvFamily, type FunnelGroup, type SpendLevel } from '@/api/reports';
import { useClient } from '@/app/tenant';
import { QueryStates } from '@/components/ListStates';
import { usePageTitle } from '@/components/PageHeading';
import { cx } from '@/lib/cx';

import { attributionTabs, type AttributionGroupChoice, type AttributionSearch, type AttributionTab } from '../analyze/search';
import { AnalyzeHead, chosenConnection, financeRefused, reportScope, useSpendConnections } from '../analyze/shared';
import { ContentSaleTab } from './ContentSaleTab';
import { CreditTab } from './CreditTab';
import { FunnelTab } from './FunnelTab';
import { ModelChoice, orderedVersions } from './parts';
import { PeopleTab } from './PeopleTab';
import { RoasTab } from './RoasTab';

const route = getRouteApi('/workspace/agencies/$agencyId/clients/$clientId/attribution');

/**
 * Attribution (C08 to C10, D6 of the completion entry review): credit, funnel and return on ad
 * spend under one model of the client, each tab and choice kept in the address. Credit is an
 * allocation under that model, not proof of cause. Content to sale (021-A7) follows each content
 * reference to its posts and videos and to the verified net, without a comparison. People (C11)
 * lists the client's identified people, whose journeys are read without a model or days.
 */
export function AttributionPage() {
  usePageTitle('attribution.title');
  const intl = useIntl();
  const { agencyId, clientId } = useClient();
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const { range, scope } = reportScope(agencyId, clientId, search);
  const tab: AttributionTab = search.tab ?? 'credit';
  const people = tab === 'people';
  const group: AttributionGroupChoice = search.group ?? 'campaign';
  const funnelGroup: FunnelGroup = group === 'recipient' ? 'campaign' : group;
  const level: SpendLevel = search.level ?? 'campaign';
  const models = useQuery(modelVersionsQuery(agencyId, clientId));
  const versions = orderedVersions(models.data?.versions);
  const version = versions.find((item) => item.id === search.model) ?? versions[0];
  const spendConnections = useSpendConnections(agencyId, clientId);
  const spendConnection = chosenConnection(spendConnections.data, search.connection);
  const change = (next: Partial<AttributionSearch>) => void navigate({ search: (current) => ({ ...current, ...next }), replace: true });

  // The return tab reads its own report. Refused for want of financial access, the head offers
  // neither its CSV nor an export, which the API would refuse as well.
  const roas = useQuery({ ...roasReportQuery(scope, spendConnection?.id ?? '', level, version?.id), enabled: false });
  const roasRefused = roas.isError && financeRefused(roas.error);

  const modelParameter: Record<string, string> = version ? { model_version: version.id } : {};
  // Content to sale is a direct CSV only: the API keeps no export of it and schedules none.
  const csv: { family: CsvFamily; parameters: Record<string, string> } | null = people
    ? null
    : tab === 'credit'
      ? { family: 'attribution', parameters: { view: 'groups', group_by: group, ...modelParameter } }
      : tab === 'funnel'
        ? { family: 'funnel', parameters: { group_by: funnelGroup, ...modelParameter } }
        : tab === 'content'
          ? { family: 'content_funnel', parameters: modelParameter }
          : spendConnection && !roasRefused
            ? { family: 'roas', parameters: { connection_id: spendConnection.id, level, ...modelParameter } }
            : null;

  return (
    <>
      <AnalyzeHead
        title={<FormattedMessage id="attribution.title" />}
        lead={<FormattedMessage id="attribution.lead" />}
        range={range}
        compare={scope.compare}
        comparable={tab !== 'content'}
        ranged={!people}
        onRange={(next) => change({ from: next.from, to: next.to })}
        onCompare={(compare) => change({ compare: compare || undefined })}
        csv={csv && version ? { scope, ...csv, name: `${csv.family}-${range.from}-${range.to}.csv` } : null}
      />
      <Tabs selectedKey={tab} onSelectionChange={(key) => change({ tab: key === 'credit' ? undefined : (key as AttributionTab) })}>
        <TabList className="c-tabs" aria-label={intl.formatMessage({ id: 'attribution.tabs' })}>
          {attributionTabs.map((item) => (
            <Tab key={item} id={item} className={({ isSelected }) => cx('c-tab', isSelected && 'is-active')}>
              <FormattedMessage id={`attribution.tab.${item}`} />
            </Tab>
          ))}
        </TabList>
        <div className="l-stack a-tabpanels">
          {people ? null : (
            <>
              <QueryStates query={models} />
              {models.data && versions.length === 0 ? (
                <p className="u-secondary">
                  <FormattedMessage id="attribution.model.none" />
                </p>
              ) : null}
              <ModelChoice versions={versions} chosen={version} onChange={(id) => change({ model: id === versions[0]?.id ? undefined : id })} />
            </>
          )}
          <TabPanel id="credit" className="l-stack">
            <CreditTab scope={scope} version={version} group={group} onGroup={(next) => change({ group: next === 'campaign' ? undefined : next })} />
          </TabPanel>
          <TabPanel id="funnel" className="l-stack">
            <FunnelTab scope={scope} version={version} group={funnelGroup} onGroup={(next) => change({ group: next === 'campaign' ? undefined : next })} />
          </TabPanel>
          <TabPanel id="content" className="l-stack">
            <ContentSaleTab scope={scope} version={version} />
          </TabPanel>
          <TabPanel id="roas" className="l-stack">
            <RoasTab
              scope={scope}
              version={version}
              connection={search.connection}
              level={level}
              onChange={(next) => change({ ...(next.connection ? { connection: next.connection } : {}), ...(next.level ? { level: next.level === 'campaign' ? undefined : next.level } : {}) })}
            />
          </TabPanel>
          <TabPanel id="people" className="l-stack">
            <PeopleTab agencyId={agencyId} clientId={clientId} stage={search.stage} onStage={(stage) => change({ stage })} />
          </TabPanel>
        </div>
      </Tabs>
    </>
  );
}
