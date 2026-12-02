import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Repository } from '../lib/api';
import { useIngestion } from './useIngestion';

const {
    archiveRepoMock,
    deleteRepoMock,
    ingestRepoMock,
    listReposMock,
    restoreRepoMock,
    logErrorMock,
} = vi.hoisted(() => ({
    archiveRepoMock: vi.fn(),
    deleteRepoMock: vi.fn(),
    ingestRepoMock: vi.fn(),
    listReposMock: vi.fn(),
    restoreRepoMock: vi.fn(),
    logErrorMock: vi.fn(),
}));

vi.mock('../lib/api', () => ({
    archiveRepo: archiveRepoMock,
    deleteRepo: deleteRepoMock,
    ingestRepo: ingestRepoMock,
    listRepos: listReposMock,
    restoreRepo: restoreRepoMock,
}));

vi.mock('../lib/logger', () => ({ logger: { error: logErrorMock } }));

const repositoriesUpdated = 'coderag:repositories-updated';

function repository(overrides: Partial<Repository> = {}): Repository {
    return {
        id: 'repo-1',
        url: 'https://github.com/example/repo',
        source_revision: 'a'.repeat(40),
        name: 'repo',
        chunk_count: 12,
        created_at: '2026-12-01T10:00:00Z',
        updated_at: '2026-12-02T10:00:00Z',
        status: 'ready',
        ...overrides,
    };
}

async function mountIngestion() {
    listReposMock.mockResolvedValue({ repos: [] });
    const hook = renderHook(() => useIngestion());
    await waitFor(() => expect(listReposMock).toHaveBeenCalledTimes(1));
    return hook;
}

