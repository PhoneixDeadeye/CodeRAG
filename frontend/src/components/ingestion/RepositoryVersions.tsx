import React, { useState } from 'react';
import { Archive, CheckCircle2, Clock3, RotateCcw, Trash2 } from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../toastContext';
import type { Repository } from '../../lib/api';

interface RepositoryVersionsProps {
    repositories: Repository[];
    onManage: (repositoryId: string, action: 'archive' | 'restore' | 'delete') => Promise<void>;
}

const getRevisionUrl = (repository: Repository): string | undefined => {
    if (!repository.source_revision || !/^[a-f0-9]{40}$/i.test(repository.source_revision)) {
        return undefined;
    }

    try {
        const source = new URL(repository.url);
        if (
            source.protocol !== 'https:' ||
            source.hostname.toLowerCase() !== 'github.com' ||
            source.username ||
            source.password ||
            source.search ||
            source.hash
        ) {
            return undefined;
        }

        const parts = source.pathname.replace(/\.git$/i, '').split('/').filter(Boolean);
        if (parts.length !== 2 || parts.some(part => !/^[a-z0-9_.-]+$/i.test(part))) {
            return undefined;
        }

        return `https://github.com/${parts.map(encodeURIComponent).join('/')}/commit/${repository.source_revision}`;
    } catch {
        return undefined;
    }
};

export const RepositoryVersions: React.FC<RepositoryVersionsProps> = ({
    repositories,
    onManage,
}) => {
    const { isAuthenticated } = useAuth();
    const { addToast } = useToast();
    const [pendingId, setPendingId] = useState<string | null>(null);
    const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

    const runAction = async (repository: Repository, action: 'archive' | 'restore' | 'delete') => {
        setPendingId(repository.id);
        try {
            await onManage(repository.id, action);
            addToast(
                action === 'archive'
                    ? 'Repository version archived'
                    : action === 'restore'
                        ? 'Repository version verified and restored'
                        : 'Repository and its stored data were deleted',
                'success',
            );
            setConfirmDeleteId(null);
        } catch (error) {
            const err = error as { response?: { data?: { detail?: string } }; message?: string };
            addToast(
                err.response?.data?.detail || err.message || 'Could not update this repository version',
                'error',
            );
        } finally {
            setPendingId(null);
        }
    };

    if (repositories.length === 0) return null;

    return (
        <section aria-labelledby="repository-versions-title" className="flex flex-col gap-4">
            <div>
                <h3 id="repository-versions-title" className="text-sm font-bold text-text-secondary uppercase tracking-wider">
                    Indexed repository versions
                </h3>
                <p className="mt-1 text-xs text-text-muted">
                    Each version stays pinned to the commit used to build its index. Select an active version from the sidebar.
                </p>
            </div>
            <div className="divide-y divide-white/10 border border-white/10 rounded-xl overflow-hidden">
                {repositories.map(repository => {
                    const ready = repository.status === 'ready';
                    const archived = repository.status === 'archived';
                    const revisionUrl = getRevisionUrl(repository);
                    return (
                        <article key={repository.id} className="flex flex-col gap-3 bg-white/[0.02] px-4 py-4 sm:flex-row sm:items-center sm:justify-between">
                            <div className="min-w-0">
                                <div className="flex flex-wrap items-center gap-2">
                                    <span className="font-semibold text-white">{repository.name}</span>
                                    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wide ${
                                        ready ? 'border-emerald-500/30 text-emerald-300' :
                                            archived ? 'border-slate-500/40 text-slate-300' :
                                                repository.status === 'failed' ? 'border-red-500/30 text-red-300' : 'border-blue-500/30 text-blue-300'
                                    }`}>
                                        {ready ? <CheckCircle2 className="size-3" /> : <Clock3 className="size-3" />}
                                        {repository.status}
                                    </span>
                                </div>
                                <div className="mt-1 text-xs text-text-muted break-all">{repository.url}</div>
                                <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-text-secondary">
                                    <span>{repository.chunk_count.toLocaleString()} indexed chunks</span>
                                    <span>
                                        {repository.source_revision ? (
                                            revisionUrl ? (
                                                <a className="font-mono text-primary hover:underline" href={revisionUrl} target="_blank" rel="noreferrer">
                                                    commit {repository.source_revision.slice(0, 12)}
                                                </a>
                                            ) : <code>commit {repository.source_revision.slice(0, 12)}</code>
                                        ) : 'No Git commit (uploaded source)'}
                                    </span>
                                    <span>{new Date(repository.updated_at).toLocaleString()}</span>
                                </div>
                            </div>
                            {isAuthenticated && (ready || archived || repository.status === 'failed' || repository.status === 'delete_failed') && (
                                <div className="flex shrink-0 flex-wrap items-center gap-2">
                                    {(ready || archived) && (
                                        <button
                                            type="button"
                                            disabled={pendingId === repository.id}
                                            onClick={() => runAction(repository, ready ? 'archive' : 'restore')}
                                            className="inline-flex items-center justify-center gap-2 border border-white/15 px-3 py-2 text-xs font-semibold text-white hover:border-primary hover:text-primary disabled:cursor-wait disabled:opacity-50"
                                        >
                                            {ready ? <Archive className="size-3.5" /> : <RotateCcw className="size-3.5" />}
                                            {pendingId === repository.id ? 'Working…' : ready ? 'Archive version' : 'Verify & restore'}
                                        </button>
                                    )}
                                    {confirmDeleteId === repository.id ? (
                                        <>
                                            <button
                                                type="button"
                                                disabled={pendingId === repository.id}
                                                onClick={() => runAction(repository, 'delete')}
                                                className="border border-red-500/60 px-3 py-2 text-xs font-semibold text-red-300 hover:bg-red-500/10 disabled:opacity-50"
                                            >
                                                Confirm permanent delete
                                            </button>
                                            <button type="button" onClick={() => setConfirmDeleteId(null)} className="px-2 py-2 text-xs text-text-muted hover:text-white">
                                                Cancel
                                            </button>
                                        </>
                                    ) : (
                                        <button
                                            type="button"
                                            onClick={() => setConfirmDeleteId(repository.id)}
                                            className="inline-flex items-center gap-2 border border-red-500/30 px-3 py-2 text-xs font-semibold text-red-300 hover:border-red-400"
                                        >
                                            <Trash2 className="size-3.5" /> Delete
                                        </button>
                                    )}
                                </div>
                            )}
                        </article>
                    );
                })}
            </div>
            {!isAuthenticated && (
                <p className="text-xs text-text-muted">Sign in to archive or restore repository versions.</p>
            )}
        </section>
    );
};
