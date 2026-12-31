"""Static guards for the Android release configuration (app/build.gradle.kts).

These do not run Gradle. They keep the release-readiness rules from being removed by accident:
release signing comes only from the environment, release never falls back to the debug keystore,
no placeholder pin is shipped, and the fail-loud guard covers every required setting.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GRADLE = (ROOT / "app" / "build.gradle.kts").read_text(encoding="utf-8")
GITIGNORE = (ROOT / ".gitignore").read_text(encoding="utf-8")
DOC = (ROOT / "docs" / "ANDROID_RELEASE.md").read_text(encoding="utf-8")

# Same pattern as the Kotlin regex in build.gradle.kts (with the backslash escape resolved).
PIN_FORMAT = re.compile(r"^sha256/[A-Za-z0-9+/]{43}=$")
PIN_PLACEHOLDER = re.compile(r"^sha256/(.)\1{42}=$")


def _block(text: str, header: str) -> str:
    start = text.index(header)
    depth = 0
    for i in range(text.index("{", start), len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    raise AssertionError(f"unterminated block: {header}")


def test_release_signing_reads_only_environment():
    release = _block(GRADLE, 'create("release")')
    for env in (
        "RELEASE_KEYSTORE_PATH",
        "RELEASE_KEYSTORE_PASSWORD",
        "RELEASE_KEY_ALIAS",
        "RELEASE_KEY_PASSWORD",
    ):
        assert f'envValue("{env}")' in release, env
    assert '"android"' not in release
    assert "debug.keystore" not in release


def test_release_build_type_never_uses_debug_signing():
    release_type = _block(GRADLE, "release {")
    assert 'signingConfig = signingConfigs.getByName("release")' in release_type
    assert '"debug"' not in release_type


def test_pins_have_no_shipped_placeholder_default():
    assert 'envValue("TRADEFAIR_SSL_PIN_PRIMARY")' in GRADLE
    assert 'envValue("TRADEFAIR_SSL_PIN_BACKUP")' in GRADLE
    assert "AAAAAAAAAAAA" not in GRADLE
    assert "BBBBBBBBBBBB" not in GRADLE


def test_guard_covers_every_required_setting_and_fails_the_build():
    guard = GRADLE[GRADLE.index("gradle.taskGraph.whenReady") :]
    assert "releaseSigningEnv" in GRADLE
    assert "throw GradleException" in guard
    for needle in (
        "TRADEFAIR_SSL_PIN_PRIMARY",
        "TRADEFAIR_SSL_PIN_BACKUP",
        "placeholder",
        "must differ",
        "RELEASE_KEYSTORE_PATH does not point",
    ):
        assert needle in guard, needle
    # Only release tasks are gated; debug builds stay unaffected.
    assert '.contains("Release")' in guard


def test_release_regexes_accept_real_shape_and_reject_placeholders():
    real_shape = "sha256/" + "Ab3" * 14 + "A" + "="
    assert len(real_shape.split("/", 1)[1]) == 44
    assert PIN_FORMAT.match(real_shape)
    assert not PIN_PLACEHOLDER.match(real_shape)
    assert PIN_PLACEHOLDER.match("sha256/" + "A" * 43 + "=")
    assert PIN_PLACEHOLDER.match("sha256/" + "B" * 43 + "=")
    assert not PIN_FORMAT.match("sha256/short=")
    assert not PIN_FORMAT.match("AAAA" * 11)


def test_keystores_and_keys_are_gitignored():
    for pattern in ("*.jks", "*.keystore", "*.p12", "*.pfx", "*.key", "local.properties"):
        assert pattern in GITIGNORE.splitlines(), pattern


def test_release_doc_has_steps_and_both_pins():
    assert "keytool -genkeypair" in DOC
    assert "TRADEFAIR_SSL_PIN_BACKUP" in DOC
    assert "openssl s_client" in DOC
    assert "x509 -pubkey" in DOC
    assert "Release build blocked" in DOC
