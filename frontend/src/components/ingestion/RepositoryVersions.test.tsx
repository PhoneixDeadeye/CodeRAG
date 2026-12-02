import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { RepositoryVersions } from './RepositoryVersions';
import type { Repository } from '../../lib/api';

const addToast = vi.fn();

vi.mock('../../contexts/AuthContext', () => ({
    useAuth: () => ({ isAuthenticated: true }),
}));

vi.mock('../toastContext', () => ({
    useToast: () => ({ addToast }),
}));

const makeRepository = (overrides: Partial<Repository> = {}): Repository => ({
    id: 'repo-version-1',
    url: 'https://github.com/example/project',
    name: 'project',
    source_revision: 'a'.repeat(40),
    chunk_count: 12,
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-02T10:00:00Z',
    status: 'ready',
    ...overrides,
});

describe('RepositoryVersions', () => {
    it('links only a validated GitHub repository and full commit revision', () => {
        const onManage = vi.fn().mockResolvedValue(undefined);
        const { rerender } = render(
            <RepositoryVersions repositories={[makeRepository()]} onManage={onManage} />,
        );

        expect(screen.getByRole('link', { name: `commit ${'a'.repeat(12)}` }))
            .toHaveAttribute('href', `https://github.com/example/project/commit/${'a'.repeat(40)}`);

        rerender(
            <RepositoryVersions
                repositories={[makeRepository({ url: 'https://github.com.evil.test/example/project' })]}
                onManage={onManage}
            />,
        );
        expect(screen.queryByRole('link')).not.toBeInTheDocument();

        rerender(
            <RepositoryVersions
                repositories={[makeRepository({ source_revision: 'not-a-commit' })]}
                onManage={onManage}
            />,
        );
        expect(screen.queryByRole('link')).not.toBeInTheDocument();
    });

    it('requires explicit confirmation before permanent deletion', async () => {
        const onManage = vi.fn().mockResolvedValue(undefined);
        addToast.mockClear();
        render(<RepositoryVersions repositories={[makeRepository()]} onManage={onManage} />);

        fireEvent.click(screen.getByRole('button', { name: 'Delete' }));
        expect(onManage).not.toHaveBeenCalled();
        fireEvent.click(screen.getByRole('button', { name: 'Confirm permanent delete' }));

        await waitFor(() => expect(onManage).toHaveBeenCalledWith('repo-version-1', 'delete'));
        expect(addToast).toHaveBeenCalledWith('Repository and its stored data were deleted', 'success');
    });
});
