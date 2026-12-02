import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import SettingsPage from './SettingsPage';

const { getMock, patchMock, postMock, deleteMock, isAxiosErrorMock } = vi.hoisted(() => ({
    getMock: vi.fn(),
    patchMock: vi.fn(),
    postMock: vi.fn(),
    deleteMock: vi.fn(),
    isAxiosErrorMock: vi.fn((error: unknown) => Boolean((error as { isAxiosError?: boolean })?.isAxiosError)),
}));

vi.mock('axios', () => ({
    default: {
        get: getMock,
        patch: patchMock,
        post: postMock,
        delete: deleteMock,
        isAxiosError: isAxiosErrorMock,
    },
}));

const profile = {
    id: 'user-1',
    email: 'person@example.com',
    organization_role: 'member',
    avatar_url: null,
    preferred_llm_provider: 'gemini',
    github_id: null,
    created_at: '2026-01-02T03:04:05Z',
};

function responseFor(url: string) {
    if (url.endsWith('/settings/profile')) return { data: profile };
    if (url.endsWith('/settings/api-keys')) return { data: [] };
    if (url.endsWith('/auth/github/status')) return { data: { connected: false, github_username: null } };
    return { data: {} };
}

function chooseSection(name: RegExp) {
    fireEvent.click(within(screen.getByRole('group', { name: 'Settings sections' })).getByRole('button', { name }));
}

describe('SettingsPage', () => {
    beforeEach(() => {
        vi.resetAllMocks();
        localStorage.setItem('token', 'access-token');
        getMock.mockImplementation((url: string) => Promise.resolve(responseFor(url)));
        patchMock.mockResolvedValue({ data: {} });
        postMock.mockResolvedValue({ data: {} });
        deleteMock.mockResolvedValue({ data: {} });
        isAxiosErrorMock.mockImplementation((error: unknown) => Boolean((error as { isAxiosError?: boolean })?.isAxiosError));
    });

    afterEach(() => {
        vi.unstubAllGlobals();
        vi.restoreAllMocks();
        localStorage.clear();
    });

    it('loads the account profile and requests integrations with the bearer token', async () => {
        render(<SettingsPage />);
        expect(await screen.findByDisplayValue('person@example.com')).toBeDisabled();
        expect(screen.getByLabelText('Role')).toHaveValue('member');
        expect(screen.getByRole('button', { name: /Profile/ })).toHaveAttribute('aria-pressed', 'true');

        expect(getMock).toHaveBeenCalledTimes(3);
        for (const call of getMock.mock.calls) {
            expect(call[1]).toEqual({ headers: { Authorization: 'Bearer access-token' } });
        }
    });

    it('updates the preferred LLM provider and reports API errors safely', async () => {
        render(<SettingsPage />);
        chooseSection(/Preferences/);
        fireEvent.click(screen.getByRole('button', { name: /Anthropic/ }));
        expect(await screen.findByRole('status')).toHaveTextContent('LLM provider set to anthropic');
        expect(patchMock).toHaveBeenCalledWith(
            expect.stringMatching('/settings/preferences'),
            { preferred_llm_provider: 'anthropic' },
            { headers: { Authorization: 'Bearer access-token' } },
        );

        patchMock.mockRejectedValueOnce(new Error('provider change failed'));
        fireEvent.click(screen.getByRole('button', { name: /OpenAI/ }));
        expect(await screen.findByRole('status')).toHaveTextContent('provider change failed');
    });

    it('trims an API key name, displays the one-time secret, and handles clipboard failures', async () => {
        postMock.mockResolvedValueOnce({ data: { key: 'crg_live_once' } });
        render(<SettingsPage />);
        chooseSection(/API Keys/);
        expect(screen.getByText('No API keys created yet.')).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: /Create/ }));
        expect(postMock).not.toHaveBeenCalled();

        fireEvent.change(screen.getByRole('textbox', { name: 'API key name' }), { target: { value: '  deploy  ' } });
        fireEvent.click(screen.getByRole('button', { name: /Create/ }));
        expect(await screen.findByText('crg_live_once')).toBeInTheDocument();
        expect(postMock).toHaveBeenCalledWith(
            expect.stringMatching('/settings/api-keys'),
            { name: 'deploy', expires_in_days: 90 },
            { headers: { Authorization: 'Bearer access-token' } },
        );

        const clipboardWrite = vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValueOnce(new Error('clipboard blocked'));
        fireEvent.click(screen.getByRole('button', { name: /Copy/ }));
        expect(clipboardWrite).toHaveBeenCalledWith('crg_live_once');
        expect(await screen.findByRole('status')).toHaveTextContent('Unable to copy the key. Select and copy it manually.');
    });

    it('requires confirmation before revoking a key and updates its revoked state', async () => {
        getMock.mockImplementation((url: string) => {
            if (url.endsWith('/settings/api-keys')) {
                return Promise.resolve({ data: [{ id: 'key-1', name: 'deploy', key_preview: 'crg_…1234', is_revoked: false }] });
            }
            return Promise.resolve(responseFor(url));
        });
        const confirmMock = vi.fn().mockReturnValue(false);
        vi.stubGlobal('confirm', confirmMock);
        render(<SettingsPage />);
        chooseSection(/API Keys/);

        fireEvent.click(await screen.findByRole('button', { name: 'Revoke' }));
        expect(deleteMock).not.toHaveBeenCalled();
        confirmMock.mockReturnValue(true);
        fireEvent.click(screen.getByRole('button', { name: 'Revoke' }));
        expect(await screen.findByText('REVOKED')).toBeInTheDocument();
        expect(deleteMock).toHaveBeenCalledWith(
            expect.stringMatching('/settings/api-keys/key-1'),
            { headers: { Authorization: 'Bearer access-token' } },
        );
    });

    it('handles unavailable GitHub connect and disconnect operations', async () => {
        const first = render(<SettingsPage />);
        chooseSection(/GitHub/);
        postMock.mockRejectedValueOnce(new Error('OAuth unavailable'));
        fireEvent.click(screen.getByRole('button', { name: /Connect GitHub Account/ }));
        expect(await screen.findByRole('status')).toHaveTextContent('OAuth unavailable');
        first.unmount();

        getMock.mockImplementation((url: string) => {
            if (url.endsWith('/auth/github/status')) return Promise.resolve({ data: { connected: true, github_username: 'coderag-user' } });
            return Promise.resolve(responseFor(url));
        });
        const confirmMock = vi.fn().mockReturnValue(true);
        vi.stubGlobal('confirm', confirmMock);
        const second = render(<SettingsPage />);
        chooseSection(/GitHub/);
        expect(await screen.findByText('@coderag-user')).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: 'Disconnect' }));
        expect(await screen.findByRole('button', { name: /Connect GitHub Account/ })).toBeInTheDocument();
        expect(deleteMock).toHaveBeenCalledWith(
            expect.stringMatching('/auth/github/disconnect'),
            { headers: { Authorization: 'Bearer access-token' } },
        );
        second.unmount();
    });
});
