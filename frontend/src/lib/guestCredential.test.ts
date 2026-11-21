import { afterEach, expect, it, vi } from 'vitest';
import { getGuestCredential } from './guestCredential';

afterEach(() => {
    localStorage.clear();
    vi.unstubAllGlobals();
});

it('uses one server-issued credential for concurrent guest requests', async () => {
    localStorage.setItem('coderag_guest_id', 'legacy-local-id');
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({
        token: 'server-token', expires_at: new Date(Date.now() + 600000).toISOString(),
    }), {status: 201}));
    vi.stubGlobal('fetch', fetcher);
    expect(await Promise.all([getGuestCredential(''), getGuestCredential('')])).toEqual(['server-token', 'server-token']);
    expect(await getGuestCredential('')).toBe('server-token');
    expect(fetcher).toHaveBeenCalledTimes(1);
});
