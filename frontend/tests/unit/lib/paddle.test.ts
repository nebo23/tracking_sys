import { afterEach, describe, expect, it, vi } from 'vitest';

import { openPaddle, type PaddleClient } from '@/lib/paddle';

// Paddle.js is a script from Paddle (D5 of the entry review of the remaining screens). This test
// stands in for its loading: each script element reports that it loaded, with a Paddle of the test's own.

afterEach(() => {
  vi.restoreAllMocks();
  delete window.Paddle;
});

describe('Paddle.js', () => {
  it('ends the wait with an error when it refuses to start, and loads it again next time (review of PR 24)', async () => {
    const open = vi.fn();
    const paddles: Array<Partial<PaddleClient>> = [
      {
        Environment: { set: () => undefined },
        Initialize: () => {
          throw new Error('invalid token');
        },
        Checkout: { open: () => undefined },
      },
      { Environment: { set: () => undefined }, Initialize: () => undefined, Checkout: { open } },
    ];
    const append = vi.spyOn(document.head, 'append').mockImplementation((...nodes) => {
      const script = nodes[0] as HTMLScriptElement;
      window.Paddle = paddles.shift() as PaddleClient;
      queueMicrotask(() => script.onload?.(new Event('load')));
    });
    await expect(openPaddle('sandbox', 'test_x', 'txn_1', () => undefined)).rejects.toThrow('Paddle.js did not start.');
    await openPaddle('sandbox', 'test_x', 'txn_2', () => undefined);
    expect(open).toHaveBeenCalledWith({ transactionId: 'txn_2' });
    expect(append).toHaveBeenCalledTimes(2);
  });
});
