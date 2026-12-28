# Release a Version

A pushed tag starts `.github/workflows/release.yml`. It releases the version on Google Play (internal test) and on
GitHub.

```bash
# Set version = "<version>" in pyproject.toml, then:
uv lock
git commit -am "chore: release version <version>"
git tag v<version>
git push origin main v<version>
```

| Job | Content |
| --- | --- |
| Verify | The commit is on `main`, `uv.lock` is current, the tag matches `pyproject.toml` and is the highest version |
| Checks | All checks including the browser tests |
| Build | App Bundle signed with the upload key, release notes from the commits (`cliff.toml`) |
| Google Play | Upload to the internal test (`android/fastlane/Fastfile`) |
| GitHub Release | App Bundle, APK signed by Google, checksums and release notes |

The release notes contain the commits of the types `feat`, `fix` and `perf` since the last tag. Google Play gets as many
complete lines as fit.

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
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | Variable | Full name of the provider (`projects/.../providers/...`) |
| `GCP_SERVICE_ACCOUNT` | Variable | Address of the service account, with the right to release to test tracks |

The upload key has the alias `jl-teacher-upload`, which the workflow expects. To create a new one, for example after
"Request upload key reset" in the Play Console:

```bash
umask 077
~/.local/jdk-17/bin/keytool -genkeypair -keystore ~/.android/jl-teacher-upload.jks -storetype PKCS12 \
  -alias jl-teacher-upload -keyalg RSA -keysize 4096 -validity 10950 -dname "CN=JL Teacher Upload"
```

The login at Google uses Workload Identity Federation, so no key of Google is stored.
