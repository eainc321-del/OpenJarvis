import { beforeEach, describe, expect, it, vi } from 'vitest';

const calls: { url: string; method: string; body: unknown }[] = [];

vi.mock('../../lib/api', () => ({
  apiFetch: vi.fn(async (url: string, init: RequestInit = {}) => {
    calls.push({ url, method: init.method ?? 'GET', body: init.body ? JSON.parse(String(init.body)) : undefined });
    if (url === '/auth/me') return new Response(JSON.stringify({ detail: 'Sign in first.' }), { status: 401 });
    if (url === '/auth/config') return new Response(JSON.stringify({ hosted: true, provider: 'Google' }), { status: 200 });
    return new Response(JSON.stringify({ ok: true }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }),
}));

import { authApi, loginUrl, useHosted } from '../hosted/session';
import { modulesApi, workforceApi } from '../modules/api';
import { auditText, grantable } from './SharingPage';
import { entryText, money, stateLabel } from './WorkforcePage';

describe('Workforce page', () => {
  beforeEach(() => {
    calls.length = 0;
  });

  it('describes an agent in plain words', () => {
    expect(stateLabel('working').text).toBe('Working');
    expect(stateLabel('needs_setup').text).toBe('Needs connecting');
    expect(stateLabel('off').text).toBe('Off');
    expect(money(0)).toBe('$0');
    expect(money(0.004)).toBe('<$0.01');
    expect(money(1.5)).toBe('$1.50');
    expect(entryText({ at: 0, agent: 'store', kind: 'tool', tool: 'store_overview', ok: true, via: 'delegated' })).toBe(
      'Used store_overview (on a task)',
    );
    expect(entryText({ at: 0, agent: 'store', kind: 'tool', tool: 'store_overview', ok: false, error: 'offline' })).toBe(
      'Tried store_overview · offline',
    );
    expect(entryText({ at: 0, agent: 'store', kind: 'task', task: 'Late orders?', ok: true, cost: 0.02 })).toBe(
      'Did a task: “Late orders?” · $0.02',
    );
  });

  it('talks to the workforce endpoints', async () => {
    await workforceApi.get();
    await workforceApi.update('store', { name: 'Sam', monthly_usd: 5 });
    await workforceApi.task('store', 'Which orders are late?');
    await workforceApi.templates();
    await modulesApi.createWorkspace('Boxes', 'containers');
    await modulesApi.createWorkspace('Plain');
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'GET /v1/personal/workforce',
      'PUT /v1/personal/workforce/store',
      'POST /v1/personal/workforce/store/task',
      'GET /v1/personal/workspace-templates',
      'POST /v1/personal/workspaces',
      'POST /v1/personal/workspaces',
    ]);
    expect(calls[2].body).toEqual({ task: 'Which orders are late?' });
    expect(calls[4].body).toEqual({ name: 'Boxes', template: 'containers' });
    expect(calls[5].body).toEqual({ name: 'Plain' });
  });
});

describe('Sharing', () => {
  beforeEach(() => {
    calls.length = 0;
  });

  it('only offers the roles a person may hand out', () => {
    expect(grantable({ can_manage: false, can_add_admins: false })).toEqual([]);
    expect(grantable({ can_manage: true, can_add_admins: false })).toEqual(['operator', 'viewer', 'auditor']);
    expect(grantable({ can_manage: true, can_add_admins: true })).toEqual(['admin', 'operator', 'viewer', 'auditor']);
  });

  it('writes audit lines and safe sign-in links', () => {
    expect(auditText({ at: 0, email: 'a@example.com', event: 'signed in' })).toBe('a@example.com signed in');
    expect(auditText({ at: 0, email: 'a@example.com', method: 'PUT', path: '/v1/personal/modules/ops', status: 403 })).toBe(
      'a@example.com was refused PUT /modules/ops',
    );
    expect(loginUrl('/store')).toBe('/auth/login?next=%2Fstore');
    expect(loginUrl('//evil.example.com')).toBe('/auth/login?next=%2F');
  });

  it('shows the sign-in screen on a hosted install until signed in', async () => {
    await useHosted.getState().load();
    expect(useHosted.getState().phase).toBe('signed-out');
    expect(useHosted.getState().provider).toBe('Google');
    await authApi.setMember('shop', 'u@example.com', 'viewer');
    expect(calls[calls.length - 1]).toEqual({ url: '/auth/members/shop', method: 'PUT', body: { email: 'u@example.com', role: 'viewer' } });
  });
});

import { shownInHosted } from '../shell/nav';

describe('Hosted menu', () => {
  it('never shows health, and hides owner pages from members', () => {
    expect(shownInHosted('/my-health', true)).toBe(false);
    expect(shownInHosted('/costs', false)).toBe(false);
    expect(shownInHosted('/costs', true)).toBe(true);
    expect(shownInHosted('/store', false)).toBe(true);
    expect(shownInHosted('/sharing', false)).toBe(true);
  });
});
