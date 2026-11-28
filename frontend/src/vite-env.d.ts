/// <reference types="vite/client" />

// The only settings the application reads. None is a secret: all are compiled into the bundle.
interface ImportMetaEnv {
  /** Origin of the API, for example http://127.0.0.1:8000. */
  readonly VITE_API_ORIGIN?: string;
  /** "true" shows the Google sign-in button. The API must have Google sign-in enabled as well. */
  readonly VITE_GOOGLE_SIGN_IN?: string;
  /** "true" shows Billing to Owners and Admins. The API must have billing enabled as well. */
  readonly VITE_BILLING?: string;
  /** "true" lists the stand-in providers when connecting an account. Development and journeys only. */
  readonly VITE_SYNTHETIC_PROVIDERS?: string;
  /** Origin of the short links without a custom domain, for example https://go.connect.example. Defaults to the API. */
  readonly VITE_SHORT_LINK_ORIGIN?: string;
  /** The address that "Contact us" on the sign-in page writes to. The line is hidden without it. */
  readonly VITE_SUPPORT_EMAIL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
