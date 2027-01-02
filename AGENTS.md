# Rules for Changes

## Commands

```bash
uv run pytest                              # unit and integration tests with coverage, no external requests
uv run pytest -m e2e --no-cov              # browser tests, --headed to watch, --screenshot on --output <dir>
RUN_LIVE_TESTS=1 uv run pytest -m live --no-cov   # real requests to Gemini, Jotoba and Edge TTS
uv run ruff format && uv run ruff check
uv run mypy src tests && uv run pylint src && uv run bandit -c pyproject.toml -r src
uv run python -m scripts.check_project     # catalogues, prompts, .env.example, Android files, dictionary
corepack pnpm check                        # JavaScript: Biome and the types in the comments
uv run --with pillow python scripts/make_test_fixtures.py   # sample images in tests/fixtures
```

All checks have to pass before a commit. `pylint` also requires `Args`, `Returns`, `Yields` and `Raises` in the
docstrings of public functions. Changes of the page also need the browser tests, for the phone in
`tests/e2e/test_mobile_ui.py`. The tools are installed once, see [Development](README.md#development). `checks.yml`
repeats the checks on every push to `main`, `nightly.yml` also runs the browser tests and an Android build.

## Architecture

- **Direction**: `web` → `services` → `llm.assistant` → `llm.client`, and `services` → `repository`. `llm` never imports
  `services`. `repository` contains the SQL, its callers commit, except for the import.
- **Requests to a model** are a `Task` for `Assistant.ask()`. If the answer needs a check with a second request, use
  `Assistant.checked()` with a function that returns a `Review`. Answers in the chat are streamed with
  `Assistant.stream()` and checked with `check_start()` or `check_all()` in `services/questions.py`. Do not write
  another loop.
- **Prompts** are templates in `llm/prompts/<function>/`, never strings in the code. Common parts are in `shared/`.
- **Languages of answers** come from `LanguagePolicy` (`languages` in the templates of system prompts). Do not write the
  name of a language into a prompt if it depends on the learner.
- **Levels of learners**: differences are fields of `LevelProfile` in `levels.py` (`Assistant.level`) and sections of
  `llm/prompts/levels/<level>.j2`, never comparisons with the name of a level. All five templates contain the same
  sections. Structured answers are checked with `services/level_check.py`.
- **Texts for users** are in `locales/`, in Python as `Text("area.name", value=...)`, in templates and JavaScript as
  `t("area.name")`. In Python only `web/` and the learning focus render them. Log messages are English. Errors for users
  are a `UserError`.
- **Services outside** (model, dictionary, speech, storage, secrets, alerts, Android shell) are protocols. Tests replace
  them with the classes in `tests/fakes.py`.
- **Settings** are validated in `config.py` (environment, described in `.env.example`) and `settings_store.py` (settings
  page, every field has a description). Increase `FORMAT_VERSION` in `settings_store.py` with every change of its
  models.
- **Requests in the page** to a model use `createRequests()` from `static/js/running.js`, so that the user can leave the
  session and cancel. Exceptions are the connection test and the reading of photos. The JavaScript modules have no build
  step.
- **Questions to confirm** in the page use `askConfirm()` from `static/js/confirm.js`, never the native `confirm()`.
- **Desktop and Android** share `src/`. `android/` contains only what the browser does on the desktop. Python reaches
  Android through the protocols in `shell.py` and `alerts.py`. Android calls the functions in `static/js/shell.js`.
- **Differences between devices** depend on capabilities (`static/js/device.js`, media queries in `static/mobile.css`),
  never on the platform.

## Prohibitions

- **Definitions of the dictionary are always Japanese.** Without one in the Wiktionary, the model writes it. If the
  level explains in Japanese (`explains_in_japanese` in `levels.py`), entries, new answers in the chat and the words in
  the learning focus never contain another language. Otherwise the model adds an explanation in the language of the
  interface.
- **Kanji meanings** stay English in every interface language. Labels of Japanese content are texts of the interface.
- **Never change, rename or delete a migration** that is in use.
- **Never log** API keys, passwords, tokens or addresses that contain them.
- **Output of a model is untrusted**: check it before it is stored, set it in the page only as `textContent`.
- **No tests of configuration**: neither exact configured values nor the wording of texts and prompts. Validate
  configuration when it is loaded or in `scripts/check_project.py`, and test logic with values of the test.
- **No format conversions without need**: until the first public release, changes of formats may break stored data. Name
  this in the commit message.

## Adding a Function

`uv run mypy src` reports a missing kind only in `web/payloads.py` and `repository/learning.py`.

1. Add its kind to `Kind` in `repository/sessions.py` and the name of new sessions to `PLACEHOLDER_NAMES` in
   `services/titles.py`.
2. Add a table for its content with a migration, a model and a field in `SessionDocument`
   (`repository/document_format.py`) and an entry in `TABLES` (`repository/content_tables.py`). Synchronization, export
   and import then contain it. Increase `FORMAT` in `document_format.py`, so that older versions of the app ask for an
   update.
3. Add the content to `SessionPayload` in `web/payloads.py` and to `repository/learning.py` for the learning focus. Add
   the kind to stored settings in `_upgraded()` in `settings_store.py` and increase `FORMAT_VERSION`.
4. If its sessions take questions, describe them in `QUESTIONS` in `services/questions.py`.
5. Describe it in `static/js/features.js` with the kind as `id`. A kind that is no function, like the impressions, is
   left out there and in `FUNCTIONS` in `repository/sessions.py`.
6. Write a view with `init`, `draw`, `leave` and optionally `start` and register it in `static/js/main.js`.
   `createTextView()` creates the view for one text per session with questions.
7. Mark its sections in `templates/index.html` with `data-start` (start page) and `data-features` (session view), and
   add its texts to every file in `locales/`.

## Adding a Language

Copy `locales/en.json` to `locales/<code>.json` and translate it, including `language.name` (its own name),
`language.prompt_name` (its English name) and `language.prompt_address` (the words that address the learner). The app
offers every file in this folder. The texts outside of the page are in
`android/app/src/main/res/values-<code>/strings.xml`. A language without plural forms or with letters of its own is
added to `WITHOUT_PLURAL` in `catalogue.py` and `SCRIPTS` in `llm/language.py`, and its fonts to `static/app.css`.

## Changing the Database

Add an SQL file with the next number to `migrations/`. `PRAGMA user_version` is the number of the last file applied.

- All missing files run in one transaction, so they contain no `BEGIN` or `COMMIT`.
- Foreign keys are off during the migration and checked at the end. Deleted rows therefore do not delete the rows that
  refer to them.
- SQLite cannot change constraints of an existing table. `0002_open_kinds.sql` shows how to replace the table.
- Test the migration with a filled database of the version before, see `tests/unit/test_db.py`.

## Changing Dependencies

Run `scripts/build_android.sh` after a change: it updates `android/requirements.txt` and builds the wheels for
`pydantic-core`. A new dependency with compiled parts needs an Android wheel, see the troubleshooting in
[android/README.md](android/README.md#troubleshooting).

## Commits

[Conventional commits](https://www.conventionalcommits.org) in one line of lower case, for example `feat: german
interface`. The release notes consist of the types `feat`, `fix` and `perf`. A tag `v*` starts a
[release](docs/runbooks/release.md), so never create one without being asked. The repository is public: check every
change for personal data and keys.
