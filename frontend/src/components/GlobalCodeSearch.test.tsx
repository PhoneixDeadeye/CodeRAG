import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SearchResult } from '../lib/api';
import { GlobalCodeSearch } from './GlobalCodeSearch';

vi.mock('../lib/api', () => ({ globalSearch: vi.fn() }));

import * as api from '../lib/api';

const makeResult = (file_path: string, line_number: number): SearchResult => ({
  file_path,
  line_number,
  line_content: `match in ${file_path}`,
  match_start: 0,
  match_end: 5,
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(resolvePromise => { resolve = resolvePromise; });
  return { promise, resolve };
}

describe('GlobalCodeSearch', () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => vi.useRealTimers());

  it('searches escaped whole words and forwards accessible options', async () => {
    vi.mocked(api.globalSearch).mockResolvedValue({ results: [makeResult('src/file.ts', 7)] });
    render(<GlobalCodeSearch />);

    fireEvent.change(screen.getByPlaceholderText(/Search code/i), { target: { value: 'a.b' } });
    fireEvent.click(screen.getByRole('checkbox', { name: 'Whole Word' }));
    fireEvent.click(screen.getByRole('checkbox', { name: 'Case Sensitive' }));
    fireEvent.click(screen.getByRole('button', { name: 'Search codebase' }));

    await screen.findByText('src/file.ts');
    expect(api.globalSearch).toHaveBeenCalledOnce();
    expect(api.globalSearch).toHaveBeenCalledWith(String.raw`\ba\.b\b`, true, true);
    expect(screen.getByRole('checkbox', { name: 'Whole Word' })).toBeEnabled();

    fireEvent.click(screen.getByRole('checkbox', { name: 'Regex' }));
    expect(screen.getByRole('checkbox', { name: 'Whole Word' })).toBeDisabled();
  });

  it('sorts by filename, filters results, and opens the selected source', async () => {
    vi.mocked(api.globalSearch).mockResolvedValue({ results: [
      makeResult('repo/z.py', 9),
      makeResult('other/b.js', 2),
      makeResult('repo/a.ts', 4),
    ] });
    const onResultClick = vi.fn();
    const onClose = vi.fn();
    render(<GlobalCodeSearch onResultClick={onResultClick} onClose={onClose} />);

    fireEvent.change(screen.getByPlaceholderText(/Search code/i), { target: { value: 'match' } });
    fireEvent.click(screen.getByRole('button', { name: 'Search codebase' }));
    await screen.findByText('repo/z.py');

    fireEvent.change(screen.getByRole('combobox', { name: 'Sort results' }), { target: { value: 'name' } });
    expect(screen.getAllByText(/^repo\//).map(element => element.textContent)).toEqual([
      'repo/a.ts', 'repo/z.py',
    ]);

    fireEvent.click(screen.getByRole('checkbox', { name: 'repo' }));
    expect(screen.queryByText('other/b.js')).not.toBeInTheDocument();
    expect(screen.getByText('Showing 2 of 3 results')).toBeInTheDocument();

    fireEvent.click(screen.getByText('repo/a.ts'));
    expect(onResultClick).toHaveBeenCalledWith('repo/a.ts', 4);
    expect(onClose).not.toHaveBeenCalled();
  });

  it('ignores a slower result from an outdated query', async () => {
    vi.useFakeTimers();
    const oldQuery = deferred<{ results: SearchResult[] }>();
    const newQuery = deferred<{ results: SearchResult[] }>();
    vi.mocked(api.globalSearch).mockReturnValueOnce(oldQuery.promise).mockReturnValueOnce(newQuery.promise);
    render(<GlobalCodeSearch />);

    fireEvent.change(screen.getByPlaceholderText(/Search code/i), { target: { value: 'old' } });
    act(() => { vi.advanceTimersByTime(300); });
    expect(api.globalSearch).toHaveBeenCalledTimes(1);

    fireEvent.change(screen.getByPlaceholderText(/Search code/i), { target: { value: 'new' } });
    act(() => { vi.advanceTimersByTime(300); });
    expect(api.globalSearch).toHaveBeenCalledTimes(2);

    await act(async () => {
      newQuery.resolve({ results: [makeResult('new.ts', 2)] });
      await newQuery.promise;
    });
    expect(screen.getAllByText('new.ts').length).toBeGreaterThan(0);

    await act(async () => {
      oldQuery.resolve({ results: [makeResult('old.ts', 1)] });
      await oldQuery.promise;
    });
    expect(screen.queryByText('old.ts')).not.toBeInTheDocument();
    expect(screen.getAllByText('new.ts').length).toBeGreaterThan(0);
  });

  it('shows an API error and retries the search on request', async () => {
    vi.mocked(api.globalSearch)
      .mockRejectedValueOnce({ response: { data: { detail: 'Search provider unavailable' } } })
      .mockResolvedValueOnce({ results: [makeResult('recovered.py', 8)] });
    render(<GlobalCodeSearch />);

    fireEvent.change(screen.getByPlaceholderText(/Search code/i), { target: { value: 'answer' } });
    fireEvent.click(screen.getByRole('button', { name: 'Search codebase' }));
    expect(await screen.findByText('Search provider unavailable')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Try Again' }));
    await waitFor(() => expect(screen.getAllByText('recovered.py').length).toBeGreaterThan(0));
    expect(api.globalSearch).toHaveBeenCalledTimes(2);
  });
});
