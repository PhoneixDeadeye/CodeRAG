import type { ToastType } from './toastContext';

type ToastDispatcher = (message: string, type?: ToastType, duration?: number) => void;

let toastFunction: ToastDispatcher | null = null;

export function setToastFunction(dispatcher: ToastDispatcher | null): void {
  toastFunction = dispatcher;
}

export const toast = {
  success: (message: string, duration?: number) => toastFunction?.(message, 'success', duration),
  error: (message: string, duration?: number) => toastFunction?.(message, 'error', duration),
  warning: (message: string, duration?: number) => toastFunction?.(message, 'warning', duration),
  info: (message: string, duration?: number) => toastFunction?.(message, 'info', duration),
};
