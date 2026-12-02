import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SearchResult } from '../lib/api';
import { GlobalSearch } from './GlobalSearch';

vi.mock('../lib/api', () => ({ globalSearch: vi.fn() }));

import * as api from '../lib/api';

const result = (file_path: string, line_number: number): SearchResult => ({
  file_path,
  line_number,
  line_content: `query in ${file_path}`,
  match_start: 0,
  match_end: 5,
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(resolvePromise => { resolve = resolvePromise; });
  return { promise, resolve };
}

describe('GlobalSearch', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it('debounces a search and opens the highlighted result from the keyboard', async () => {
    vi.mocked(api.globalSearch).mockResolvedValue({ results: [
      result('src/first.py', 4),
      result('src/second.py', 9),
    ] });
    const onResultClick = vi.fn();
    const onClose = vi.fn();
    render(<GlobalSearch isOpen onClose={onClose} onResultClick={onResultClick} />);

    const input = screen.getByPlaceholderText('Search across all files...');
    fireEvent.change(input, { target: { value: 'query' } });
    expect(api.globalSearch).not.toHaveBeenCalled();

    await act(async () => {
      vi.advanceTimersByTime(300);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(api.globalSearch).toHaveBeenCalledOnce();
    expect(screen.getByText('src/first.py')).toBeInTheDocument();

    fireEvent.keyDown(input, { key: 'ArrowDown' });
    fireEvent.keyDown(input, { key: 'Enter' });
    expect(onResultClick).toHaveBeenCalledWith('src/second.py', 9);
    expect(onClose).toHaveBeenCalledOnce();
  });

  it('aborts old debounced requests and ignores results after closing', async () => {
    const oldQuery = deferred<{ results: SearchResult[] }>();
    const newQuery = deferred<{ results: SearchResult[] }>();
    const signals: AbortSignal[] = [];
    vi.mocked(api.globalSearch).mockImplementation((query, _regex, _sensitive, signal) => {
      if (signal) signals.push(signal);
      return query === 'old' ? oldQuery.promise : newQuery.promise;
    });
    const onClose = vi.fn();
    const { rerender } = render(
      <GlobalSearch isOpen onClose={onClose} onResultClick={() => { }} />,
    );

    const input = screen.getByPlaceholderText('Search across all files...');
    fireEvent.change(input, { target: { value: 'old' } });
    await act(async () => { vi.advanceTimersByTime(300); });
    expect(api.globalSearch).toHaveBeenCalledOnce();

    fireEvent.change(input, { target: { value: 'new' } });
    expect(signals[0]?.aborted).toBe(true);
    await act(async () => { vi.advanceTimersByTime(300); });
    expect(api.globalSearch).toHaveBeenCalledTimes(2);

    await act(async () => {
      newQuery.resolve({ results: [result('new.py', 2)] });
      await newQuery.promise;
    });
    expect(screen.getByText('new.py')).toBeInTheDocument();

    rerender(<GlobalSearch isOpen={false} onClose={onClose} onResultClick={() => { }} />);
    expect(signals[1]?.aborted).toBe(true);
    rerender(<GlobalSearch isOpen onClose={onClose} onResultClick={() => { }} />);
    expect(screen.queryByText('new.py')).not.toBeInTheDocument();

    await act(async () => {
      oldQuery.resolve({ results: [result('old.py', 1)] });
      await oldQuery.promise;
    });
    expect(screen.queryByText('old.py')).not.toBeInTheDocument();
  });
});
