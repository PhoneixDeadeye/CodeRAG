import { afterEach, expect, it, vi } from 'vitest';
import { getGuestCredential, GuestCredentialError } from './guestCredential';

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

it('reports a useful retry message when guest issuance is rate limited', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: 'rate limit internals' }), { status: 429 }),
    ));

    const request = getGuestCredential('');
    await expect(request).rejects.toBeInstanceOf(GuestCredentialError);
    await expect(request).rejects.toMatchObject({
        message: expect.stringMatching(/wait a moment, then retry/i),
    });
    expect(localStorage.getItem('coderag_guest_credential_v1')).toBeNull();
});

it('hides network exception details behind a safe guest session message', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('private network detail')));

    const request = getGuestCredential('');
    await expect(request).rejects.toBeInstanceOf(GuestCredentialError);
    await expect(request).rejects.toMatchObject({
        message: expect.stringMatching(/check your connection and retry/i),
    });
    await expect(request).rejects.not.toHaveProperty('message', 'private network detail');
    expect(fetch).toHaveBeenCalledTimes(1);
});
