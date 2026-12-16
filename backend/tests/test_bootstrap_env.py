"""First-start creation of backend/.env (app/bootstrap_env.py). Uses a temp folder, never the real backend/.env."""
import re

from app import bootstrap_env


def _example(d):
    (d / ".env.example").write_text(
        "WATIFY_PORT=8000\n# WATIFY_SESSION_ENCRYPTION_KEY=replace-with-44-char-fernet-key\n"
        "# WATIFY_APP_SECRET=replace-with-64-hex-chars\n",
        encoding="utf-8",
    )


def test_creates_env_with_fresh_secrets(tmp_path):
    _example(tmp_path)
    made = bootstrap_env.ensure_env(tmp_path, environ={})
    assert made == tmp_path / ".env"
    text = made.read_text(encoding="utf-8")
    assert "WATIFY_PORT=8000" in text
    assert re.search(r"^WATIFY_APP_SECRET=[0-9a-f]{64}$", text, re.M)
    assert re.search(r"^WATIFY_SESSION_ENCRYPTION_KEY=[A-Za-z0-9_=-]{44}$", text, re.M)
    assert "replace-with" not in text


def test_two_installs_get_different_secrets(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    for d in (a, b):
        _example(d)
        bootstrap_env.ensure_env(d, environ={})
    assert (a / ".env").read_text() != (b / ".env").read_text()


def test_never_changes_an_existing_env(tmp_path):
    _example(tmp_path)
    (tmp_path / ".env").write_text("WATIFY_APP_SECRET=\n", encoding="utf-8")
    assert bootstrap_env.ensure_env(tmp_path, environ={}) is None
    assert (tmp_path / ".env").read_text() == "WATIFY_APP_SECRET=\n"


def test_skipped_when_secrets_come_from_the_environment_or_it_is_turned_off(tmp_path):
    _example(tmp_path)
    assert bootstrap_env.ensure_env(tmp_path, environ={"WATIFY_APP_SECRET": "x"}) is None
    assert bootstrap_env.ensure_env(tmp_path, environ={"WATIFY_SESSION_ENCRYPTION_KEY": ""}) is None
    assert bootstrap_env.ensure_env(tmp_path, environ={"WATIFY_AUTO_ENV": "0"}) is None
    assert not (tmp_path / ".env").exists()


def test_works_without_an_example_file(tmp_path):
    made = bootstrap_env.ensure_env(tmp_path, environ={})
    text = made.read_text(encoding="utf-8")
    assert "WATIFY_APP_SECRET=" in text and "WATIFY_SESSION_ENCRYPTION_KEY=" in text
