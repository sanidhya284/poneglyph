"""Keys never reach cassettes, eval reports, docs, errors, reprs or logs (P11).

Three kinds of key are guarded:
- the Anthropic API key (LLM_API_KEY), by its "sk-ant-" prefix and, if set, its value;
- the Cloudflare API token (CF_API_TOKEN), by its value if set. Cloudflare documents no token
  format, so no shape pattern is guessed;
- AWS access keys (from the P11 Bedrock attempt, ADR 0023), by their shapes: an access key
  ID is "AKIA" or "ASIA" plus 16 upper-case letters or digits, and a secret is a run of 40
  base64 characters that mixes upper case, lower case and digits (so a 40-character hex
  hash, such as a git commit id, doesn't match).
Failure messages name files only, never the matching text.
"""

import logging
import re
from pathlib import Path

import pytest

from poneglyph.config import Settings
from poneglyph.llm.probe import MAX_TOKENS, SYSTEM_PROMPT, ProbeClaim
from poneglyph.llm.provider import LLMError
from poneglyph.llm.record_replay import CASSETTE_DIR
from tests.conftest import REPO_ROOT
from tests.llm_helpers import (
    FAKE_CF_TOKEN,
    FAKE_KEY,
    anthropic_json,
    anthropic_with,
    cloudflare_json,
    cloudflare_with,
)

# Every Anthropic API key starts with this; no scanned file has any reason to contain it.
ANTHROPIC_KEY_PREFIX = "sk-ant-"

AWS_ACCESS_KEY_ID = re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")
BASE64_RUN_40 = re.compile(r"(?<![A-Za-z0-9/+])[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+=])")

# Folders whose files are committed and written by tools or by hand about LLM calls.
SCANNED_DIRS = [CASSETTE_DIR, Path("eval/reports"), Path("docs")]

# Made-up keys in the documented shapes, for the planted-key tests. Not real credentials.
FAKE_AWS_KEY_ID = "AKIA" + "TESTFAKE00000000"
FAKE_AWS_SECRET = "Fake/Secret+Key0" + "a" * 12 + "B" * 12


def real_keys() -> list[str]:
    """LLM_API_KEY and CF_API_TOKEN from the environment or .env, if set. Never printed."""
    settings = Settings()  # type: ignore[call-arg]
    values = []
    for key in (settings.llm_api_key, settings.cf_api_token):
        value = key.get_secret_value() if key is not None else ""
        if value:
            values.append(value)
    return values


def looks_like_aws_secret(run: str) -> bool:
    return (
        any(c.islower() for c in run)
        and any(c.isupper() for c in run)
        and any(c.isdigit() for c in run)
    )


def has_key_material(text: str, needles: list[str]) -> bool:
    if any(needle in text for needle in needles):
        return True
    if AWS_ACCESS_KEY_ID.search(text):
        return True
    return any(looks_like_aws_secret(run) for run in BASE64_RUN_40.findall(text))


def files_with_key_material(root: Path, needles: list[str]) -> list[str]:
    """Files under root that contain key material (names only, never the match)."""
    if not root.exists():
        return []
    return [
        str(path.relative_to(root))
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and has_key_material(path.read_text(encoding="utf-8", errors="replace"), needles)
    ]


@pytest.mark.parametrize("folder", SCANNED_DIRS, ids=str)
def test_no_committed_file_contains_key_material(folder: Path) -> None:
    needles = [ANTHROPIC_KEY_PREFIX, *real_keys()]
    offending = files_with_key_material(REPO_ROOT / folder, needles)
    # The message names files only, never the key.
    assert offending == [], f"key material found under {folder}: {offending}"


@pytest.mark.parametrize(
    "planted",
    [FAKE_KEY, FAKE_AWS_KEY_ID, FAKE_AWS_SECRET],
    ids=["anthropic", "aws-key-id", "aws-secret"],
)
def test_the_scan_finds_a_planted_key(tmp_path: Path, planted: str) -> None:
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / "a" / "b" / "leak.json").write_text(f'{{"x": "{planted}"}}', encoding="utf-8")
    (tmp_path / "clean.json").write_text("{}", encoding="utf-8")
    assert files_with_key_material(tmp_path, [ANTHROPIC_KEY_PREFIX]) == ["a/b/leak.json"]


def test_the_scan_finds_a_planted_token_value(tmp_path: Path) -> None:
    (tmp_path / "leak.json").write_text(f'{{"x": "{FAKE_CF_TOKEN}"}}', encoding="utf-8")
    assert files_with_key_material(tmp_path, [FAKE_CF_TOKEN]) == ["leak.json"]


def test_the_scan_ignores_hex_hashes(tmp_path: Path) -> None:
    sha1 = "05c7e39" + "0" * 33  # a 40-character git-style hash: hex, one case
    sha256 = "ab" * 32
    (tmp_path / "hashes.json").write_text(f'{{"a": "{sha1}", "b": "{sha256}"}}', "utf-8")
    assert files_with_key_material(tmp_path, [ANTHROPIC_KEY_PREFIX]) == []


def test_failed_call_does_not_leak_the_key(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    body = {"type": "error", "error": {"type": "authentication_error", "message": "bad key"}}
    provider = anthropic_with(anthropic_json(401, body))

    with pytest.raises(LLMError) as caught:
        provider.structured(SYSTEM_PROMPT, "some text", ProbeClaim, MAX_TOKENS)

    assert FAKE_KEY not in str(caught.value)
    assert FAKE_KEY not in repr(caught.value)
    assert FAKE_KEY not in repr(provider)
    assert FAKE_KEY not in caplog.text


def test_failed_cloudflare_call_does_not_leak_the_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    body = {"success": False, "errors": [{"code": 10000, "message": "Authentication error"}]}
    provider = cloudflare_with(cloudflare_json(401, body))

    with pytest.raises(LLMError) as caught:
        provider.structured(SYSTEM_PROMPT, "some text", ProbeClaim, MAX_TOKENS)

    assert FAKE_CF_TOKEN not in str(caught.value)
    assert FAKE_CF_TOKEN not in repr(caught.value)
    assert FAKE_CF_TOKEN not in repr(provider)
    assert FAKE_CF_TOKEN not in caplog.text


def test_settings_repr_masks_the_keys() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://x@127.0.0.1:1/x",
        llm_api_key=FAKE_KEY,
        cf_api_token=FAKE_CF_TOKEN,
    )
    for key in (FAKE_KEY, FAKE_CF_TOKEN):
        assert key not in repr(settings)
        assert key not in str(settings.model_dump())
