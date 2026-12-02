import { useEffect, useState } from 'react';
import { clearWelcomeDismissed, hasWelcomeBeenDismissed } from '../lib/welcomeStorage';

export function useWelcomeModal() {
  const [showWelcome, setShowWelcome] = useState(false);

  useEffect(() => {
    if (hasWelcomeBeenDismissed()) return;
    const timer = window.setTimeout(() => setShowWelcome(true), 500);
    return () => window.clearTimeout(timer);
  }, []);

  const closeWelcome = () => setShowWelcome(false);
  const resetWelcome = () => {
    clearWelcomeDismissed();
    setShowWelcome(true);
  };

  return { showWelcome, closeWelcome, resetWelcome };
}
