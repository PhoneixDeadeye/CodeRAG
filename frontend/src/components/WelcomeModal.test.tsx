import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { WelcomeModal } from './WelcomeModal';
import { hasWelcomeBeenDismissed } from '../lib/welcomeStorage';

describe('WelcomeModal', () => {
    afterEach(() => {
        localStorage.clear();
    });

    it('steps through features, navigates back, and jumps directly with accessible slide controls', () => {
        render(<WelcomeModal onClose={vi.fn()} />);
        expect(screen.getByRole('heading', { name: 'AI-Powered Code Assistant' })).toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: 'NEXT_MODULE' }));
        expect(screen.getByRole('heading', { name: 'Dependency Visualization' })).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: '[BACK]' }));
        expect(screen.getByRole('heading', { name: 'AI-Powered Code Assistant' })).toBeInTheDocument();

        const thirdSlide = screen.getByRole('button', { name: 'Go to slide 3: Semantic Code Search' });
        fireEvent.click(thirdSlide);
        expect(screen.getByRole('heading', { name: 'Semantic Code Search' })).toBeInTheDocument();
        expect(screen.getByRole('button', { name: 'Go to slide 3: Semantic Code Search' })).toHaveAttribute('aria-pressed', 'true');
    });

    it('remembers the opt-out choice and closes on the final action', () => {
        const onClose = vi.fn();
        render(<WelcomeModal onClose={onClose} />);
        fireEvent.click(screen.getByRole('checkbox'));
        fireEvent.click(screen.getByRole('button', { name: 'Go to slide 4: Repository Management' }));
        expect(screen.getByRole('heading', { name: 'Repository Management' })).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: 'INITIALIZE_SYSTEM' }));

        expect(onClose).toHaveBeenCalledOnce();
        expect(hasWelcomeBeenDismissed()).toBe(true);
    });

    it('closes from the accessible close button and backdrop without saving the opt-out', () => {
        const onClose = vi.fn();
        const { container } = render(<WelcomeModal onClose={onClose} />);
        fireEvent.click(screen.getByRole('button', { name: 'Close welcome guide' }));
        fireEvent.click(container.firstElementChild?.firstElementChild as Element);

        expect(onClose).toHaveBeenCalledTimes(2);
        expect(hasWelcomeBeenDismissed()).toBe(false);
    });
});
