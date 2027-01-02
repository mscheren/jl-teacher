# Usage

What the page does not say about the functions: which data goes where, how results come about, and limits.

## Settings

- **Order**: a value from the settings page takes precedence over `.env`, and `.env` over the default. Every provider
  keeps its own values. Values from `.env` only apply to the provider that `LLM_BASE_URL` belongs to.
- **Key and address**: a key is only used for the host for which it was entered. After a change of the host it has to be
  entered again. Addresses with `http://` are only possible in the local network.
- **Access**: the settings page and the cloud storage can only be used on the computer that runs the app, also with
  `--host`.
- **Android**: the keys are encrypted with the Android Keystore. The app starts with the language of the phone.
- **Language**: new titles of images and new learning focuses have the language of the app, at N5 and N4 also
  explanations and translations. Existing ones do not change, and Japanese content stays Japanese. The meanings of Kanji
  are always in English.
- **Learner level**: see [Learner Level](#learner-level).
- **Fields of the files**: `settings.json` is described by the models in `src/jl_teacher/settings_store.py`.

## Learner Level

The levels are the ones of the [JLPT](https://www.jlpt.jp/e/about/levelsummary.html). A change applies to new content,
stored sessions stay as they are.

| Level | Explanations and answers in chats | Kanji in new texts | Help for Japanese sentences |
| --- | --- | --- | --- |
| N5 | Language of the app, one point at a time | N5 | Translation |
| N4 | Language of the app, with Japanese grammar terms | Up to N4 | Translation after a tap |
| N3 | Easy Japanese | Up to N3 | Easier wording after a tap |
| N2 | Japanese | All | None |
| N1 | Demanding Japanese, with nuance and register | All | None |

- **Text Correction**: at N5 the first three corrections are open, errors before suggestions, and the others follow
  after a tap. Unnatural phrases are a topic from N4 on, style and nuance at N1.
- **Conversation Partner**: sentences get longer and questions more open with each level. The partner speaks more slowly
  up to N3 and faster at N1. At N5 there are complete answers to choose from, at N4 keywords.
- **Dictionary**: at N5 and N4 the entry has an explanation in the language of the app, at N3 one in easy Japanese, at
  N1 one about nuance, in addition to the definition. At N2 there is only the definition.
- **Kanji Renderer**: readings are in Hiragana at N5 and N4, and hidden until a tap at N1.
- **Learning Focus**: the level decides what goes first and how the exercises look. Up to N3 they have a solution. The
  focus itself is in the language of the app at every level.
- **Translations** are left out if the app is in Japanese.
- **Kanji above the level** are written in Kana. The app checks this and requests an answer once more if it fails. A few
  can remain, for example in names. Answers in chats, definitions from the Wiktionary, words and grammar are not
  checked.

## Providers

The app uses the OpenAI-compatible interface (Chat Completions). Only Gemini is tested with the real service.

| Provider | Notes |
| --- | --- |
| Google Gemini | Free quota, see [Gemini Quotas and Terms](#gemini-quotas-and-terms) |
| OpenAI | |
| Azure / Microsoft Foundry | The model is the name of your deployment |
| Amazon Bedrock | Only models with Chat Completions, not Claude and Nova. Requests can take longer |
| Claude API | Anthropic intends this interface for tests and comparisons. The reasoning effort is ignored |
| Other | Every service with this interface, for example OpenRouter, Mistral, Groq, Ollama or LM Studio |

- The model has to support images for the Kanji Renderer and for photos.
- If a model rejects the temperature, the reasoning effort or the format of structured answers, the app repeats the
  request without it and remembers this until it ends. Without an enforced format mistakes are more likely.
- A cancelled request can still count towards the quota.

### Voice Input

The service for voice input is independent of the provider. The key of the language model is used if both have the same
host.

| Service | Selected automatically for | Notes |
| --- | --- | --- |
| Gemini Transcribe | Google Gemini | Keeps most mistakes of the speaker |
| OpenAI-compatible | OpenAI | Every service with `audio/transcriptions`. Can correct mistakes of the speaker |
| Off | All others | The microphone is hidden |

A mistake that the service corrects silently does not show up in the text correction.

### Gemini Quotas and Terms

- **Quotas** apply per Google project and are shared by all apps that use a key of this project. Daily quotas start
  again at midnight Pacific time. The current ones are in [Google AI Studio](https://aistudio.google.com/rate-limit).
- **Overload and time limit**: the app repeats a request if Gemini is overloaded, and gives up after about a minute.
  Corrections, questions about them, searches and conversations sometimes need a second request.
- **Giving the app to others**: the [terms](https://aistudio.google.com/docs/terms) require the paid tier for apps that
  are made available to users in the European Economic Area, Switzerland or the United Kingdom, and a minimum age of 18.

## Data and Privacy

| Data | Sent to |
| --- | --- |
| Images, texts, questions, requests to the Answer Assistant, photos of impressions | Provider of the language model |
| Your name, profession and learning goal, if you entered them | Provider of the language model |
| Recordings | Service for voice input. Gemini is asked not to store them |
| Messages of a conversation that are played | Microsoft Edge TTS |
| Kanji and words | Jotoba |
| Sessions, if a cloud storage is connected | The storage, **not encrypted** |

- **Export**: one file with all sessions, images, chats and impressions, not encrypted and without keys or settings. An
  import adds sessions and never replaces or deletes any. Sessions that exist already are skipped, even if they were
  continued on the other device.
- **Reports of the learning focus** quote your sessions, also after a session was deleted. The export contains them, the
  import ignores them.
- **Recordings and photos that were not recognized** stay on the device until they are sent again or discarded, for up
  to 7 days.
- **Share menu** (Android): nothing is stored or sent before you choose what to do with a shared photo or text.
- **Impressions**: ask before you photograph or record other people. In some countries recording a conversation without
  consent is an offence. To add something you heard, repeat it yourself.

## Functions

- **Running requests**: you can leave a session while it is processed, the result is there when you return. Reloading or
  closing the page can lose a running request.
- **Kanji Renderer**: every uploaded image is recognized, also the same image again, for example after a change of the
  level. Every hover box names the source of its data: Jotoba, or the model if Jotoba has no entry or cannot be reached.
  In the chat the model always sees the analysed image, older attached images only as far as there is space.
- **Text Correction**: the app compares the listed changes with the corrected text. If they differ, it requests the
  correction once more and leaves out changes that still contradict it. Explanations come from the model and can contain
  mistakes. Text without Japanese characters is rejected without a request.
- **Conversation Partner**: the model infers the situation from the first sentence and takes the matching role. It does
  not correct mistakes during the conversation.
  - "Answer Assistant" suggests sentences if you do not know what to say. Describe it in any language or in Japanese, by
    voice or text, let it give you ideas, or ask for help with the last answer of your partner. The sentence that you
    choose appears in the input, where you can change it. The app never sends it by itself.
  - One request to it is stored with your next message: the one whose sentence you chose, otherwise the last one. It is
    lost if you leave the conversation or reload the page before.
  - "Wrap Up Conversation" closes it with a summary: mistakes in words and grammar, unnatural phrases and
    expressions that you could use in your role. Differences that nobody hears, for example another Kanji with the same
    sound, are left out, and so are suggested sentences and the parts of them that you did not change. Of a very long
    conversation only the last part is analysed.
  - At N5 the suggested answers below the last line of your partner are buttons that fill the input as well. A whole
    answer that the app offered is not corrected in the summary.
  - "Resume Conversation" deletes the summary and continues after the last message.
- **Dictionary**: the model only finds the word. Definitions come from the Japanese Wiktionary, which is part of the
  app. If it has none, the model writes one, and the entry says so. For a few words the Wiktionary does not tell which
  meaning belongs to which spelling. From N3 on, answers to questions appear as a whole, because the app checks that
  they contain only Japanese.

## Learning Focus

- **Request**: excerpts of the latest sessions without images: corrected passages, the mistakes from the summaries of
  conversations, what you said in conversations without a summary, what you asked the Answer Assistant, recognized text,
  your questions, looked-up words and waiting impressions. The newest ones come first until the limit of the request is
  reached. Up to two photos that were not read yet are read before.
- **No request** is sent if the sessions, the language, the level, your profession and goal and the number of points are
  the same as for the last learning focus, no impression waits and the model created the last one.
- **Words and impressions** are only explained in Japanese from N3 on, whatever the language of the app is.
- **Impressions** are used once. A changed text or note, or "Practise again", lets them wait again. After three
  summaries that used none of their impressions they are no longer offered. Every device remembers this for itself. A
  note about the situation helps the model to work out what was said if the text was misheard.
- **Without the model**: if the request fails, the app shows the most frequent corrections, waiting impressions and the
  latest sessions instead. "Create now" replaces this later.

### Reminders

The schedule sends one request per run, and up to two more for photos. The time is the local time of the device. The
settings only apply to this device.

- **Lock screen**: it shows only "New learning focus" if the phone hides sensitive notifications, unless "Show the text
  on the lock screen" is on.
- **Desktop**: the summary is created while the app runs, or when it is started later on the same day. There are no
  notifications of the operating system.
- **Android**: summary and notifications also work while the app is closed.

| Situation on Android | Behaviour |
| --- | --- |
| Default | Android can start an alarm up to one hour late, in battery saver mode even later |
| "Punctual alerts" | On time. From Android 14 on, the permission "Alarms & reminders" is needed |
| No network for the summary | It waits for a network. At the time of the alert the app creates a simpler one itself |
| No new sessions | No alert, unless "Skip without new sessions" is off |
| Phone off, restarted or app updated | Missed events of the same day are made up for |
| App rarely used | Android allows only few alarms, so the summary is created at the time of the alert |
| App stopped with "Force stop" | No reminders until the app is opened again |

## Cloud Storage

Keeps the sessions the same on several devices. Connect the same storage on every device.

| Storage | Data | Available on |
| --- | --- | --- |
| Folder on this computer | Path of an existing folder, for example in the folder of OneDrive or Dropbox | Desktop |
| Google Drive | Own OAuth client, see [Google Drive](#google-drive) | Desktop, Android |
| Nextcloud | Address of the server, user name and app password | Desktop, Android |
| WebDAV | Address of a folder on the server, user name and password | Desktop, Android |

- **What is transferred**: sessions with images and chats, and impressions. A photo follows after it was read. Keys,
  settings and the learning focus stay on the device.
- **First synchronization**: nothing is deleted, and the database is copied to `app.db.before-sync.bak` before.
- **When**: at the start of the app, shortly after a change, before a learning focus is created, on Android also when
  you leave the app. After an error the app tries again.
- **Changes on two devices**: the newer version keeps the session, the other one becomes a session of its own.
- **Deleted sessions** are deleted on all devices. The app asks before it deletes many at once. The images stay in the
  storage for about a day.
- **Damaged sessions**, on the device or in the storage, are skipped and neither changed nor deleted. The menu and the
  settings page show their number, the log their ids.
- **Missing files** in the storage are uploaded again. They do not delete a session.
- **"Delete cloud data"** removes the files of the app. Disconnect all other devices first, because they upload their
  sessions again.
- **Different versions of the app**: synchronize all devices before an update. Sessions of a newer version are left out
  until the app is updated.

### Google Drive

The app has no access to Google of its own. You create an OAuth client once and use it on all your devices:

1. [Create a project](https://console.cloud.google.com/projectcreate) in the Google Cloud Console.
2. [Activate the Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com) for the project.
3. [Set up the consent screen](https://console.cloud.google.com/auth/overview) and publish the app under "Audience". In
   the state "Testing" the login ends after 7 days.
4. [Create a client](https://console.cloud.google.com/auth/clients) of type "Desktop app" and download its JSON file.
5. Select the file on the settings page, press "Sign in with Google" and agree. Then press "Connect".

- **Access**: the app only sees the files that it created itself (scope `drive.file`). They are in the visible folder
  "JL Teacher", which you can move or rename.
- **Same client on every device**: the app does not see the files of another client. A new client gets a new folder, and
  everything is uploaded again.
- **Withdraw the access**: "Disconnect" removes the login from the device. To withdraw it completely, remove the app in
  the [Google account](https://myaccount.google.com/connections).
- **"Sign in again"** appears if the login was withdrawn or not used for six months.
- **On Android** the login opens in the browser, because Google does not allow it in the app. Return to the app after
  "Google has confirmed the login", within 10 minutes after the start of the login. The app only finishes the login
  while it is visible. If the browser shows an error, copy its address and insert it in the app under "The browser shows
  an error". If the app was closed in the meantime, start the login again.

### Nextcloud and WebDAV

- **App password** (Nextcloud): create one in the personal settings under "Security". It is needed with two-factor
  login, and it can be withdrawn for a single device.
- **User name** (Nextcloud): the one in the WebDAV address, which the settings of the "Files" page show. It can differ
  from the email address for the login.
- **Folder**: for Nextcloud "JL Teacher" in the main folder. For other servers the address contains it. The app creates
  the folder, but not the one above it. It should only be used by the app.
- **Requirements**: the login method "Basic" and `https://` with a valid certificate, `http://` only in the local
  network.
- **New password**: disconnect the storage and connect it again.
- Tested with the server WsgiDAV and with simulated answers of Nextcloud, not with a real Nextcloud.
