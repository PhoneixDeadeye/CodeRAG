import React, { useEffect, useState, useCallback, useMemo } from 'react';
import { ToastContext, type ToastType } from './toastContext';
import { setToastFunction } from './toastService';

interface Toast {
    id: string;
    message: string;
    type: ToastType;
    duration?: number;
}

// Individual Toast component
const ToastItem: React.FC<{ toast: Toast; onRemove: (id: string) => void }> = ({ toast, onRemove }) => {
    const [isExiting, setIsExiting] = useState(false);
    const exitTimer = React.useRef<number | null>(null);

    const dismiss = useCallback(() => {
        if (exitTimer.current !== null) return;
        setIsExiting(true);
        exitTimer.current = window.setTimeout(() => onRemove(toast.id), 300);
    }, [onRemove, toast.id]);

    useEffect(() => {
        const timer = window.setTimeout(dismiss, toast.duration ?? 4000);

        return () => {
            window.clearTimeout(timer);
            if (exitTimer.current !== null) window.clearTimeout(exitTimer.current);
        };
    }, [dismiss, toast.duration]);

    const typeConfig = {
        success: {
            bg: 'bg-bg-surface',
            border: 'border-primary',
            icon: 'check_circle',
            iconColor: 'text-primary',
            textColor: 'text-primary'
        },
        error: {
            bg: 'bg-bg-surface',
            border: 'border-accent-rose',
            icon: 'error',
            iconColor: 'text-accent-rose',
            textColor: 'text-accent-rose'
        },
        warning: {
            bg: 'bg-bg-surface',
            border: 'border-accent-amber',
            icon: 'warning',
            iconColor: 'text-accent-amber',
            textColor: 'text-accent-amber'
        },
        info: {
            bg: 'bg-bg-surface',
            border: 'border-text-secondary',
            icon: 'info',
            iconColor: 'text-text-secondary',
            textColor: 'text-white'
        },
    };

    const config = typeConfig[toast.type];

    return (
        <div
            className={`flex items-start gap-3 px-4 py-3 border-l-4 shadow-[4px_4px_0px_0px_rgba(0,0,0,0.5)] transition-all duration-300 min-w-[300px] max-w-md ${config.bg} ${config.border} ${isExiting ? 'opacity-0 translate-x-4' : 'opacity-100 translate-x-0'
                }`}
            role="alert"
        >
            <span className={`material-symbols-outlined mt-0.5 ${config.iconColor}`}>
                {config.icon}
            </span>
            <div className="flex-1">
                <p className={`text-xs font-bold uppercase tracking-wider font-mono mb-1 ${config.textColor}`}>
                    {toast.type}
                </p>
                <p className="text-sm text-white font-medium font-mono leading-snug">{toast.message}</p>
            </div>
            <button
                onClick={dismiss}
                className="p-1 -mr-2 -mt-1 text-text-muted hover:text-white transition-colors hover:bg-white/10"
            >
                <span className="material-symbols-outlined text-[18px]">close</span>
            </button>
        </div>
    );
};

// Toast container and provider
export const ToastProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
    const [toasts, setToasts] = useState<Toast[]>([]);

    const addToast = useCallback((message: string, type: ToastType = 'info', duration = 4000) => {
        const id = `toast-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`;
        setToasts(prev => [...prev, { id, message, type, duration }]);
    }, []);

    const removeToast = useCallback((id: string) => {
        setToasts(prev => prev.filter(toast => toast.id !== id));
    }, []);

    const contextValue = useMemo(() => ({ addToast, removeToast }), [addToast, removeToast]);

    useEffect(() => {
        setToastFunction(addToast);
        return () => setToastFunction(null);
    }, [addToast]);

    return (
        <ToastContext.Provider value={contextValue}>
            {children}
            {/* Toast container - fixed position */}
            <div className="fixed bottom-6 right-6 z-[100] flex flex-col-reverse gap-3 pointer-events-none">
                {toasts.map(toast => (
                    <div key={toast.id} className="pointer-events-auto animate-slide-in-right">
                        <ToastItem toast={toast} onRemove={removeToast} />
                    </div>
                ))}
            </div>
        </ToastContext.Provider>
    );
};
