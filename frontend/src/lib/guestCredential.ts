const storageKey = 'coderag_guest_credential_v1';
let pending: Promise<string> | undefined;

interface Credential {
    token: string;
    expires_at: string;
}

async function loadOrIssue(origin: string): Promise<string> {
    const saved = localStorage.getItem(storageKey);
    if (saved) {
        try {
            const credential: Credential = JSON.parse(saved);
            if (typeof credential.token === 'string' && Date.parse(credential.expires_at) > Date.now() + 1000) {
                return credential.token;
            }
        } catch {
            localStorage.removeItem(storageKey);
        }
    }
    const response = await fetch(`${origin}/api/v1/guest/sessions`, {
        method: 'POST', cache: 'no-store', signal: AbortSignal.timeout(15000),
    });
    if (!response.ok) throw new Error(`Could not start guest session (HTTP ${response.status}).`);
    const credential: Credential = await response.json();
    if (!credential.token || !(Date.parse(credential.expires_at) > Date.now())) {
        throw new Error('Guest session response was invalid.');
    }
    localStorage.setItem(storageKey, JSON.stringify(credential));
    return credential.token;
}

export function getGuestCredential(origin: string): Promise<string> {
    if (!pending) {
        const issue = () => loadOrIssue(origin);
        const load = async (): Promise<string> =>
            navigator.locks ? await navigator.locks.request(storageKey, issue) : await issue();
        pending = load().finally(() => { pending = undefined; });
    }
    return pending;
}

export function discardGuestCredential() {
    localStorage.removeItem(storageKey);
}
