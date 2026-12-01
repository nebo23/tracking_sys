import { useMutation, useQuery } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';

import { connect, connectionProvidersQuery, type ConnectInput } from '@/api/connections';
import { describeError, type ErrorMessage } from '@/api/errors';
import { Badge } from '@/components/Badge';
import { Checkbox } from '@/components/Choice';
import { Field, FieldError } from '@/components/Field';
import { FormDialog } from '@/components/FormDialog';
import { ErrorNotice, Notice } from '@/components/Notice';
import { Skeleton } from '@/components/Skeleton';
import type { MessageId } from '@/i18n';
import { focusFirstInvalid } from '@/lib/focusFirstInvalid';

import { connectionErrors } from './errors';
import { leaveForProvider } from './leaveForProvider';
import { ProviderMark } from './ProviderMark';
import type { ConnectionPlace } from './pendingConnection';
import { accountOffers, bookingsOffers, crmOffers, datasetOffers, formsOffers, isBookings, isCrm, isForms, isReader, isStore, readerOffers, type Offer } from './providers';

interface ConnectDialogProps {
  agencyId: string;
  clientId: string;
  clientName: string;
  onClose: () => void;
  /** The page the return from the provider leads back to, and what it offers: the accounts of a client, or the datasets of its conversions. */
  place?: ConnectionPlace;
  /**
   * What is offered: on the Connections page the accounts Connect reads or the readers of public
   * profiles (021-IG-P); on the Integrations page the datasets of its conversions or, with
   * "forms", the form tools of its Forms tab (021-A3.2), or with "bookings" the booking tools of
   * its Bookings tab (021-A4.1), or with "crm" the CRM accounts of that tab's HighLevel card
   * (021-A4.2).
   */
  offering?: 'accounts' | 'readers' | 'forms' | 'bookings' | 'crm';
}

/** Why an offer cannot be chosen now, in one sentence (021-H1). */
function unavailable(offer: Offer): MessageId | null {
  switch (offer.item.availability) {
    case 'plan_limit_reached':
      return 'connections.availability.plan';
    case 'not_enabled':
      return offer.item.reason === 'rules_not_current' ? 'connections.availability.reason.rules_not_current' : 'connections.availability.reason.switched_off';
    default:
      return null;
  }
}

function AvailabilityBadge({ offer }: { offer: Offer }) {
  switch (offer.item.availability) {
    case 'test_accounts_only':
      return (
        <Badge tone="info" icon="info">
          <FormattedMessage id="connections.availability.test_accounts_only" />
        </Badge>
      );
    case 'plan_limit_reached':
      return (
        <Badge tone="warning" icon="triangle-alert">
          <FormattedMessage id="connections.availability.plan_limit_reached" />
        </Badge>
      );
    case 'not_enabled':
      return (
        <Badge tone="plain">
          <FormattedMessage id="connections.availability.not_enabled" />
        </Badge>
      );
    default:
      return null;
  }
}

/**
 * Chooses the account to connect from the API's provider catalog and asks for what its provider
 * needs before the person is sent there: the number of an ad account, a store's address, or the
 * account holder's approval of the agency and the client's members as their agents. A provider
 * that cannot be connected now is shown with the reason instead of a button that fails, and the
 * account types a provider accepts are stated before the person leaves. It is drawn only while
 * open.
 */
