// Choices of the user in localStorage. If the browser blocks the storage, a choice lasts until the page is reloaded.

/**
 * Read a value.
 * @param {string} key - The name of the choice.
 * @returns {string|null} The value, null if there is none.
 */
export function loadChoice(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

/**
 * Store a value.
 * @param {string} key - The name of the choice.
 * @param {string|null} value - The value, null removes it.
 */
export function saveChoice(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // storage blocked
  }
}
