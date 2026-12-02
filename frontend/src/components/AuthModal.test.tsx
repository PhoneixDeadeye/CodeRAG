import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthModal } from './AuthModal';

const { loginMock, registerMock, addToastMock, useAuthMock, useToastMock } = vi.hoisted(() => ({
    loginMock: vi.fn(),
    registerMock: vi.fn(),
    addToastMock: vi.fn(),
    useAuthMock: vi.fn(),
    useToastMock: vi.fn(),
}));

vi.mock('../contexts/AuthContext', () => ({ useAuth: useAuthMock }));
vi.mock('./toastContext', () => ({ useToast: useToastMock }));

describe('AuthModal', () => {
    beforeEach(() => {
        vi.resetAllMocks();
        loginMock.mockResolvedValue(undefined);
        registerMock.mockResolvedValue(undefined);
        useAuthMock.mockReturnValue({ login: loginMock, register: registerMock });
        useToastMock.mockReturnValue({ addToast: addToastMock });
    });

    it('renders no dialog while closed and exposes the login form and accessible close controls when open', () => {
        const onClose = vi.fn();
        const { rerender, container } = render(
            <AuthModal isOpen={false} onClose={onClose} />,
        );
        expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

        rerender(<AuthModal isOpen onClose={onClose} message="Sign in to save this session." />);
        expect(screen.getByRole('dialog', { name: 'Welcome Back' })).toBeInTheDocument();
        expect(screen.getByText('Sign in to save this session.')).toBeInTheDocument();
        expect(screen.getByText("You're in guest mode. Log in to save your work.")).toBeInTheDocument();
        const options = within(screen.getByRole('group', { name: 'Authentication options' }));
        expect(options.getByRole('button', { name: 'Sign In' })).toHaveAttribute('aria-pressed', 'true');
        expect(options.getByRole('button', { name: 'Create Account' })).toHaveAttribute('aria-pressed', 'false');

        fireEvent.click(screen.getByRole('button', { name: 'Close authentication dialog' }));
        fireEvent.click(container.querySelector('.auth-modal-backdrop')!);
        expect(onClose).toHaveBeenCalledTimes(2);
    });

    it('submits login credentials, announces success, and closes the modal', async () => {
        const onClose = vi.fn();
        render(<AuthModal isOpen onClose={onClose} />);
        fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } });
        fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'correct-password' } });
        fireEvent.submit(screen.getByRole('form', { name: 'Sign in' }));

        await waitFor(() => expect(loginMock).toHaveBeenCalledWith('person@example.com', 'correct-password'));
        expect(addToastMock).toHaveBeenCalledWith('Welcome back! Your session data has been saved.', 'success');
        expect(onClose).toHaveBeenCalledOnce();
    });

    it('shows login failures without closing and restores the submit control', async () => {
        loginMock.mockRejectedValueOnce(new Error('Invalid credentials'));
        const onClose = vi.fn();
        render(<AuthModal isOpen onClose={onClose} />);
        fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } });
        fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong-password' } });
        fireEvent.submit(screen.getByRole('form', { name: 'Sign in' }));

        expect(await screen.findByText('Invalid credentials')).toBeInTheDocument();
        expect(within(screen.getByRole('form', { name: 'Sign in' }))
            .getByRole('button', { name: 'Sign In' })).toBeEnabled();
        expect(onClose).not.toHaveBeenCalled();
        expect(addToastMock).not.toHaveBeenCalled();
    });

    it('validates matching and strong registration passwords before calling the API', async () => {
        render(<AuthModal isOpen onClose={vi.fn()} />);
        fireEvent.click(screen.getByRole('button', { name: 'Create Account' }));
        expect(screen.getByLabelText('Confirm Password')).toBeInTheDocument();

        fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } });
        fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'StrongPass1!' } });
        fireEvent.change(screen.getByLabelText('Confirm Password'), { target: { value: 'DifferentPass1!' } });
        fireEvent.submit(screen.getByRole('form', { name: 'Create account' }));
        expect(await screen.findByText('Passwords do not match')).toBeInTheDocument();
        expect(registerMock).not.toHaveBeenCalled();

        fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'lowercase123!' } });
        fireEvent.change(screen.getByLabelText('Confirm Password'), { target: { value: 'lowercase123!' } });
        fireEvent.submit(screen.getByRole('form', { name: 'Create account' }));
        expect(await screen.findByText('Password must include an uppercase letter.')).toBeInTheDocument();
        expect(registerMock).not.toHaveBeenCalled();
    });

    it('registers a valid account and shows a safe fallback for non-Error failures', async () => {
        const onClose = vi.fn();
        render(<AuthModal isOpen onClose={onClose} defaultTab="register" />);
        fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } });
        fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'StrongPass1!' } });
        fireEvent.change(screen.getByLabelText('Confirm Password'), { target: { value: 'StrongPass1!' } });
        fireEvent.submit(screen.getByRole('form', { name: 'Create account' }));

        await waitFor(() => expect(registerMock).toHaveBeenCalledWith('person@example.com', 'StrongPass1!'));
        expect(addToastMock).toHaveBeenCalledWith('Account created! Your session data has been saved.', 'success');
        expect(onClose).toHaveBeenCalledOnce();

        registerMock.mockRejectedValueOnce('unexpected failure');
        cleanup();
        const failed = render(<AuthModal isOpen onClose={vi.fn()} defaultTab="register" />);
        fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } });
        fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'StrongPass1!' } });
        fireEvent.change(screen.getByLabelText('Confirm Password'), { target: { value: 'StrongPass1!' } });
        fireEvent.submit(screen.getByRole('form', { name: 'Create account' }));
        expect(await screen.findByText('Authentication failed')).toBeInTheDocument();
        failed.unmount();
    });

    it('applies a new default tab and clears prior input when reopened', () => {
        const onClose = vi.fn();
        const { rerender } = render(<AuthModal isOpen onClose={onClose} />);
        fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'stale@example.com' } });
        rerender(<AuthModal isOpen={false} onClose={onClose} />);
        rerender(<AuthModal isOpen onClose={onClose} defaultTab="register" />);

        expect(screen.getByRole('dialog', { name: 'Create Account' })).toBeInTheDocument();
        expect(screen.getByLabelText('Email')).toHaveValue('');
        expect(within(screen.getByRole('group', { name: 'Authentication options' }))
            .getByRole('button', { name: 'Create Account' })).toHaveAttribute('aria-pressed', 'true');
    });
});
