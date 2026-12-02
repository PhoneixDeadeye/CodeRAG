import axios from 'axios';

interface ApiErrorPayload {
    detail?: unknown;
}

export const getApiErrorMessage = (error: unknown, fallback: string): string => {
    if (axios.isAxiosError<ApiErrorPayload>(error)) {
        const detail = error.response?.data?.detail;
        if (typeof detail === 'string' && detail.trim()) return detail;
    }

    if (error instanceof Error && error.message.trim()) return error.message;
    return fallback;
};
