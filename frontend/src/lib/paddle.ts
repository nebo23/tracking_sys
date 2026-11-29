// Paddle.js, loaded from Paddle at run time on the Billing page only, after the API has named the
// environment and the public client token (D5 of the entry review of the remaining screens, D-111).
// No npm package is added; the content security policy of Spec 020 must allow this script.

export const PADDLE_SCRIPT = 'https://cdn.paddle.com/paddle/v2/paddle.js';

export interface PaddleEvent {
  name?: string;
}

/** The part of Paddle.js that Connect uses. */
export interface PaddleClient {
  Environment: { set(environment: 'sandbox'): void };
  Initialize(options: { token: string; eventCallback?: (event: PaddleEvent) => void }): void;
  Checkout: { open(options: { transactionId: string }): void };
}

declare global {
  interface Window {
    Paddle?: PaddleClient;
  }
}

/** How a window that Paddle opened ended: paid, or closed without paying. */
export type PaddleOutcome = 'completed' | 'closed';

let loading: Promise<PaddleClient> | null = null;
let listener: ((event: PaddleEvent) => void) | null = null;

function load(environment: 'sandbox' | 'live', token: string): Promise<PaddleClient> {
  if (!loading) {
    loading = new Promise<PaddleClient>((resolve, reject) => {
      const script = document.createElement('script');
      script.src = PADDLE_SCRIPT;
      script.async = true;
      script.onload = () => {
        const paddle = window.Paddle;
        if (!paddle) {
          loading = null;
          reject(new Error('Paddle.js did not start.'));
          return;
        }
        try {
          if (environment === 'sandbox') paddle.Environment.set('sandbox');
          paddle.Initialize({ token, eventCallback: (event) => listener?.(event) });
        } catch {
          // A refused token or environment ends the wait; the next attempt loads the script again.
          loading = null;
          script.remove();
          reject(new Error('Paddle.js did not start.'));
          return;
        }
        resolve(paddle);
      };
      script.onerror = () => {
        loading = null;
        script.remove();
        reject(new Error('Paddle.js could not be loaded.'));
      };
      document.head.append(script);
    });
  }
  return loading;
}

/**
 * Opens Paddle's own window for a transaction that the API created, a checkout or the change of a
 * payment method. `onOutcome` hears once whether the person paid or closed the window.
 */
export async function openPaddle(
  environment: 'sandbox' | 'live',
  token: string,
  transactionId: string,
  onOutcome: (outcome: PaddleOutcome) => void,
): Promise<void> {
  const paddle = await load(environment, token);
  let heard = false;
  listener = (event) => {
    if (heard) return;
    if (event.name === 'checkout.completed' || event.name === 'checkout.closed') {
      heard = true;
      onOutcome(event.name === 'checkout.completed' ? 'completed' : 'closed');
    }
  };
  paddle.Checkout.open({ transactionId });
}
