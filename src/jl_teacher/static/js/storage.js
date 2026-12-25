// Choices of the user in localStorage. If the browser blocks the storage, a choice lasts until the page is reloaded.

/** The stored value, or null. */
export function loadChoice(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

/** Store a value. null removes it. */
export function saveChoice(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // storage blocked
  }
}
