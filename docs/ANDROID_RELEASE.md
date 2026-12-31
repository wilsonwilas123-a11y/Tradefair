# Android release build

This guide covers the two things a store release needs before it can be built: a release
signing key and two real SSL pins. Nothing secret is stored in the repository. Every value below
comes from your environment or your own machine.

**Blocking rules**

- A release build (`assembleRelease`, `bundleRelease`, and similar) **fails immediately** if any
  required value is missing or invalid. It lists every problem and does not fall back to debug
  signing or to placeholder pins.
- Debug builds (`assembleDebug`) do not need any of these values.

---

## 1. Release signing key

### 1a. Generate the keystore (once, outside the repository)

Choose a location outside the repo, for example `~/secure/tradefair/`. Never place the keystore
inside the repository, and never commit it. The repo ignores `*.jks`, `*.keystore`, and `*.p12`,
but keep the file outside the repo anyway.

```bash
mkdir -p ~/secure/tradefair
keytool -genkeypair -v \
  -keystore ~/secure/tradefair/tradefair-release.jks \
  -storetype PKCS12 \
  -keyalg RSA -keysize 2048 -validity 10000 \
  -alias tradefair-release
```

`keytool` asks for a keystore password, a key password, and identity fields. Use strong passwords
and store them in a password manager. **Losing this keystore means you cannot update the app on
Google Play** (unless you enrol in Play App Signing, which you should).

Back up the `.jks` file and both passwords in a secure location, separate from the repo.

### 1b. Set the environment variables

The build reads four variables:

| Variable | Value |
|---|---|
| `RELEASE_KEYSTORE_PATH` | Absolute path to the `.jks` file, for example `/home/you/secure/tradefair/tradefair-release.jks` |
| `RELEASE_KEYSTORE_PASSWORD` | The keystore password from step 1a |
| `RELEASE_KEY_ALIAS` | `tradefair-release` (or the alias you used) |
| `RELEASE_KEY_PASSWORD` | The key password from step 1a |

**macOS / Linux (bash or zsh):**

```bash
export RELEASE_KEYSTORE_PATH="$HOME/secure/tradefair/tradefair-release.jks"
export RELEASE_KEYSTORE_PASSWORD="<your keystore password>"
export RELEASE_KEY_ALIAS="tradefair-release"
export RELEASE_KEY_PASSWORD="<your key password>"
```

**Windows PowerShell** (one command per line):

```powershell
$env:RELEASE_KEYSTORE_PATH = "$HOME\secure\tradefair\tradefair-release.jks"
$env:RELEASE_KEYSTORE_PASSWORD = "<your keystore password>"
$env:RELEASE_KEY_ALIAS = "tradefair-release"
$env:RELEASE_KEY_PASSWORD = "<your key password>"
```

Do not put the passwords in shell history or in any file under the repo. Prefer a secret manager
or a file outside the repo that you source each session.

### 1c. Check the key is readable (optional)

```bash
keytool -list -keystore "$RELEASE_KEYSTORE_PATH" -alias "$RELEASE_KEY_ALIAS"
```

---

## 2. SSL pins

The app pins the TLS public key of the backend host. OkHttp's `CertificatePinner` accepts a pin in
the form `sha256/` followed by the base64 SHA-256 digest of the certificate's
SubjectPublicKeyInfo (the public key). Pinning the public key, not the whole certificate, means a
certificate renewal that keeps the same key does not break the app.

Both pins are required:

- **`TRADEFAIR_SSL_PIN_PRIMARY`**: the public key of the server certificate that is live now.
- **`TRADEFAIR_SSL_PIN_BACKUP`**: a **different** key. Options are a backup key pair you generate
  and keep offline, or the intermediate CA's public key. Never use a single pin. If the only
  pinned certificate is renewed or rotated, every installed copy of the app stops connecting.

The build checks that each pin has the form `sha256/` plus 44 base64 characters, that it is not a
repeated-character placeholder, and that the two pins are different.

### 2a. Extract the current server certificate and compute the primary pin

Replace `api.example.com` with the real backend host (the host in `TRADEFAIR_API_BASE_URL`):

```bash
HOST=api.example.com
echo "sha256/$(openssl s_client -servername "$HOST" -connect "$HOST:443" </dev/null 2>/dev/null \
  | openssl x509 -pubkey -noout \
  | openssl pkey -pubin -outform der \
  | openssl dgst -sha256 -binary \
  | openssl enc -base64 | tr -d '\n')"
```

Output looks like `sha256/` followed by 44 characters ending in `=`. Set it as the primary pin:

```bash
export TRADEFAIR_SSL_PIN_PRIMARY="sha256/<output from above>"
```

### 2b. Compute the backup pin

**Option 1 (recommended): a backup key pair kept offline.** Generate it once, keep the private key
off the repo and off build machines, and store the pin:

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out tradefair-backup.key
echo "sha256/$(openssl pkey -in tradefair-backup.key -pubout -outform der \
  | openssl dgst -sha256 -binary | openssl enc -base64 | tr -d '\n')"
export TRADEFAIR_SSL_PIN_BACKUP="sha256/<output from above>"
```

**Option 2: the intermediate CA certificate.** Take the second certificate in the chain the server
sends, then compute its pin:

```bash
HOST=api.example.com
openssl s_client -showcerts -servername "$HOST" -connect "$HOST:443" </dev/null 2>/dev/null \
  | awk '/BEGIN CERT/{n++} n==2' > intermediate.pem
echo "sha256/$(openssl x509 -in intermediate.pem -pubkey -noout \
  | openssl pkey -pubin -outform der | openssl dgst -sha256 -binary \
  | openssl enc -base64 | tr -d '\n')"
```

The intermediate's key changes less often than the leaf's, but it is still a second pin that must
be checked before each rotation. Pick one option and document it for your team.

### 2c. Check before you build

- The primary pin must match the live certificate. Re-run 2a after every certificate renewal, and
  run it before every release.
- Keep the backup pin in place until the app has shipped a version with it and that version is
  widely installed. Then rotate the backup pin on its own schedule.
- A pin is not a secret, but do not hard-code it in the source. The build reads it from the
  environment.

---

## 3. Build the release

From the repository root (where `gradlew` lives), with the variables from sections 1b and 2 set in the
same shell:

```bash
./gradlew bundleRelease
```

or `./gradlew assembleRelease` for an APK. A missing or invalid setting produces an error like:

```
Release build blocked. Fix these settings (see docs/ANDROID_RELEASE.md):
  - RELEASE_KEYSTORE_PASSWORD is not set
  - TRADEFAIR_SSL_PIN_BACKUP is not set (both pins are required)
```

Also set `TRADEFAIR_API_BASE_URL` to the production API URL before building. The build does not
check that value.

---

## 4. What this build does not cover

- The Android app has not been built in CI. Run `./gradlew bundleRelease` on a machine with the
  Android SDK and the keys above, and check the output.
- Play App Signing: enrol the app in Play App Signing so Google holds the app-signing key. The
  keystore above is then the upload key.
