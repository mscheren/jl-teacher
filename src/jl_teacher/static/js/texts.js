// The texts of the interface. The page contains them, see catalogue.py.

/** @typedef {keyof typeof import("../../locales/en.json")} TextKey */

const { lang } = document.documentElement;
const entries = JSON.parse(document.getElementById("texts").textContent);
const plural = new Intl.PluralRules(lang);

/** For dates and times. American English would write the month first. */
export const LOCALE = lang === "en" ? "en-GB" : lang;

function entry(key, values) {
  const found = entries[key];
  return typeof found === "string" ? found : found[plural.select(values.count)];
}

// with a function, because replace() interprets a "$" in a string
const fill = (text, values) => text.replace(/\{(\w+)\}/g, (_, name) => {
  if (values[name] === undefined) throw new Error(`Value missing for {${name}} in: ${text}`);
  return String(values[name]);
});

/**
 * A text of the interface.
 * @param {TextKey} key - The key in the catalogue.
 * @param {Object<string, string|number>} [values] - For the placeholders. `count` selects the plural form.
 * @returns {string} The text.
 * @throws {Error} If a value is missing.
 */
export const t = (key, values = {}) => fill(entry(key, values), values);

/**
 * The parts of a text in which some are marked up, for example as links.
 * @param {TextKey} key - The key in the catalogue.
 * @param {Object<string, string|number>} [values] - As for `t`.
 * @returns {string[]} Every second one is marked, the first one is not.
 * @throws {Error} If a value is missing.
 */
export const parts = (key, values = {}) => entry(key, values).split("|").map((part) => fill(part, values));
