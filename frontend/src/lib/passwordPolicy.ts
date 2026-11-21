/** Mirrors the server-side registration requirements. */
export function validatePassword(password: string): string | null {
    if (password.length < 10) return 'Password must be at least 10 characters.';
    if (password.length > 100) return 'Password must be at most 100 characters.';
    if (!/[A-Z]/.test(password)) return 'Password must include an uppercase letter.';
    if (!/[a-z]/.test(password)) return 'Password must include a lowercase letter.';
    if (!/\d/.test(password)) return 'Password must include a number.';
    const specialCharacters = "!@#$%^&*()-_=+[]{}|;:',.<>?/`~";
    if (![...password].some((character) => specialCharacters.includes(character))) {
        return 'Password must include a special character.';
    }
    return null;
}
