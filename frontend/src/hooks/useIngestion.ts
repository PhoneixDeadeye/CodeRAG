import { useCallback, useEffect, useRef, useState } from 'react';
import {
    archiveRepo,
    deleteRepo,
    ingestRepo,
    listRepos,
    restoreRepo,
    type Repository,
} from '../lib/api';
import { logger } from '../lib/logger';

export interface IngestionJob {
    id: string;
    repoId?: string;
    repoUrl: string;
    branch: string;
    status: 'cloning' | 'parsing' | 'chunking' | 'embedding' | 'completed' | 'failed';
    progress: number;
    logs: string[];
    startedAt: Date;
    error?: string;
}

export interface CompletedJob {
    repoName: string;
    repoUrl: string;
    chunkCount: number;
    status: 'completed' | 'failed';
    error?: string;
    completedAt: string;
}

export const STEPS = ['Cloning', 'Parsing', 'Chunking', 'Embedding'] as const;
const REPOSITORIES_UPDATED_EVENT = 'coderag:repositories-updated';

function toCompletedJob(repository: Repository): CompletedJob {
    return {
        repoName: repository.name,
        repoUrl: repository.url,
        chunkCount: repository.chunk_count,
        status: repository.status === 'ready' ? 'completed' : 'failed',
        completedAt: repository.updated_at,
    };
}

export function useIngestion() {
    const [repoUrl, setRepoUrl] = useState('');
    const [currentJob, setCurrentJob] = useState<IngestionJob | null>(null);
    const [completedJobs, setCompletedJobs] = useState<CompletedJob[]>([]);
    const [repositories, setRepositories] = useState<Repository[]>([]);
    const [isSubmitting, setIsSubmitting] = useState(false);
    const pollTimer = useRef<number | null>(null);
    const clearJobTimer = useRef<number | null>(null);

    const refreshRepositories = useCallback(async () => {
        const data = await listRepos();
        const latest = data.repos || [];
        setRepositories(latest);
        setCompletedJobs(
            latest
                .filter(repository => repository.status === 'ready' || repository.status === 'failed')
                .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at))
                .slice(0, 4)
                .map(toCompletedJob),
        );
    }, []);

    useEffect(() => {
        refreshRepositories().catch(error => logger.error('Failed to load repositories:', error));
        return () => {
            if (pollTimer.current !== null) window.clearInterval(pollTimer.current);
            if (clearJobTimer.current !== null) window.clearTimeout(clearJobTimer.current);
        };
    }, [refreshRepositories]);

    const pollStatus = useCallback((repoId: string) => {
        if (pollTimer.current !== null) window.clearInterval(pollTimer.current);
        let requestInFlight = false;
        pollTimer.current = window.setInterval(async () => {
            if (requestInFlight) return;
            requestInFlight = true;
            try {
                const data = await listRepos();
                const latest = data.repos || [];
                setRepositories(latest);
                const repository = latest.find(item => item.id === repoId);
                if (!repository) return;

                const isComplete = repository.status === 'ready' || repository.status === 'failed';
                const progressByStatus: Record<string, [IngestionJob['status'], number]> = {
                    pending: ['cloning', 10],
                    queued: ['cloning', 10],
                    extracting: ['cloning', 15],
                    cloning: ['cloning', 25],
                    indexing: ['embedding', 70],
                    ready: ['completed', 100],
                    failed: ['failed', 100],
                };
                const [status, progress] = progressByStatus[repository.status] || ['cloning', 10];
                setCurrentJob(previous => previous ? {
                    ...previous,
                    id: repoId,
                    repoId,
                    status,
                    progress,
                    error: repository.status === 'failed' ? 'Repository indexing failed. Review the server logs and retry.' : undefined,
                } : null);

                if (isComplete) {
                    if (pollTimer.current !== null) window.clearInterval(pollTimer.current);
                    pollTimer.current = null;
                    setCompletedJobs(previous => [
                        toCompletedJob(repository),
                        ...previous.filter(job => job.repoUrl !== repository.url),
                    ].slice(0, 4));
                    window.dispatchEvent(new Event(REPOSITORIES_UPDATED_EVENT));
                    if (clearJobTimer.current !== null) window.clearTimeout(clearJobTimer.current);
                    clearJobTimer.current = window.setTimeout(() => {
                        setCurrentJob(previous => previous?.repoId === repoId ? null : previous);
                    }, repository.status === 'ready' ? 3000 : 5000);
                }
            } catch (error) {
                logger.error('Repository status polling failed:', error);
            } finally {
                requestInFlight = false;
            }
        }, 2000);
    }, []);

    const startIngestion = async (forceReindex = false) => {
        const submittedUrl = repoUrl.trim();
        if (!submittedUrl || isSubmitting || currentJob) return;

        setIsSubmitting(true);
        setCurrentJob({
            id: `job_${Date.now()}`,
            repoUrl: submittedUrl,
            branch: 'default branch',
            status: 'cloning',
            progress: 5,
            logs: [`[${new Date().toLocaleTimeString()}] Request sent to server...`],
            startedAt: new Date(),
        });

        try {
            const result = await ingestRepo(submittedUrl, forceReindex);
            if (!result.repo_id) throw new Error('The server did not return a repository version ID.');
            setCurrentJob(previous => previous ? {
                ...previous,
                id: result.repo_id,
                repoId: result.repo_id,
            } : null);
            setRepoUrl('');
            window.dispatchEvent(new Event(REPOSITORIES_UPDATED_EVENT));
            pollStatus(result.repo_id);
        } catch (error: unknown) {
            const err = error as {
                response?: { data?: { detail?: string | Array<{ msg: string }> } };
                message?: string;
            };
            const detail = err.response?.data?.detail;
            const errorMessage = Array.isArray(detail)
                ? detail.map(item => item.msg).join(', ')
                : detail || err.message || 'Repository ingestion failed.';
            setCurrentJob(previous => previous ? {
                ...previous,
                status: 'failed',
                progress: 100,
                logs: [...previous.logs, `Error: ${errorMessage}`],
                error: errorMessage,
            } : null);
        } finally {
            setIsSubmitting(false);
        }
    };

    const manageRepository = useCallback(async (repositoryId: string, action: 'archive' | 'restore' | 'delete') => {
        if (action === 'archive') await archiveRepo(repositoryId);
        else if (action === 'restore') await restoreRepo(repositoryId);
        else await deleteRepo(repositoryId);
        await refreshRepositories();
        window.dispatchEvent(new Event(REPOSITORIES_UPDATED_EVENT));
    }, [refreshRepositories]);

    const getStepStatus = (step: typeof STEPS[number]) => {
        if (!currentJob) return 'pending';
        const stepIndex = STEPS.indexOf(step);
        const currentIndex = currentJob.status === 'completed'
            ? STEPS.length
            : currentJob.status === 'failed'
                ? -1
                : currentJob.status === 'cloning'
                    ? 0
                    : currentJob.status === 'parsing'
                        ? 1
                        : currentJob.status === 'chunking'
                            ? 2
                            : 3;
        if (currentJob.status === 'completed') return 'completed';
        if (currentJob.status === 'failed') return stepIndex === 0 ? 'failed' : 'pending';
        if (stepIndex < currentIndex) return 'completed';
        if (stepIndex === currentIndex) return 'active';
        return 'pending';
    };

    return {
        repoUrl,
        setRepoUrl,
        currentJob,
        completedJobs,
        repositories,
        isSubmitting,
        startIngestion,
        manageRepository,
        getStepStatus,
    };
}
