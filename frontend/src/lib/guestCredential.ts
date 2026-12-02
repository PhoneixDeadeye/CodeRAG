const storageKey = 'coderag_guest_credential_v1';
let pending: Promise<string> | undefined;

interface Credential {
    token: string;
    expires_at: string;
}

export class GuestCredentialError extends Error {
    constructor(message: string) {
        super(message);
        this.name = 'GuestCredentialError';
    }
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
    if (!response.ok) {
        const message = response.status === 429
            ? 'Too many guest sessions were requested from this network. Wait a moment, then retry.'
            : `Could not start a guest session (HTTP ${response.status}).`;
        throw new GuestCredentialError(message);
    }
    const credential: Credential = await response.json();
    if (!credential.token || !(Date.parse(credential.expires_at) > Date.now())) {
        throw new GuestCredentialError('The guest session response was invalid. Refresh the page or retry.');
    }
    localStorage.setItem(storageKey, JSON.stringify(credential));
    return credential.token;
}

export function getGuestCredential(origin: string): Promise<string> {
    if (!pending) {
        const issue = () => loadOrIssue(origin);
        const load = async (): Promise<string> => {
            try {
                return navigator.locks
                    ? await navigator.locks.request(storageKey, issue)
                    : await issue();
            } catch (error) {
                if (error instanceof GuestCredentialError) throw error;
                throw new GuestCredentialError(
                    'Could not connect to the guest session service. Check your connection and retry.'
                );
            }
        };
        pending = load().finally(() => { pending = undefined; });
    }
    return pending;
}

export function discardGuestCredential() {
    localStorage.removeItem(storageKey);
}
