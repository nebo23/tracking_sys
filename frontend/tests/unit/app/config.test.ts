import { afterEach, describe, expect, it, vi } from 'vitest';

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

const supportEmailWith = async (value: string) => {
  vi.resetModules();
  vi.stubEnv('VITE_SUPPORT_EMAIL', value);
  return (await import('@/app/config')).supportEmail;
};

describe('the support address of the sign-in page (D-109)', () => {
  it('is empty without the setting, so the line is not shown', async () => {
    expect(await supportEmailWith('')).toBe('');
  });

  it('keeps an email address and refuses anything else', async () => {
    expect(await supportEmailWith(' help@connect.example ')).toBe('help@connect.example');
    expect(await supportEmailWith('javascript:alert(1)')).toBe('');
    expect(await supportEmailWith('two words@connect.example')).toBe('');
  });
});
