# JL Teacher for Android

Standalone Android app with the same features as the desktop app, plus photos from the camera. The app contains the
Python package from `../src` ([Chaquopy](https://chaquo.com/chaquopy/)), which runs a local server on `127.0.0.1`. The
app shows its pages in a WebView. This folder contains only the Android shell: start-up, file chooser, saving the
export, share menu, microphone permission, encryption of the API keys, reminders, the login at Google, links and the
back button.

Requirements: Android 8.0 (API 26) or later, an API key of a [provider](../README.md#providers), internet access.

## Toolchain (Linux or WSL, once)

All tools go to the home directory, no root needed.

| Tool | Version | Location |
| --- | --- | --- |
| JDK (Temurin) | 17 | `~/.local/jdk-17` |
| Android command-line tools | latest | `~/Android/Sdk/cmdline-tools/latest` |
| Android SDK: platform-tools, platform 36, build-tools 36.0.0 | | `~/Android/Sdk` |
| Android NDK | 28.2.13676358 | `~/Android/Sdk/ndk` |
| Rust with the targets `aarch64-linux-android` and `x86_64-linux-android` | stable | `~/.cargo`, `~/.rustup` |
| maturin | 1.x | `uv tool install maturin` |

1. JDK: unpack the Linux x64 archive from [Adoptium](https://adoptium.net/temurin/releases/?version=17) to
   `~/.local/jdk-17` (`tar xzf <archive> -C ~/.local/jdk-17 --strip-components=1`).
2. Android SDK: unpack the "Command line tools only" archive from
   [developer.android.com](https://developer.android.com/studio#command-line-tools-only) so that its `cmdline-tools`
   folder becomes `~/Android/Sdk/cmdline-tools/latest`, then:

   ```bash
   export JAVA_HOME=~/.local/jdk-17
   ~/Android/Sdk/cmdline-tools/latest/bin/android sdk --sdk=$HOME/Android/Sdk install \
     platform-tools platforms/android-36 build-tools/36.0.0 ndk/28.2.13676358
   ```

3. Rust and maturin (`pydantic-core` has no Android wheels and is compiled from source):

   ```bash
   curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --no-modify-path --profile minimal \
     -t aarch64-linux-android -t x86_64-linux-android
   uv tool install maturin
   ```

4. Python: `uv sync` in the repository root. The build uses `.venv/bin/python` (must be Python 3.12, as the app).

Gradle and the Chaquopy plugin are downloaded by `gradlew` on the first build.

## Upload Key (once)

Release builds are signed with the upload key. It proves to Google Play that a version comes from you. Google signs the
installed app with its own key. Keep the key file and its password outside the repository and back them up. A lost
upload key can be replaced in the Play Console ("Request upload key reset").

```bash
umask 077
~/.local/jdk-17/bin/keytool -genkeypair -keystore ~/.android/jl-teacher-upload.jks -storetype PKCS12 \
  -alias jl-teacher-upload -keyalg RSA -keysize 4096 -validity 10950 -dname "CN=JL Teacher Upload"
```

Then add to `~/.gradle/gradle.properties` (file mode 600):

```properties
jlTeacherKeystore=/home/<user>/.android/jl-teacher-upload.jks
jlTeacherKeyAlias=jl-teacher-upload
jlTeacherKeystorePassword=<password>
```

## Build

```bash
scripts/build_android.sh          # signed release APK for phones (arm64-v8a)
scripts/build_android.sh bundle   # signed App Bundle for Google Play (arm64-v8a)
scripts/build_android.sh debug    # debug APK for phones and the emulator (arm64-v8a and x86_64)
```

The script updates `android/requirements.txt` from `uv.lock`, compiles the `pydantic-core` wheels if they are missing
for the locked version (about 3 minutes, result in `android/wheels/`), runs Gradle and prints the path of the result.
The first build takes about 5 minutes. The debug app (`dev.jlteacher.app.debug`) installs next to the release app.

The version name and code come from `version` in `pyproject.toml` (1.2.3 becomes version code 10203). Each part has at
most two digits.

## Release

A pushed tag starts `.github/workflows/release.yml`. It releases the version on Google Play (internal test) and on GitHub.

```bash
# Set version = "1.5.0" in pyproject.toml, then:
uv lock
git commit -am "chore: release version 1.5.0"
git tag v1.5.0
git push origin main v1.5.0
```

| Job | Content |
| --- | --- |
| Verify | The commit is on `main`, `uv.lock` is current, the tag matches `pyproject.toml` and is the highest version |
| Checks | All checks including the browser tests |
| Build | App Bundle signed with the upload key, release notes from the commits (`cliff.toml`) |
| Google Play | Upload to the internal test (`fastlane/Fastfile`) |
| GitHub Release | App Bundle, APK signed by Google, checksums and release notes |

The release notes contain the commits of the types `feat`, `fix` and `perf` since the last tag. Google Play shows the
first 500 characters.

- **Error before the upload to Google Play**: correct it and release the next patch version. Do not move a pushed tag.
- **Upload successful, GitHub Release failed**: "Re-run failed jobs".
- **Faulty version on the phone**: release a corrected higher version. Google Play accepts every version code only once
  and Android installs no older version.
- **GitHub Actions not available**: `scripts/build_android.sh bundle` and upload the bundle by hand in the Play Console.

The workflow needs the GitHub environment `google-play`, limited to tags `v*`:

| Name | Type | Content |
| --- | --- | --- |
| `UPLOAD_KEYSTORE_BASE64` | Secret | `base64 -w 0 ~/.android/jl-teacher-upload.jks` |
| `UPLOAD_KEYSTORE_PASSWORD` | Secret | Password of the upload key |
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | Variable | Full name of the provider in Google Cloud (`projects/.../providers/...`) |
| `GCP_SERVICE_ACCOUNT` | Variable | Address of the service account, with the right to release to test tracks |

The login at Google uses Workload Identity Federation, so no key of Google is stored.

## Icon

The app icon consists of `ic_foreground.xml` and `ic_background.xml` in `app/src/main/res/drawable/`. The Kanji is cut
out of the speech bubble, so the foreground is also the monochrome layer for themed icons.

`scripts/make_android_icon.py` generates `ic_foreground.xml` and the favicon of the web app
(`src/jl_teacher/static/favicon.svg`). It takes the background colour from `ic_background.xml`. To change the Kanji,
bubble or colour:

1. Download `NotoSerifJP-Black.otf` from <https://github.com/notofonts/noto-cjk> (`Serif/SubsetOTF/JP`) into a
   directory outside the repository.
2. Change the constants in the script or the colour in `ic_background.xml`.
3. Run the script in the repository root and rebuild the app:

```bash
uv run --with fonttools python scripts/make_android_icon.py --font-dir <directory>
```

## Install

- **Phone:** open the link for testers from the Play Console with the Google account from the list of testers and
  install the app from Google Play. Updates arrive automatically.
- **Without Google Play:** the APK of the [GitHub Release](https://github.com/mscheren/jl-teacher/releases) is signed with
  the same key as the version from Google Play. It can be installed over the same or a lower version.
- **Development:** `~/Android/Sdk/platform-tools/adb install -r <apk>` with the debug app, which is installed next to the
  release app. A locally built release APK has the signature of the upload key and cannot be installed over the version
  from Google Play. Uninstalling deletes the app data, so export the sessions on the start page of the app before.

On the first start the app asks for the API key. The settings are the same page as on the desktop, see
[Settings](../README.md#settings). An update from version 1.0 takes over the key, the model and the reasoning effort. At
the first recording Android asks for the microphone permission. The first start after an install or update takes about
15 seconds.

Before you give the APK to others, see [Gemini Quotas and Terms](../README.md#gemini-quotas-and-terms).

## Reminders

"Create a summary automatically" in the settings creates the [learning focus](../README.md#learning-focus) at its time
and shows it at the times of the alerts, also while the app is closed. A tap on the notification opens it.

| Situation | Behaviour |
| --- | --- |
| Default | Android can start an alarm up to one hour late, in battery saver mode even later |
| "Punctual alerts" | On time. From Android 14 on, the permission "Alarms & reminders" is needed |
| No network for the summary | It waits for a network. At the time of the alert the app creates a simpler one itself |
| No new sessions | No alert, unless "Skip without new sessions" is off |
| Phone off, restarted or app updated | Missed events of the same day are made up for |
| App rarely used | Android allows only few alarms, so the summary is created at the time of the alert |
| App stopped with "Force stop" | No reminders until the app is opened again |

- The lock screen shows "New learning focus" without content if the phone hides sensitive notifications. "Show the text
  on the lock screen" shows the content there, too.
- The settings page shows which permissions are missing and opens the matching page of the system settings.
- Python calculates the times (`services/schedule.py`), decides what is due and what is shown (`alerts.py`).
  `Alarms.kt` stores the next events and sets the alarm, `ReminderWorker.kt` runs Python in the background.

## Cloud Storage

The phone offers the storages that need no access to its files, see [Cloud Storage](../README.md#cloud-storage).

- **Google Drive**: use the client of the desktop app (same JSON file). The login opens in the browser of the phone,
  because Google does not allow it in a WebView. Return to the app after "You are signed in".
- **The page in the browser keeps loading**: Android has paused the app. Return to the app, then it receives the answer.
- **The browser shows an error**: copy the address from the browser and insert it in the app under "The browser shows an
  error". If the app was closed in the meantime, start the login again.
- **Nextcloud and WebDAV**: the same data as on the desktop.
- **When**: additionally when you leave the app, and before a summary is created in the background. Without a network
  the job waits for one.

## Emulator (optional)

Needs `/dev/kvm` access (user in group `kvm`). One-time setup:

```bash
export JAVA_HOME=~/.local/jdk-17 ANDROID_HOME=~/Android/Sdk
~/Android/Sdk/cmdline-tools/latest/bin/android sdk --sdk=$ANDROID_HOME install emulator \
  system-images/android-36/google_apis/x86_64
echo no | ~/Android/Sdk/cmdline-tools/latest/bin/avdmanager create avd -n kanji -d pixel_7 \
  -k 'system-images;android-36;google_apis;x86_64'
```

Start: `~/Android/Sdk/emulator/emulator -avd kanji -camera-back emulated` (add `-no-window -gpu swiftshader_indirect`
without a display). The emulator needs about 4 GiB RAM. Do not build while it runs: a Gradle build needs about 3 GiB
more, which exceeds the memory of a default WSL VM (half of the host RAM). `scripts/build_android.sh` stops the
Gradle daemon after each build.

## Security

- The local server accepts only requests with a random token per start (cookie `jl_token`). Other apps on the phone
  can reach `127.0.0.1`, but cannot use the server or the API key without it.
- API keys and the login of the cloud storage are encrypted with AES-GCM and a key in the Android Keystore. They are
  never logged, never shown again and excluded from backups. While a key or password is entered, it passes through the
  WebView and the local server.
- The WebView loads only pages from the local server. Plain HTTP is allowed only for `127.0.0.1`. A tap on a link to
  another website opens the browser of the phone.
- The page gets access to the microphone only on the address of the local server and only for audio. When the app goes
  to the background, a running recording is dropped and playback stops.
- Google sends the answer of the login to the local server through the browser, which has no token. The server only
  accepts it with the random value of the login that was started in the app, once and within 10 minutes. The login uses
  PKCE, so the answer is worthless for other apps.
- Photos are taken by the camera app (no camera permission) and deleted from the app cache on the next start. The
  uploaded copies are stored in the app database.
- Other apps can hand over a photo or text through the share menu. It is shown first and only stored after "Add". The
  photo is read with the permission that the other app gives, files of JL Teacher itself are refused.
- Other apps cannot start the reminders. A notification can only open a learning focus.

## Troubleshooting

- **Release build: "No signing key configured"**: set up the [upload key](#upload-key-once).
- **`No matching distribution found for <package>`**: Chaquopy installs only wheels. For a compiled package, look up
  the available version on [chaquo.com/pypi-13.1](https://chaquo.com/pypi-13.1/) and add it to `OVERRIDES` in
  `scripts/export_android_requirements.py`.
- **`pydantic-core` wheel missing after a dependency update**: run `scripts/build_android.sh` again, it builds the
  wheels for the new version.
- **"The microphone is blocked"**: the permission was denied. Allow it in the Android settings (Apps, JL Teacher,
  Permissions, Microphone).
- **No or late notifications**: see the hints below the weekdays in the settings of the app. Some manufacturers
  stop apps in the background. In this case set the battery use of the app to "Unrestricted".
- **"The secure storage of the phone cannot be used"**: the Android Keystore failed, the reason is in
  `adb logcat -s python.stderr`. Restart the phone and enter the key again.
- **"The app could not start" with a Python error**: the full log is in `adb logcat -s python.stderr`.
- **"The app could not start" with `MigrationError`**: the database is unchanged. Install a corrected version over the
  app. Do not uninstall it, because this deletes the data.
- **`CERTIFICATE_VERIFY_FAILED`**: `jl_teacher.mobile.start()` sets `SSL_CERT_FILE` to the CA bundle of
  Chaquopy. Check that the file named in the error exists.
- **WSL restarts during a build or with the emulator**: out of memory, see "Emulator". More memory: `memory=` in
  `%UserProfile%\.wslconfig`, then `wsl --shutdown`.
- **"Unable to strip the following libraries" during the build**: harmless, the libraries are packed unstripped.
