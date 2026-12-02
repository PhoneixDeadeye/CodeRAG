import '@testing-library/jest-dom';
import { vi } from 'vitest';

Element.prototype.scrollIntoView = vi.fn();

globalThis.ResizeObserver = class ResizeObserver {
    observe() { }
    unobserve() { }
    disconnect() { }
} as unknown as typeof ResizeObserver;
