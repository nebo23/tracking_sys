// Build-time settings. See .env.example; nothing here is secret.
export const apiOrigin = (import.meta.env.VITE_API_ORIGIN ?? 'http://127.0.0.1:8000').replace(/\/+$/, '');
export const googleSignInEnabled = import.meta.env.VITE_GOOGLE_SIGN_IN === 'true';
// The API's billing (017-C) is switched on: the Billing page and the hold notice are shown (D-111).
export const billingEnabled = import.meta.env.VITE_BILLING === 'true';
// Development and the browser journeys only: lists the stand-in providers, which contact nobody.
export const syntheticProvidersEnabled = import.meta.env.VITE_SYNTHETIC_PROVIDERS === 'true';
// The origin of the short links that are not on a custom domain: a platform host of the API
// (its link_platform_hosts setting). No operation names it, so the build does; by default the API.
export const shortLinkOrigin = (import.meta.env.VITE_SHORT_LINK_ORIGIN ?? apiOrigin).replace(/\/+$/, '');
// The address that "Contact us" on the sign-in page writes to (D-109); without one the line is not shown.
const support = (import.meta.env.VITE_SUPPORT_EMAIL ?? '').trim();
export const supportEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(support) ? support : '';