export function ConnectDialog({ agencyId, clientId, clientName, onClose, place = 'connections', offering = 'accounts' }: ConnectDialogProps) {
  const intl = useIntl();
  const catalog = useQuery(connectionProvidersQuery(agencyId, clientId));
  const readers = offering === 'readers' && place === 'connections';
  const forms = offering === 'forms' && place === 'integrations';
  const bookings = offering === 'bookings' && place === 'integrations';
  const crm = offering === 'crm' && place === 'integrations';
  const offerable = forms ? formsOffers : bookings ? bookingsOffers : crm ? crmOffers : place === 'integrations' ? datasetOffers : readers ? readerOffers : accountOffers;
  const offers = catalog.data ? offerable(catalog.data) : [];
  const [chosen, setChosen] = useState<string | null>(null);
  const [account, setAccount] = useState('');
  const [approved, setApproved] = useState(false);
  const [errors, setErrors] = useState<{ account?: MessageId | null; approval?: MessageId | null }>({});
  const [problem, setProblem] = useState<ErrorMessage | null>(null);
  const accountRef = useRef<HTMLInputElement>(null);
  const approvalRef = useRef<HTMLInputElement>(null);
  const provider = offers.find((offer) => offer.id === chosen && offer.connectable) ?? offers.find((offer) => offer.connectable);
  const nameOf = (offer: Offer) => (offer.name ? intl.formatMessage({ id: offer.name }) : offer.id);

  const request = useMutation({
    mutationFn: (input: ConnectInput) => connect(agencyId, clientId, input),
    onSuccess: ({ authorization_url: address }, input) =>
      setProblem(
        leaveForProvider(address, {
          agencyId,
          clientId,
          ...(place === 'integrations' ? { place } : {}),
          ...(isStore(input.provider) ? { store: true as const } : {}),
          ...(isReader(input.provider) ? { reader: true as const } : {}),
          ...(isForms(input.provider) ? { forms: true as const } : {}),
          ...(isBookings(input.provider) ? { bookings: true as const } : {}),
          ...(isCrm(input.provider) ? { crm: true as const } : {}),
        }),
      ),
    onError: (failure) => setProblem(describeError(failure, connectionErrors)),
  });

  const choose = (next: Offer) => {
    setChosen(next.id);
    setErrors({});
    setProblem(null);
  };

  const submit = () => {
    if (!provider) return;
    // A store's address is a host name, which Shopify writes in lowercase; its field also takes a
    // full address and the admin address (D-124).
    const field = provider.account;
    const number = field?.normalize ? field.normalize(account) : field?.text ? account.trim().toLowerCase() : account.trim();
    const found = {
      account: provider.account && !provider.account.pattern.test(number) ? provider.account.error : null,
      approval: provider.approval !== null && !approved ? ('connections.connect.approvalError' as const) : null,
    };
    setErrors(found);
    setProblem(null);
    if (focusFirstInvalid([found.account, accountRef], [found.approval, approvalRef])) return;
    request.mutate({
      provider: provider.id,
      ...(provider.account ? { account: number } : {}),
      ...(provider.approval !== null ? { agent_approval: { approved: true, disclosure: provider.approval } } : {}),
    });
  };

  const professional = provider?.item.requirements.account_types.length ? provider.item.requirements.account_types : null;

  return (
    <FormDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={<FormattedMessage id={readers ? 'connections.connect.titleReader' : 'connections.connect.title'} />}
      submitLabel={<FormattedMessage id="connections.connect.submit" />}
      busy={request.isPending}
      onSubmit={submit}
      wide
    >
      <p className="u-secondary">
        {/* A dataset receives what Connect sends; it is not read. */}
        <FormattedMessage
          id={forms || bookings || crm ? 'connections.connect.leadTool' : place === 'integrations' ? 'connections.connect.leadDataset' : readers ? 'connections.connect.leadReader' : 'connections.connect.lead'}
          values={{ client: clientName }}
        />
      </p>
      <ErrorNotice message={problem} />
      {catalog.isError ? (
        <Notice tone="danger">
          <FormattedMessage id="connections.connect.catalogFailed" />
        </Notice>
      ) : null}
      {catalog.isPending ? <Skeleton lines={3} /> : null}
      {catalog.data && !provider ? (
        <Notice tone="warning">
          <FormattedMessage id="connections.connect.none" />
        </Notice>
      ) : null}
      {offers.length > 0 ? (
        <fieldset className="a-fieldset">
          <legend className="c-field__label">
            <FormattedMessage id="connections.connect.provider" />
          </legend>
          <div className="l-stack l-stack--tight">
            {offers.map((option) => {
              const reason = unavailable(option);
              return (
                <label key={option.id} className="c-choice a-choice--card" aria-disabled={option.connectable ? undefined : true}>
                  <input
                    className="c-radio"
                    type="radio"
                    name="connect-provider"
                    value={option.id}
                    checked={option.id === provider?.id}
                    disabled={!option.connectable}
                    aria-describedby={reason ? `connect-reason-${option.id}` : undefined}
                    onChange={() => choose(option)}
                  />
                  <ProviderMark provider={option.id} />
                  <span className="u-strong">{nameOf(option)}</span>
                  {option.synthetic ? (
                    <Badge>
                      <FormattedMessage id="provider.synthetic.badge" />
                    </Badge>
                  ) : null}
                  <AvailabilityBadge offer={option} />
                  <span className="u-secondary a-choice__more">
                    {reason ? (
                      <span id={`connect-reason-${option.id}`}>
                        <FormattedMessage id={reason} />
                      </span>
                    ) : option.reads ? (
                      <FormattedMessage id={option.reads} />
                    ) : null}
                  </span>
                </label>
              );
            })}
          </div>
        </fieldset>
      ) : null}

      {provider && professional ? (
        <p className="u-secondary">
          <FormattedMessage id="connections.connect.accountTypes" values={{ provider: nameOf(provider) }} />
        </p>
      ) : null}
      {provider?.item.availability === 'test_accounts_only' ? (
        <Notice tone="info" quiet>
          <FormattedMessage id="connections.connect.testAccounts" values={{ provider: nameOf(provider) }} />
        </Notice>
      ) : null}

      {provider?.account ? (
        <Field
          id="connect-account"
          ref={accountRef}
          size="md"
          label={<FormattedMessage id={provider.account.label} />}
          hint={<FormattedMessage id={provider.account.hint} />}
          inputMode={provider.account.text ? 'url' : 'numeric'}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          dir="ltr"
          maxLength={provider.account.typedMaxLength ?? provider.account.maxLength ?? 32}
          required
          value={account}
          onChange={setAccount}
          error={errors.account}
        />
      ) : null}

      {provider && provider.approval !== null ? (
        <div className="c-field">
          <Checkbox
            id="connect-approval"
            checked={approved}
            onChange={setApproved}
            describedBy={errors.approval ? 'connect-approval-error' : undefined}
            inputRef={approvalRef}
            invalid={Boolean(errors.approval)}
          >
            <FormattedMessage id="connections.connect.approval" values={{ client: clientName }} />
          </Checkbox>
          <FieldError id="connect-approval-error" error={errors.approval} />
        </div>
      ) : null}
    </FormDialog>
  );
}
