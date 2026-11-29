import { screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeApi, signedOut } from '../support/api';
import { forgetEverything, openApp } from '../support/app';

// A build with a support address (VITE_SUPPORT_EMAIL).
vi.mock('@/app/config', async (original) => ({ ...(await original<typeof import('@/app/config')>()), supportEmail: 'help@connect.example' }));

afterEach(forgetEverything);

describe('the sign-in screen of a build with a support address', () => {
  it('offers to write to it under the form (D-109)', async () => {
    fakeApi(signedOut());
    openApp('/sign-in');
    const contact = await screen.findByRole('link', { name: 'Contact us' });
    expect(contact).toHaveAttribute('href', 'mailto:help@connect.example');
    expect(contact.closest('p')).toHaveTextContent('Trouble signing in? Contact us');
    expect(contact.closest('p')).toHaveClass('l-auth__foot');
  });
});
