# JL Teacher

Local web app for learning Japanese with a language model of your choice. The same app also runs standalone on Android
phones.

| Function | Purpose |
| --- | --- |
| Kanji Renderer | Renders the Kanji of an image with readings and meanings, plus a chat about it |
| Text Correction | Checks a Japanese text and explains every mistake |
| Conversation Partner | Role play in Japanese by voice or text with spoken answers, and suggestions for what you could say |
| Dictionary | Finds a word by its description, with a definition in Japanese, plus a chat about it |
| Learning Focus | Says what to practise next, based on recent sessions and on photos, texts and sentences of the day |

**Why:** the functions share their sessions, so the mistakes, questions and words of all of them lead to one
recommendation. You choose your level from N5 to N1, which decides
[how the app writes, explains and helps](docs/usage.md#learner-level). The interface is available in nine languages. The
data stays on your devices, except for the requests to the services that you select.

## Setup

Requirements: [uv](https://docs.astral.sh/uv/getting-started/installation/) and an API key of a
[provider](docs/usage.md#providers) for language models. The default is Google Gemini, which has a free quota ([create a
key](https://aistudio.google.com/apikey)).

```bash
uv sync
uv run jl-teacher
```

Open <http://127.0.0.1:5001>. The app asks for language, level and API key at the first start. Alternatively copy
`.env.example`, which describes all variables, to `.env` and set `LLM_API_KEY`.

For the Android app see [android/README.md](android/README.md).

## Local Use

- **Data**: sessions, images and chats are in the SQLite file `DB_PATH`. The settings page writes `settings.json` and
  `secrets.json` to the same folder. `secrets.json` contains the API keys and the login of the cloud storage in plain
  text and can only be read by your user account. On Windows the permissions of the folder apply instead.
- **Other devices**: the app accepts only requests for `localhost` and `127.0.0.1`. `uv run jl-teacher --host 0.0.0.0`
  opens it to the network. **It has no login: everyone in the network can then read, change and delete your sessions and
  use the quota of your API key.** `flask run --host` does not work for this.
- **Options**: `uv run jl-teacher --help` shows all of them, for example for another port.
- **Older version**: before an update changes the structure of the database, the app copies it to `app.db.bak`, which
  replaces the last copy. To go back, stop the app, delete `app.db-wal` and `app.db-shm` if they exist and replace
  `app.db` with the copy. Sessions created after the update are then lost.

## Development

```bash
uv run pre-commit install                 # static checks before every commit
corepack pnpm install                     # once, for the checks of the JavaScript files (Node.js 24)
uv run playwright install chromium        # once, for the browser tests
uv run pytest                             # unit and integration tests
uv run pytest -m e2e --no-cov             # browser tests
```

All commands and the rules of the code are in [AGENTS.md](AGENTS.md). The app itself needs no build step.

## Troubleshooting

- **The quota is exhausted**: see [Gemini Quotas and Terms](docs/usage.md#gemini-quotas-and-terms).
- **A model rejects requests**: "Test connection" on the settings page shows which functions work and what the model
  rejects.
- **No microphone**: browsers offer it only on `localhost`, `127.0.0.1` or with HTTPS, and only if a service for voice
  input is selected.
- **The settings cannot be read**: the app uses `.env` and the defaults. "Start with empty settings" keeps the damaged
  file as `<name>.bak`.
- **The reminder does not come on the desktop**: the app has to run with `uv run jl-teacher`, not with `flask run`.
- **Google Drive asks for the login every week**: publish the OAuth app, see [Google Drive](docs/usage.md#google-drive).
- **Chromium does not start in WSL**: install the missing library with `sudo apt-get install -y libnss3`.

## Data Sources and Licences

- **Kanji details, readings and parts of speech** come from [Jotoba](https://jotoba.de) (free, non-commercial, its terms
  allow "normal use by apps and scripts at a moderate pace"). The data is KANJIDIC2 and JMdict of the [Electronic
  Dictionary Research and Development Group](https://www.edrdg.org/edrdg/licence.html), used under CC BY-SA 4.0 in
  conformance with the group's licence.
- **Japanese definitions** come from the contributors of the [Japanese Wiktionary](https://ja.wiktionary.org) (state of
  2026-12-01), used under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
  `src/jl_teacher/dictionary/definitions.db` is available under the same licence. It contains a selection of the texts
  without markup and without English notes, with readings and spellings added. It is based on the dump of Wikimedia and
  on its [prepared version](https://kaikki.org/jawiktionary/rawdata.html) by kaikki.org.
- **The Kanji of each learner level** are based on the [JLPT resources](https://www.tanos.co.uk/jlpt/) of Jonathan
  Waller (CC BY), as contained in [kanji-data](https://github.com/davidluzgouveia/kanji-data) (MIT). There are no
  official lists.
- **Spoken text** comes from the Microsoft Edge voices through [edge-tts](https://github.com/rany2/edge-tts) (LGPL-3.0).
  This is not an official API of Microsoft and can change or fail at any time.
- **The favicon and the Android icon** use a glyph outline of Noto Serif JP ([SIL Open Font License
  1.1](https://openfontlicense.org)).

## Documentation

| Document | Purpose |
| --- | --- |
| [docs/usage.md](docs/usage.md) | Providers, behaviour of the functions, cloud storage, reminders, privacy |
| [android/README.md](android/README.md) | Build, installation, security and troubleshooting of the Android app |
| [AGENTS.md](AGENTS.md) | Commands, architecture and rules for changes of the code |
| [docs/runbooks/release.md](docs/runbooks/release.md) | Release a version on Google Play and GitHub |
| [docs/runbooks/evaluate-prompts.md](docs/runbooks/evaluate-prompts.md) | Compare the answers of a model |
| [docs/runbooks/update-dictionary.md](docs/runbooks/update-dictionary.md) | Update the Japanese definitions |
| [docs/runbooks/change-icon.md](docs/runbooks/change-icon.md) | Change the icon of the app |
