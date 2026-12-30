import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import vault as vault_module
from generator import GROUPS, generate_password
from vault import CorruptVaultError, UnlockError, Vault, VaultError, read_legacy

MASTER = "correct horse battery"


@pytest.fixture
def vault(tmp_path):
    v = Vault.create(tmp_path / "vault.json", MASTER)
    v.put("GitHub", "me@example.com", "S3cret-value!")
    return v


def edit(path, change):
    raw = json.loads(path.read_text())
    change(raw)
    path.write_text(json.dumps(raw))


def test_round_trip(vault):
    assert Vault.open(vault.path, MASTER).entries() == [
        {"website": "GitHub", "username": "me@example.com", "password": "S3cret-value!"}]


def test_nothing_readable_on_disk(vault):
    text = vault.path.read_text()
    for secret in ("GitHub", "me@example.com", "S3cret-value!", MASTER):
        assert secret not in text


def test_wrong_master_password(vault):
    with pytest.raises(UnlockError):
        Vault.open(vault.path, "wrong horse battery")


def test_changed_ciphertext_is_rejected(vault):
    def flip(raw):
        first = raw["ciphertext"][0]
        raw["ciphertext"] = ("A" if first != "A" else "B") + raw["ciphertext"][1:]
    edit(vault.path, flip)
    with pytest.raises(UnlockError):
        Vault.open(vault.path, MASTER)


def test_header_is_authenticated(vault, monkeypatch):
    """Same key, different header: only the associated data can catch this."""
    key = vault._key
    monkeypatch.setattr(vault_module, "_derive_key", lambda *_: key)
    Vault.open(vault.path, MASTER)
    edit(vault.path, lambda raw: raw["header"]["kdf"].update(iterations=4))
    with pytest.raises(UnlockError):
        Vault.open(vault.path, MASTER)


@pytest.mark.parametrize("setting,value", [
    ("memory_kib", 8), ("memory_kib", 2**31), ("iterations", 1), ("iterations", 10**9),
    ("lanes", 0), ("lanes", True), ("iterations", "3")])
def test_unsafe_kdf_settings_are_refused_before_use(vault, monkeypatch, setting, value):
    edit(vault.path, lambda raw: raw["header"]["kdf"].update({setting: value}))
    monkeypatch.setattr(vault_module, "_derive_key", lambda *_: pytest.fail("key was derived"))
    with pytest.raises(CorruptVaultError):
        Vault.open(vault.path, MASTER)


@pytest.mark.parametrize("text", ["", "[]", "{}", "not json", '{"header": {}}'])
def test_junk_files(tmp_path, text):
    path = tmp_path / "vault.json"
    path.write_text(text)
    with pytest.raises(CorruptVaultError):
        Vault.open(path, MASTER)


def test_every_save_uses_a_new_nonce(vault):
    seen = set()
    for number in range(20):
        vault.put("Site", "user", str(number))
        seen.add(json.loads(vault.path.read_text())["nonce"])
    assert len(seen) == 20


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_file_is_private(vault):
    assert vault.path.stat().st_mode & 0o777 == 0o600


def test_failed_save_keeps_the_old_vault(vault, monkeypatch):
    def broken(*_):
        raise OSError("disk full")
    monkeypatch.setattr(vault_module.os, "replace", broken)
    with pytest.raises(OSError):
        vault.put("New", "user", "pw")
    monkeypatch.undo()
    assert not vault.has("New", "user")
    assert not Vault.open(vault.path, MASTER).has("New", "user")
    assert os.listdir(vault.path.parent) == ["vault.json"]


def test_two_accounts_on_one_site(vault):
    vault.put("github", "work@example.com", "other")
    vault.put("GITHUB", "me@example.com", "changed")
    assert {e["username"]: e["password"] for e in vault.search("git")} == {
        "work@example.com": "other", "me@example.com": "changed"}


def test_delete(vault):
    vault.delete("github", "me@example.com")
    assert Vault.open(vault.path, MASTER).entries() == []


def test_change_master(vault):
    with pytest.raises(UnlockError):
        vault.change_master("not the password", "another long phrase")
    vault.change_master(MASTER, "another long phrase")
    vault.put("After", "user", "pw")
    with pytest.raises(UnlockError):
        Vault.open(vault.path, MASTER)
    assert len(Vault.open(vault.path, "another long phrase").entries()) == 2


def test_create_rules(tmp_path, vault):
    with pytest.raises(VaultError):
        Vault.create(tmp_path / "short.json", "short")
    with pytest.raises(VaultError):
        Vault.create(vault.path, MASTER)


def test_legacy_import(tmp_path):
    path = tmp_path / "data.json"
    path.write_text('{"Example": {"email": "a@b.c", "password": "old"}}')
    assert read_legacy(path) == [{"website": "Example", "username": "a@b.c", "password": "old"}]
    path.write_text('["wrong"]')
    with pytest.raises(VaultError):
        read_legacy(path)


def test_generator():
    passwords = {generate_password() for _ in range(500)}
    assert len(passwords) == 500
    for password in passwords:
        assert len(password) == 20
        assert all(any(c in group for c in password) for group in GROUPS)
    with pytest.raises(ValueError):
        generate_password(8)
