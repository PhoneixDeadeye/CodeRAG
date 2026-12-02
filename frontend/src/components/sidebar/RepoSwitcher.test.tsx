import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { RepoSwitcher, type Repository } from './RepoSwitcher';

const repositories: Repository[] = [
    {
        id: 'version-old',
        url: 'https://github.com/example/project',
        name: 'project',
        indexed_at: '2026-12-01T10:00:00Z',
        source_revision: 'a'.repeat(40),
        status: 'ready',
    },
    {
        id: 'version-new',
        url: 'https://github.com/example/project',
        name: 'project',
        indexed_at: '2026-12-02T10:00:00Z',
        source_revision: 'b'.repeat(40),
        status: 'ready',
    },
];

describe('RepoSwitcher', () => {
    it('selects repository versions by their unique ID when URLs match', () => {
        const onRepoChange = vi.fn();

        render(
            <RepoSwitcher
                repositories={repositories}
                selectedRepoId="version-old"
                onRepoChange={onRepoChange}
                onMobileClose={vi.fn()}
            />,
        );

        const select = screen.getByRole('combobox');
        expect(select).toHaveValue('version-old');
        expect(screen.getAllByRole('option')).toHaveLength(3);
        fireEvent.change(select, { target: { value: 'version-new' } });
        expect(onRepoChange).toHaveBeenCalledWith('version-new');
    });
});
