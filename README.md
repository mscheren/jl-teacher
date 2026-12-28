# JL Teacher

Local Flask web app for learning Japanese. The same app also runs standalone on Android phones, see
[Android Version](#android-version). The start page and the menu in the sidebar offer these functions:

| Function | Purpose |
| --- | --- |
| Kanji Renderer | Renders the Kanji of an image with readings and meanings, plus a chat about it |
| Text Correction | Checks a Japanese text and explains every mistake |
| Conversation Partner | Role play in Japanese by voice or text with spoken answers |
| Dictionary | Finds a word by its description, with a definition in Japanese, plus a chat about it |

The [learning focus](#learning-focus) summarizes what to practise next from the recent sessions and from impressions:
photos, texts and sentences that you come across during the day. It is created on request or as a daily reminder. The
sessions can be [synchronized](#cloud-storage) between several devices.

## Setup

Requirements: [uv](https://docs.astral.sh/uv/getting-started/installation/) (installs Python 3.12 if it is missing), an
API key of a [provider](#providers) for language models and internet access. The default is Google Gemini, which has a
free quota ([create a key](https://aistudio.google.com/apikey)).

```bash
uv sync
```

The app asks for the API key at the first start, see [Settings](#settings). Alternatively set it in a file:
`cp .env.example .env`, then set `LLM_API_KEY`. `.env.example` describes all settings and contains their defaults.

## Run

```bash
uv run jl-teacher                 # shortcut for: uv run flask --app jl_teacher run --port 5001
uv run jl-teacher --port 5002     # other options: --host, --debug (auto-reload)
```

Open <http://127.0.0.1:5001>. All sessions with their images and chat messages are stored in the SQLite file set by
`DB_PATH` (default `data/app.db`).

The app accepts only requests for `localhost` and `127.0.0.1`. To use it from another device, start it with
`uv run jl-teacher --host 0.0.0.0`. **It has no login: everyone in the network can then read, change and delete your
sessions and use the quota of your API key.** Do this only in a network you trust. `flask run --host` does not work for
this.

An update of the app can change the structure of the database. The app then first copies it to `app.db.bak` in the
same folder, which replaces the last copy. To go back to an older version of the app, stop the app, delete
`app.db-wal` and `app.db-shm` if they exist and replace `app.db` with the copy. Sessions created after the update are
then lost.

## Settings

"Settings" in the sidebar contains the provider, its address and API key, the models, the reasoning effort and the
options of the [learning focus](#learning-focus). Changes apply at once.

- **Order**: a value from this page takes precedence over `.env`, and `.env` over the default. An empty field uses the
  value that is shown in grey. Every provider keeps its own values. Values from `.env` only apply to the provider that
  `LLM_BASE_URL` belongs to. "Reset" removes all keys and values that were entered on this page.
- **Files**: `settings.json` and `secrets.json` in the folder of the database. `secrets.json` contains the keys and the
  login of the [cloud storage](#cloud-storage) in plain text and can only be read by your user account. On Windows the
  permissions of the folder apply instead. Neither file is part of the export.
- **Key and address**: a key is only used for the host for which it was entered. After a change of the host the key has
  to be entered again. Addresses with `http://` are only possible in the local network.
- **Android**: the keys are encrypted with the Android Keystore instead of being stored in `secrets.json`.
- **Access**: the page works only on the computer that runs the app, at `127.0.0.1` or `localhost`, also with `--host`.
- **Language**: the interface is available in English and German. The Android app starts with the language of the phone,
  which it reads once at the start. New titles of images and learning focuses follow the setting, Japanese content stays
  Japanese.
- **Damaged file**: the app then uses `.env` and the defaults, and the page shows the reason. "Start with empty
  settings" renames the file to `<name>.bak`.

### Providers

The app uses the OpenAI-compatible interface (Chat Completions) of the providers. The selection fills in the address
and a default model, and both can be changed. Only Gemini is tested with the real service.

| Provider | Notes |
| --- | --- |
| Google Gemini | Free quota, see [Gemini Quotas and Terms](#gemini-quotas-and-terms) |
| OpenAI | |
| Azure / Microsoft Foundry | The model is the name of your deployment |
| Amazon Bedrock | Only models with Chat Completions, not Claude and Nova. Requests can take up to 150 seconds |
| Claude API | Anthropic intends this interface for tests and comparisons. The reasoning effort is ignored |
| Other | Every service with this interface, for example OpenRouter, Mistral, Groq, Ollama or LM Studio |

If a model rejects the temperature, the reasoning effort or the format of structured answers, the app repeats the
request without it and remembers this until it ends. Without an enforced format, the schema of the answer is part of the
prompt, and mistakes are more likely.

"Test connection" sends a small request per function with the values of the form, also before they are saved. It shows
which functions work and finds out what the model rejects, so that later requests need no repetition.

The model has to support images for the Kanji Renderer.

### Voice Input Services

The service for voice input is independent of the provider for the language model. "Automatic" selects the one that
fits the provider. The key of the language model is used if both have the same host.

| Service | Selected automatically for | Notes |
| --- | --- | --- |
| Gemini Transcribe | Google Gemini | Keeps most mistakes of the speaker. Free tier: 300 recordings per day |
| OpenAI-compatible | OpenAI | Every service with `audio/transcriptions`. Can correct mistakes of the speaker silently |
| Off | All others | The microphone is hidden, texts are entered with the keyboard |

A mistake that the service corrects silently does not show up in the text correction.

## Usage

### All Functions

- **Menu**: choose a function on the start page or in the sidebar. The list below the menu shows the sessions of the
  open function. The app name leads back to the start page.
- **Names**: a new session is named after its first content until you rename it yourself (pencil icon or double click).
- **Running requests**: you can open another session or function while an image, a text or a question is processed. The
  result is there when you return. If the request fails, a message appears, and a text that was not stored is back in
  the input when you return. Reloading or closing the page can lose a running request and a returned text.
- **Cancel**: every running request has a Cancel button, except the reading of a photo for the learning focus. Text and
  images that were not stored return to the input. A question that is already in the chat stays there without an answer.
  The request can still count towards the quota.
- **Try again**: if the last question of a chat has no answer, for example after an error, this button requests the
  answer again. The question is not stored a second time. Each repetition counts towards the quota.
- **Length**: a text for correction can have up to 2000 characters, a question 4000, a message in a conversation 1000, a
  description for the dictionary 500, an impression 2000 and its note 500. A longer text is not sent and stays in the
  input.
- **Dark mode**: follows the system setting. The sun/moon button next to the app name switches the theme. The choice
  is kept in the browser, and switching back to the system theme follows the system again.
- **Sidebar width**: drag the right edge of the sidebar (200 px to 520 px, at most half the window), or focus it
  with Tab and use the arrow keys. A double click restores the default width. The width is kept in the browser.
- **Export and import**: "Export sessions" on the start page saves all sessions with images and chats, and the
  impressions, as one file, for example as a backup or for another device. The file is not encrypted. It contains
  neither the API key nor settings. "Import sessions" adds the sessions of such a file, also from an older version of
  the app. Nothing is replaced or deleted. Sessions that already exist are skipped, even if they were continued on the
  other device. They are recognized by an id that a session keeps on all devices.
- **Phones and touch screens**: narrow windows show the sidebar in a drawer (menu button) and everything in one column.

### Kanji Renderer

- **Image**: drag and drop, paste (Ctrl+V outside the chat input) or select an image (PNG, JPEG, WebP), on touch
  devices also with the camera. Each analysis holds exactly one render, another image replaces it after a confirmation.
  Large images are scaled down in the browser to about 4 megapixels before the upload.
- **Name**: the transcribed text (first 30 characters, e.g. 往人), for an image without Kanji the model's description
  of it, and after a first chat message an LLM title that includes the Kanji asked about.
- **Determinism**: the recognition runs with temperature 0 and a fixed JSON schema. An analysis stores its render, so
  reopening it or uploading the same image again shows the same result. The same image in another analysis is recognized
  anew. Images without Japanese Kanji show "No Kanji found."
- **Writing direction**: horizontal text, vertical text (columns top to bottom, right to left) and mixed layouts
  are transcribed in reading order and always displayed as left-to-right lines (one line per row or column).
- **Kanji details** (hover box, on touch devices a sheet after a tap): meanings, on'yomi and kun'yomi come from the
  [Jotoba](https://jotoba.de) dictionary (one request per 10 distinct Kanji, at most `DICTIONARY_MAX_KANJI` per render).
  If Jotoba has no entry or cannot be reached, the model's data is shown instead. The details always name their source.
- **Chat**: ask about the image in English or Japanese. Paste, drop or attach images (up to 4 per message). On touch
  devices Enter writes a new line and the button sends. The model always sees the analysed image and the images of the
  current question, older images only up to 14 MB in total, the newest first.

### Text Correction

- **Text**: write or paste a text in Japanese. Each analysis holds exactly one text and is named
  after its first 30 characters.
- **Dictation**: the microphone button starts a recording (at most 2 minutes), press the button again to stop it. The
  recognized text is inserted at the cursor, so you can dictate in parts and change the text before you check it. The
  recognition can correct mistakes on its own, which then do not show up in the correction.
- **Corrections**: the text is shown as you wrote it. Errors are crossed out in red with the correction in green.
  Phrases that are correct but unnatural have a dotted underline, with the suggestion in amber.
- **Explanations** (hover, focus or click, on touch devices a sheet after a tap): what is wrong and why, in Japanese.
- **Summary**: a short summary in Japanese. A text without errors always gets `間違いは見つかりませんでした。`, followed by
  a summary of the suggestions if there are any.
- **Other languages**: a text that is not recognizable as Japanese is rejected and can be changed and sent again. A text
  without any Japanese characters (also romaji) is rejected without a request to the model.
- **Questions**: ask about the corrections in English or Japanese. The answers are always in Japanese and can contain
  mistakes.
- **Checks**: the model returns the corrected text and a list of edits. The app places the edits in your text and
  compares the result with the corrected text. If they differ, the correction is requested once more. Edits that still
  contradict the corrected text are left out. Explanations come from the model and can contain mistakes.

### Conversation Partner

- **Voice input**: press the microphone button, speak, and press it again (at most 2 minutes). The recognized text can
  be changed before you send it, or recorded again. "Send automatically" sends it without this step. Playback stops
  during a recording.
- **Text input**: the keyboard button switches to it, the microphone button back. Both choices are kept in the browser.
- **Situation**: start with any sentence in Japanese, e.g. `すみません、注文お願いします。` The model infers the situation
  and takes the matching role, which is shown above the messages. The situation becomes the name of the conversation.
- **Answers**: always in Japanese and in the role, without corrections. Input that is not Japanese is answered with
  `すみません、よく分かりません。日本語でお願いします。` Text without any Japanese characters is not sent to the model.
- **Audio**: every answer is shown and played at once. The button next to a message plays it again or stops it.
- **Voices**: choose the voice of your partner on the start page (with samples) or in the conversation. Your own
  messages are spoken by the other voice. The choice is kept in the browser.
- **Failures**: if the model fails, nothing is stored and your text returns to the input. If only the audio fails, the
  conversation continues without it.
- **Recognition**: the [service](#voice-input-services) writes down what it hears in any language. Gemini Transcribe
  keeps many mistakes, but corrects some of them. Other services can correct more, so check the text if a mistake
  matters.
- **Microphone**: browsers offer it only on `localhost` and `127.0.0.1` or with HTTPS, so not when the app is opened
  from another device with `--host`.
- **Data**: a recording is sent once to the service for voice input and not stored by the app. Gemini is asked not to
  store it (`store: false`), for other services their terms apply. The text of a message is sent to Microsoft Edge TTS
  when it is played. This audio is generated on request and kept only in the browser cache.

### Dictionary

- **Description**: describe a word or an expression in Japanese or English, by keyboard or microphone, or enter the word
  itself, also inflected or in Latin letters. Each session holds one search and is named after the word.
- **Entries**: the word that fits best with its reading, part of speech, definitions and an example, and up to two other
  words that fit as well. Everything about a word is in Japanese.
- **Definitions** come from the Japanese Wiktionary, which is part of the app, and are shown unchanged. The model only
  finds the word. If the Wiktionary has no definition, the model writes one. Every entry names its source.
- **Mistakes**: volunteers write the Wiktionary, and for a few words it does not tell which meaning belongs to which
  spelling. Definitions and examples of the model can contain mistakes.
- **Check**: the reading and the part of speech come from [Jotoba](https://jotoba.de). An entry says so if Jotoba does
  not know the word or cannot be reached.
- **Model**: the search and the questions use the model for the chat, see "Advanced" in the settings.
- **Questions**: ask about the words in English or Japanese. The answers are short and always in Japanese. They appear
  as a whole, because an answer with words of another language is requested once more and never shown.

### Learning Focus

"Learning Focus" in the sidebar shows what to practise next: a few points with the reason, an example, an exercise and
links to the sessions they come from. It also collects **impressions**: things that you see or hear during the day and
want to learn.

- **Add an impression**: on this page or on the start page, take or choose a photo, drop or paste an image, write a
  text, or speak. Photos are stored at once and then read with one request to the model. If this fails, for example
  without a network, "Try again" on this page repeats it. Opening the page also reads such photos.
- **On Android**: "Share" in other apps, for example the gallery or the browser, offers JL Teacher. The app shows the
  photo or text and stores it after "Add". Photos in the format HEIC are not supported.
- **Text and note**: open an impression to correct its text or to add a note about the situation, for example "waiter in
  a ramen shop". The note helps the model to work out what was said if the text was misheard.
- **Use**: "Create now" and the schedule turn waiting impressions into points, which are always in Japanese. One point
  is reserved for them. An impression is used once. "Practise again" or a changed text or note lets it wait again. It is
  marked as "Not used" and no longer offered after three summaries that used none of their impressions.
- **Privacy**: photos are sent to the provider of the language model, recordings to the service for speech recognition.
  Ask before you photograph or record other people. In some countries recording a conversation without consent is an
  offence. To add something you heard, repeat it yourself.

The summary:

- **Create now**: sends one request with excerpts of your latest sessions to the language model: corrected passages,
  what you said in conversations, recognized text and your questions, but no images. The request is limited to about
  12,000 characters, the newest sessions first, 3,000 more for up to 20 words from the dictionary and 4,000 more for up
  to 10 impressions. Up to two photos that were not read yet are read before, with one request each. If neither the
  sessions nor the language have changed since the last focus and no impression waits, no summary is requested.
- **Words from the dictionary** are only explained in Japanese, whatever the language of the interface is. The model
  chooses the words and writes an exercise in Japanese, the app adds the stored entry. If another point names such a
  word in another language, the app shows the stored correction and entry instead.
- **Options** ("Settings", "Details of the summary"): period (default 7 days with at most 20 sessions), functions,
  number of points and your learning goal. The summary has the language of the interface. The model and the effort are
  part of "Advanced".
- **Without the model**: if the request fails, the app shows the most frequent corrections, waiting impressions and the
  latest sessions and words instead. The impressions keep waiting. "Create now" replaces them later.
- **History**: earlier results stay available. They contain quotes from your sessions, also after a session was deleted.
  The export contains them, the import ignores them.
- **Schedule**: "Create a summary automatically" in the settings, off by default. Every run sends one request to the
  provider, and up to two more for photos that were not read yet. The time is the local time of the device, also after a
  change of the time zone. With "Skip without new sessions" days on which nothing has changed and no impression waits
  are left out. The settings only apply to this device.
- **On the desktop**: the summary is created while the app runs, or when it is started later on the same day. Missed
  summaries of earlier days are left out. "New" in the sidebar and a link on the start page point to the result. There
  are no notifications of the operating system. This needs `uv run jl-teacher`, not `flask run`.
- **On Android**: the summary and the notifications also work while the app is closed. Alerts have their own times and
  show the summary of the day. See [Reminders](android/README.md#reminders).

### Cloud Storage

"Cloud storage" on the settings page keeps the sessions the same on several devices. It is off by default.

**Setup**: select a storage, enter its data and press "Connect". The app shows how many sessions are on this device and
in the storage before it starts. Nothing is deleted by the first synchronization, and the database is copied to
`app.db.before-sync.bak` before. Connect the same storage on every device.

| Storage | Data | Available on |
| --- | --- | --- |
| Folder on this computer | Path of an existing folder, for example in the folder of OneDrive or Dropbox | Desktop |
| Google Drive | Own OAuth client, see [Google Drive](#google-drive) | Desktop, Android |
| Nextcloud | Address of the server, user name and app password | Desktop, Android |
| WebDAV | Address of a folder on the server, user name and password | Desktop, Android |

- **What is transferred**: all sessions with images and chats, and the impressions. A photo follows after it was read.
  Whether an impression was used is stored per device. The files are **not encrypted**, so the provider of the storage
  can read them. API keys, settings and the learning focus stay on the device.
- **When**: at the start of the app, 30 seconds after the last change, before a learning focus is created and with
  "Synchronize now". After an error the app tries again every 5 minutes. The sidebar shows the state.
- **Changes on two devices**: if a session was changed on two devices before they synchronized, the newer version keeps
  the session and the other one becomes a session of its own. Nothing is lost.
- **Deleted sessions** are deleted on all devices. If more than 5 sessions and more than 20 % of all sessions would be
  deleted at once, the app asks before. "Restore" brings them back. The images of a deleted session stay in the storage
  for about a day.
- **Deleted files**: files that are missing in the storage are uploaded again. They do not delete a session.
- **Disconnect** keeps the sessions on the device and the files in the storage. "Delete cloud data" removes the files of
  the app. Disconnect all other devices first, because they upload their sessions again.
- **Different versions of the app**: sessions of a newer version are left out until the app is updated.
- The section is only available on the computer that runs the app, not on other devices in the network.

#### Google Drive

The app has no access to Google of its own. You create an OAuth client once and use it on all your devices:

1. [Create a project](https://console.cloud.google.com/projectcreate) in the Google Cloud Console.
2. [Activate the Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com) for the project.
3. [Set up the consent screen](https://console.cloud.google.com/auth/overview) and publish the app under "Audience". In
   the state "Testing" the login ends after 7 days.
4. [Create a client](https://console.cloud.google.com/auth/clients) of type "Desktop app" and download its JSON file.
5. Select the file on the settings page, press "Sign in with Google" and agree. Then press "Connect".

- **Access**: the app only sees the files that it created itself (scope `drive.file`). They are in the visible folder
  "JL Teacher". You can move or rename the folder.
- **Same client on every device**: the app does not see the files of another client. With a new client it creates a new
  folder and uploads everything again.
- **Client secret and login** are stored like the API keys, see [Settings](#settings). "Disconnect" and "Reset" remove
  them. To withdraw the access completely, remove the app in the
  [Google account](https://myaccount.google.com/connections).
- **On Android** the login opens in the browser, see [Cloud Storage](android/README.md#cloud-storage).
- **"Sign in again"** appears if the login was withdrawn or not used for six months.

#### Nextcloud and WebDAV

- **App password** (Nextcloud): create one in the personal settings of Nextcloud under "Security". It is needed with
  two-factor login, and it can be withdrawn for a single device.
- **User name** (Nextcloud): the one in the WebDAV address, which the settings of the "Files" page show. It can differ
  from the email address for the login.
- **Folder**: for Nextcloud "JL Teacher" in the main folder. For other servers the address contains it. The app creates
  the folder, but not the one above it. It should only be used by the app.
- **Requirements**: the login method "Basic" and `https://` with a valid certificate. `http://` is only possible in the
  local network, because the password is not encrypted there.
- **The password** is stored like the API keys, see [Settings](#settings). For a new password disconnect the storage and
  connect it again.
- Tested with the server WsgiDAV and with simulated answers of Nextcloud, not with a real Nextcloud.

## Gemini Quotas and Terms

- **Quotas**: they apply per Google project and are shared by all apps that use a key of this project. Daily quotas
  start again at midnight Pacific time.
- **Overload**: if Gemini is overloaded, the app repeats the request up to 5 times.
- **Time limit**: a request ends with an error after 60 seconds, including its repetitions. If Gemini asks the app to
  wait longer, the error appears at once. Corrections, questions about them and conversations sometimes need a second
  request, which has its own limit. A chat answer that has started is only ended if it pauses for more than 30 to 60
  seconds.
- **Giving the app to others**: the [terms](https://aistudio.google.com/docs/terms) require the paid tier for apps that
  are made available to users in the European Economic Area, Switzerland or the United Kingdom, and a minimum age
  of 18.

## Development

```bash
uv run pytest                      # unit and integration tests with coverage (fake LLM, no API calls)
RUN_LIVE_TESTS=1 uv run pytest -m live --no-cov   # smoke tests against Gemini, Jotoba and Edge TTS
uv run pytest -m e2e --no-cov      # browser tests (Playwright, headless Chromium, fake LLM, no API calls)
uv run --with pillow python scripts/make_test_fixtures.py   # regenerate the sample images in tests/fixtures
uv run python -m scripts.evaluate_prompts   # compare answers of the model with expected results, see below
uv run ruff format && uv run ruff check
uv run mypy src tests && uv run pylint src && uv run bandit -c pyproject.toml -r src
uv run python -m scripts.check_project      # .env.example, Android and other files that depend on each other
corepack pnpm check                # JavaScript: Biome and the types in the comments (tsc)
```

The browser tests need Chromium once: `uv run playwright install chromium`. On a bare Linux/WSL system Chromium
also needs the system library libnss3 (`sudo apt-get install -y libnss3`).
Add `--headed` to watch a run, or `--screenshot on --output <dir>` to keep a screenshot per test.

The checks of the JavaScript files need [Node.js](https://nodejs.org) 24 with Corepack and once
`corepack pnpm install`. The app itself needs neither Node.js nor a build step.

`uv run pre-commit install` sets up a Git hook that runs the formatting and the static checks before every commit.

GitHub Actions runs the checks without API keys:

| Workflow | Start | Content |
| --- | --- | --- |
| `checks.yml` | Push to `main` | Static checks, unit and integration tests |
| `nightly.yml` | Every night after a change, or by hand | The same, browser tests, debug build for Android |
| `release.yml` | Tag `v*` | All tests and a [release](android/README.md#release) on Google Play and GitHub |

### Evaluating Prompts and Models

`scripts/evaluate_prompts.py` shows the effect of a change of a prompt, a model or the reasoning effort. It sends the
samples from `scripts/evaluation_samples.py` one after another and prints which answers match the expected results.

```bash
uv run python -m scripts.evaluate_prompts         # only shows the number of requests
uv run python -m scripts.evaluate_prompts --yes   # sends them, with the settings from .env
uv run python -m scripts.evaluate_prompts --function correction --model gemini-3.5-flash-lite --effort low --yes
uv run python -m scripts.evaluate_prompts --function focus --language de --yes
```

- A run takes at least one request per sample from the quota of the API key. It stops when the quota is exhausted.
- Answers vary. `--repeat 3` sends every sample three times.
- The time per request includes retries if the API is overloaded.
- Nothing is stored in the database.

### Adding a Function

1. Add its kind to `Kind` and `DEFAULT_NAMES` in `repository/sessions.py`.
2. Add tables for its content with a migration, see [Changing the Database](#changing-the-database).
   Synchronization needs a model and a field in `SessionDocument` (`document_format.py`) and an entry in `TABLES`
   (`content_tables.py`), all in `repository/`. Export and import then contain it as well.
3. Add its content to `SessionPayload` and `session_payload()` in `web/payloads.py`, and what the learning focus should
   know about it to `repository/learning.py`. Add it to the stored functions of the learning focus in `_upgraded()` in
   `settings_store.py` and increase `FORMAT_VERSION`.
   `uv run mypy src` reports the places that lack the new kind.
4. If its sessions take questions, describe them in `QUESTIONS` in `services/questions.py`.
   Without an entry, messages are answered with 404.
5. Describe it in `static/js/features.js` with the kind as `id`. A kind that is no function, like the impressions, is
   left out there and in `FUNCTIONS` in `repository/sessions.py`.
6. Write a view with `init`, `draw`, `leave` and optionally `start` and register it in `static/js/main.js`. Send its
   requests to the model with `createRequests()` from `static/js/running.js`, so that the user can leave the session.
   `createTextView()` from `static/js/text-view.js` creates the view for one text per session with questions.
7. Mark its sections in `templates/index.html` with `data-start` (start page) and `data-features` (session view).
   The texts belong into every file in `locales/` and are used with `t("area.name")`, in templates and in
   JavaScript (`static/js/texts.js`). Errors for users carry `Text("area.name", value=...)`, and `web/responses.py`
   translates them.

### Adding a Language

Copy `locales/en.json` to `locales/<code>.json` and translate it, including `language.name`. The app offers every file
in this folder. `uv run python -m scripts.check_project` reports missing keys, placeholders and plural forms. The texts
outside of the page are in `android/app/src/main/res/values-<code>/strings.xml`.

### Changing the Database

Add an SQL file with the next number to `src/jl_teacher/migrations/`. The app applies all missing files when it starts,
to new and to existing databases. `PRAGMA user_version` is the number of the last file applied.

- Never change, rename or delete a file that is already in use. Correct it with a further file.
- All missing files run in one transaction, so they contain no `BEGIN` or `COMMIT`. If one fails, the database stays
  unchanged and the app does not start.
- Foreign keys are off during the migration and checked at the end. Deleted rows therefore do not delete the rows that
  refer to them.
- SQLite cannot change constraints of an existing table. `0002_open_kinds.sql` shows how to replace the table.
- Test the migration with a filled database of the version before, see `tests/unit/test_db.py`.

## Android Version

`android/` builds a standalone app: the Python package from `src/` runs on the phone, the UI is the same page in a
WebView. Every phone has its own database and needs its own API key. Setup, build, release and installation:
[android/README.md](android/README.md).

```bash
scripts/build_android.sh          # signed release APK for phones
scripts/build_android.sh bundle   # signed App Bundle for Google Play
scripts/build_android.sh debug    # debug APK, also for the emulator
```

Desktop and Android use the same Python package and the same frontend. A change in `src/` reaches both apps with the
next build, without changes in `android/`.

- Functions go into `src/jl_teacher`, never into `android/`. `android/` contains only what the browser does on the
  desktop: start-up, file chooser, saving the export, share menu, microphone permission, encryption of the API key,
  alarms and notifications, links and back button.
- Differences between devices depend on capabilities, not on the platform: media queries in `static/mobile.css` and the
  checks in `static/js/device.js` (window width, `pointer: coarse`, `hover: hover`). Differences in the backend come
  from `mobile.py`: the access token in `Settings`, the store for secrets and the alerts.
- Python uses functions of Android only through the protocols in `src/jl_teacher/shell.py` and `alerts.py`, implemented
  in `Shell.kt`, `SecretVault.kt` and `Alerts.kt`.
- The Android app calls functions of `window.jlTeacher` (`static/js/shell.js`), for example `back()` for the back
  button, `pause()` when it goes to the background and `share()` for content of other apps.
- After a dependency change, run `scripts/build_android.sh`: it updates `android/requirements.txt` and builds the
  `pydantic-core` wheels for a new version. New runtime dependencies with compiled parts need an Android wheel or a pure
  Python version (see the troubleshooting in `android/README.md`).
- Test changes to the UI with the desktop and the phone browser tests (`tests/e2e/test_mobile_ui.py`, Pixel 7
  emulation).

## Structure

| Path | Purpose |
| --- | --- |
| `src/jl_teacher/config.py` | Settings from `.env`. `settings_merge.py` adds the ones from the UI |
| `src/jl_teacher/settings_store.py`, `secret_store.py` | Files with the settings and the API keys from the UI |
| `src/jl_teacher/runtime.py` | Current settings and clients, replaceable while the app runs |
| `src/jl_teacher/cli.py` | `jl-teacher` console command |
| `src/jl_teacher/mobile.py`, `shell.py` | Entry point for the Android app, functions of Android that Python uses |
| `src/jl_teacher/reminder_thread.py`, `alerts.py` | Scheduled learning focus on the desktop and on Android |
| `src/jl_teacher/db.py`, `migrations/` | SQLite connection, versions of the database structure |
| `src/jl_teacher/repository/` | Data access for sessions and their content, the learning focus and its schedule |
| `src/jl_teacher/images.py`, `audio.py` | Upload validation of images and recordings (magic bytes, size) |
| `src/jl_teacher/kana.py` | Kana and Kanji character helpers, check for Japanese text |
| `src/jl_teacher/dictionary/` | Jotoba client for Kanji and words, shipped Japanese definitions |
| `src/jl_teacher/llm/` | Client, prompts and response schemas per function (fake client: `tests/fakes.py`) |
| `src/jl_teacher/speech/` | Text to speech with Edge TTS, services for speech to text |
| `src/jl_teacher/services/` | Image recognition, correction, conversation, chat, learning focus, settings and others |
| `src/jl_teacher/services/sync*.py` | Synchronization of the sessions with a storage that several devices use |
| `src/jl_teacher/services/drive_login.py` | Login at Google Drive, from the client to the account |
| `src/jl_teacher/services/synchronizer.py` | Runs the synchronization in the background, state for the UI |
| `src/jl_teacher/storage/` | Cloud storages: folder of the computer, Google Drive with its login, WebDAV |
| `src/jl_teacher/web/` | Flask blueprints (page, sessions, one or more per function), JSON payloads, cancelling |
| `src/jl_teacher/catalogue.py`, `locales/` | Texts of the interface |
| `src/jl_teacher/templates/`, `static/` | Single page UI (vanilla JavaScript modules) |
| `src/jl_teacher/static/js/features.js`, `router.js`, `menu.js` | Functions, addresses, menu and start page |
| `src/jl_teacher/static/js/main.js`, `*-view.js` | App wiring, one view per function |
| `src/jl_teacher/static/js/focus-view.js`, `focus-hint.js` | Page of the learning focus, hint at a new one |
| `src/jl_teacher/static/js/capture-bar.js`, `impression-*.js` | Input, list and page of the impressions |
| `src/jl_teacher/static/js/share-sheet.js` | Content from the share menu of Android |
| `src/jl_teacher/static/js/photo-reader.js` | Reads the photos of impressions one after another |
| `src/jl_teacher/static/js/settings-*.js`, `form.js` | Settings page, form fields with error messages |
| `src/jl_teacher/static/js/sync-state.js` | State of the synchronization in the sidebar, sessions that it changed |
| `src/jl_teacher/static/js/running.js` | State of running and failed requests per session, shared by all views |
| `src/jl_teacher/static/js/player.js`, `voices.js` | Playback of spoken text, choice of the voice |
| `src/jl_teacher/static/js/api.js`, `api-impressions.js`, `http.js` | Functions of the JSON API, requests and their errors |
| `src/jl_teacher/static/js/text-form.js` | Input of a text by keyboard or voice |
| `src/jl_teacher/static/js/voice-bar.js`, `recorder.js` | Voice input, used by `text-form.js` and the conversation |
| `src/jl_teacher/repository/transfer.py`, `web/transfer.py` | Export and import of all sessions |
| `src/jl_teacher/repository/documents.py`, `document_format.py` | Sessions as documents without local ids |
| `src/jl_teacher/repository/validation.py` | Checks for sessions from outside |
| `src/jl_teacher/static/js/shell.js` | Functions that the Android app calls |
| `src/jl_teacher/static/mobile.css` | Phone layout and touch input |
| `android/` | Android shell (Kotlin, Gradle), see `android/README.md` |
| `android/requirements.txt` | Locked versions for the Android app, generated from `uv.lock` |
| `android/fastlane/`, `android/Gemfile` | Delivery through Google Play |
| `scripts/build_android.sh`, `build_android_wheels.sh` | Android build, `pydantic-core` wheels for Android |
| `scripts/check_release.py`, `play_notes.py`, `cliff.toml` | Check of the tag and release notes for a release |
| `.github/` | Workflows for checks and releases |
| `scripts/evaluate_prompts.py`, `evaluation_*.py` | Evaluation of prompts and models with fixed samples |
| `scripts/build_dictionary.py`, `kana_spellings.py` | Creates the file with the Japanese definitions |
| `scripts/make_android_icon.py` | Generates the Android icon and the favicon, see `android/README.md` |
| `package.json`, `tsconfig.json` | Checks of the JavaScript files |
| `tests/unit/`, `integration/`, `e2e/` | Tests of modules, of the API (also live) and in the browser |

## Data Sources and Licences

Kanji details and the readings and parts of speech of words are retrieved from [Jotoba](https://jotoba.de) (free,
non-commercial, its terms allow "normal use by apps and scripts at a moderate pace"). The data is KANJIDIC2 and JMdict
of the
[Electronic Dictionary Research and Development Group](https://www.edrdg.org/edrdg/licence.html), used under
CC BY-SA 4.0 in conformance with the group's licence.

Japanese definitions come from the contributors of the [Japanese Wiktionary](https://ja.wiktionary.org) (state of
2026-12-01), used under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
`src/jl_teacher/dictionary/definitions.db` is available under the same licence. It contains a selection of the texts
without markup and without English notes, with readings and spellings added. It is based on the dump of Wikimedia and on
its [prepared version](https://kaikki.org/jawiktionary/rawdata.html) by kaikki.org. To update it, download both files and
run `scripts/build_dictionary.py`, which describes them. Every update adds about 6 MB to the repository.

Spoken text comes from the Microsoft Edge voices through [edge-tts](https://github.com/rany2/edge-tts) (LGPL-3.0). This
is not an official API of Microsoft and can change or fail at any time.

The favicon and the Android icon use a glyph outline of Noto Serif JP
([SIL Open Font License 1.1](https://openfontlicense.org)).