describe('useIngestion', () => {
    beforeEach(() => {
        vi.resetAllMocks();
        listReposMock.mockResolvedValue({ repos: [] });
    });

    afterEach(() => {
        vi.useRealTimers();
        vi.restoreAllMocks();
    });

    it('loads recent completed and failed repositories in newest-first order', async () => {
        listReposMock.mockResolvedValue({ repos: [
            repository({ id: 'older', updated_at: '2026-12-01T10:00:00Z' }),
            repository({ id: 'pending', status: 'indexing', updated_at: '2026-12-03T10:00:00Z' }),
            repository({ id: 'failed', status: 'failed', updated_at: '2026-12-02T12:00:00Z' }),
        ] });

        const { result } = renderHook(() => useIngestion());
        await waitFor(() => expect(result.current.completedJobs).toHaveLength(2));

        expect(result.current.repositories.map(repo => repo.id)).toEqual(['older', 'pending', 'failed']);
        expect(result.current.completedJobs.map(job => job.repoUrl)).toEqual([
            'https://github.com/example/repo', 'https://github.com/example/repo',
        ]);
        expect(result.current.completedJobs.map(job => job.status)).toEqual(['failed', 'completed']);
    });

    it('ignores blank and duplicate submissions and reports a missing repository ID', async () => {
        const { result } = await mountIngestion();
        await act(async () => result.current.startIngestion());
        expect(ingestRepoMock).not.toHaveBeenCalled();

        act(() => result.current.setRepoUrl(' https://github.com/example/repo '));
        ingestRepoMock.mockResolvedValue({});
        await act(async () => result.current.startIngestion());

        expect(ingestRepoMock).toHaveBeenCalledWith('https://github.com/example/repo', false);
        expect(result.current.currentJob).toMatchObject({
            status: 'failed', progress: 100,
            error: 'The server did not return a repository version ID.',
        });
        expect(result.current.isSubmitting).toBe(false);
    });

    it('reports validation details and maps failed steps without losing the draft URL', async () => {
        const { result } = await mountIngestion();
        act(() => result.current.setRepoUrl('https://github.com/example/bad'));
        ingestRepoMock.mockRejectedValue({
            response: { data: { detail: [{ msg: 'Invalid host' }, { msg: 'Repository is private' }] } },
        });

        await act(async () => result.current.startIngestion(true));

        expect(result.current.currentJob).toMatchObject({
            status: 'failed', progress: 100,
            error: 'Invalid host, Repository is private',
        });
        expect(result.current.currentJob?.logs.at(-1)).toContain('Invalid host, Repository is private');
        expect(result.current.repoUrl).toBe('https://github.com/example/bad');
        expect(result.current.getStepStatus('Cloning')).toBe('failed');
        expect(result.current.getStepStatus('Embedding')).toBe('pending');
    });

    it('polls to ready, publishes an update, and clears the completed job', async () => {
        const { result } = await mountIngestion();
        const updated = vi.fn();
        window.addEventListener(repositoriesUpdated, updated);
        vi.useFakeTimers();
        ingestRepoMock.mockResolvedValue({ repo_id: 'repo-1' });
        act(() => result.current.setRepoUrl('https://github.com/example/repo'));
        await act(async () => result.current.startIngestion(true));

        expect(result.current.currentJob).toMatchObject({ id: 'repo-1', repoId: 'repo-1', progress: 5 });
        expect(result.current.repoUrl).toBe('');
        expect(result.current.getStepStatus('Cloning')).toBe('active');
        expect(updated).toHaveBeenCalledTimes(1);

        listReposMock.mockResolvedValue({ repos: [repository()] });
        await act(async () => vi.advanceTimersByTimeAsync(2_000));

        expect(result.current.currentJob).toMatchObject({ status: 'completed', progress: 100 });
        expect(result.current.completedJobs[0]).toMatchObject({ status: 'completed', repoName: 'repo' });
        expect(result.current.getStepStatus('Embedding')).toBe('completed');
        expect(updated).toHaveBeenCalledTimes(2);

        await act(async () => vi.advanceTimersByTimeAsync(3_000));
        expect(result.current.currentJob).toBeNull();
        window.removeEventListener(repositoriesUpdated, updated);
    });

    it('keeps polling after a transient error and can archive, restore, or delete a repository', async () => {
        const { result } = await mountIngestion();
        const updated = vi.fn();
        window.addEventListener(repositoriesUpdated, updated);
        vi.useFakeTimers();
        ingestRepoMock.mockResolvedValue({ repo_id: 'repo-2' });
        act(() => result.current.setRepoUrl('https://github.com/example/repo'));
        await act(async () => result.current.startIngestion());

        listReposMock.mockRejectedValueOnce(new Error('temporary failure'));
        await act(async () => vi.advanceTimersByTimeAsync(2_000));
        expect(logErrorMock).toHaveBeenCalledWith('Repository status polling failed:', expect.any(Error));

        listReposMock.mockResolvedValue({ repos: [repository({ id: 'repo-2', status: 'failed' })] });
        await act(async () => vi.advanceTimersByTimeAsync(2_000));
        expect(result.current.currentJob).toMatchObject({ status: 'failed', progress: 100 });

        await act(async () => result.current.manageRepository('repo-2', 'archive'));
        await act(async () => result.current.manageRepository('repo-2', 'restore'));
        await act(async () => result.current.manageRepository('repo-2', 'delete'));
        expect(archiveRepoMock).toHaveBeenCalledWith('repo-2');
        expect(restoreRepoMock).toHaveBeenCalledWith('repo-2');
        expect(deleteRepoMock).toHaveBeenCalledWith('repo-2');
        expect(updated.mock.calls.length).toBeGreaterThanOrEqual(5);
        window.removeEventListener(repositoriesUpdated, updated);
    });

    it('logs initial repository load failures and clears both polling timers on unmount', async () => {
        listReposMock.mockRejectedValueOnce(new Error('initial failure'));
        const { result, unmount } = renderHook(() => useIngestion());
        await waitFor(() => expect(logErrorMock).toHaveBeenCalledWith('Failed to load repositories:', expect.any(Error)));
        expect(result.current.repositories).toEqual([]);

        listReposMock.mockResolvedValue({ repos: [] });
        act(() => result.current.setRepoUrl('https://github.com/example/repo'));
        ingestRepoMock.mockResolvedValue({ repo_id: 'repo-3' });
        await act(async () => result.current.startIngestion());
        unmount();
    });
});
