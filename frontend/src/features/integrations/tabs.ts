/** The tabs of the page, in order. Payments and forms are configured by owners and admins only. */
export const integrationTabs = ['payments', 'bookings', 'forms', 'whatsapp', 'manychat', 'conversions'] as const;
export type IntegrationTabId = (typeof integrationTabs)[number];
