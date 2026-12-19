import { beforeEach, describe, expect, it, vi } from 'vitest';

const calls: { url: string; method: string; body: unknown }[] = [];

vi.mock('../../lib/api', () => ({
  apiFetch: vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, method: init.method ?? 'GET', body: init.body ? JSON.parse(String(init.body)) : undefined });
    return new Response(JSON.stringify({ ok: true }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }),
}));

import { backgroundApi, modulesApi } from '../modules/api';
import { ago, everyLabel } from './BackgroundPage';

describe('Background page', () => {
  beforeEach(() => {
    calls.length = 0;
  });

  it('says how often a check runs', () => {
    expect(everyLabel(5)).toBe('5 min');
    expect(everyLabel(60)).toBe('1 h');
    expect(everyLabel(360)).toBe('6 h');
    expect(everyLabel(1440)).toBe('day');
  });

  it('says when something last happened', () => {
    const now = Date.now() / 1000;
    expect(ago(null)).toBe('never');
    expect(ago(now - 10)).toBe('just now');
    expect(ago(now - 300)).toBe('5 min ago');
    expect(ago(now - 7200)).toBe('2 h ago');
  });

  it('talks to the background endpoints', async () => {
    await backgroundApi.job('store', { every: 30 });
    await backgroundApi.runJob('store');
    await backgroundApi.push({ enabled: true });
    await backgroundApi.link('https://worker.example', 'c'.repeat(43));
    await backgroundApi.choose({ shop: ['store'] }, false);
    await backgroundApi.unlink();
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'PUT /v1/personal/background/jobs/store',
      'POST /v1/personal/background/jobs/store/run',
      'PUT /v1/personal/background/push',
      'PUT /v1/personal/background/worker',
      'PUT /v1/personal/background/worker/choose',
      'DELETE /v1/personal/background/worker',
    ]);
    expect(calls[0].body).toEqual({ every: 30 });
    expect(calls[4].body).toEqual({ chosen: { shop: ['store'] }, health_ok: false });
  });

  it('tells the server whether the window is in view when asking for pop-ups', async () => {
    await modulesApi.alerts(true, false);
    expect(calls[0].url).toBe('/v1/personal/alerts?only_new=true&visible=false');
  });
});
