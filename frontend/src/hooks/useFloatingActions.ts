import { useMemo } from 'react';
import { MessageSquarePlus, Search, FolderOpen, ArrowUp } from 'lucide-react';
import type { FloatingAction } from '../components/FloatingActions';

interface FloatingActionCallbacks {
  onNewChat?: () => void;
  onSearch?: () => void;
  onFiles?: () => void;
  onScrollTop?: () => void;
}

export function useFloatingActions(callbacks: FloatingActionCallbacks): FloatingAction[] {
  return useMemo(() => {
    const actions: FloatingAction[] = [];

    if (callbacks.onNewChat) actions.push({
      icon: MessageSquarePlus,
      label: 'New Chat',
      onClick: callbacks.onNewChat,
      color: 'bg-emerald-500',
    });
    if (callbacks.onSearch) actions.push({
      icon: Search,
      label: 'Quick Search',
      onClick: callbacks.onSearch,
      color: 'bg-amber-500',
    });
    if (callbacks.onFiles) actions.push({
      icon: FolderOpen,
      label: 'Files & Explorer',
      onClick: callbacks.onFiles,
      color: 'bg-indigo-500',
    });
    if (callbacks.onScrollTop) actions.push({
      icon: ArrowUp,
      label: 'Scroll to Top',
      onClick: callbacks.onScrollTop,
      color: 'bg-slate-600',
    });

    return actions;
  }, [callbacks.onNewChat, callbacks.onSearch, callbacks.onFiles, callbacks.onScrollTop]);
}
