const STORAGE_KEY = 'coderag_welcome_shown';

export function hasWelcomeBeenDismissed(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === 'true';
  } catch {
    return false;
  }
}

export function setWelcomeDismissed(): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, 'true');
  } catch {
    // The welcome dialog remains available when browser storage is disabled.
  }
}

export function clearWelcomeDismissed(): void {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Resetting the preference is best-effort when browser storage is disabled.
  }
}
