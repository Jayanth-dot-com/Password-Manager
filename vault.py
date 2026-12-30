"""Encrypted password vault. No GUI code lives here, so it can be tested alone.

master password --Argon2id--> 256-bit key --AES-256-GCM--> encrypted entries

The file header (salt and Argon2id settings) is readable, but it is passed to
AES-GCM as associated data, so changing any of it makes unlocking fail.
"""
import base64
import binascii
import json
import os
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

VERSION = 1
MIN_MASTER_LENGTH = 12
KEY_BYTES = 32
SALT_BYTES = 16
NONCE_BYTES = 12

# Stronger than OWASP's minimum of 19 MiB, 2 iterations, 1 lane.
DEFAULT_KDF = {"memory_kib": 64 * 1024, "iterations": 3, "lanes": 1}
# A vault file is untrusted input. These limits stop an edited file from
# asking for a huge amount of memory or time before we can authenticate it.
KDF_LIMITS = {"memory_kib": (19 * 1024, 1024 * 1024), "iterations": (2, 20), "lanes": (1, 8)}


class VaultError(Exception):
    """Base class for problems the user should be told about."""


class UnlockError(VaultError):
    """Wrong master password, or the file was changed. We cannot tell which."""


class CorruptVaultError(VaultError):
    """The file is not a vault this version can read."""


def _b64(data):
    return base64.b64encode(data).decode("ascii")


def _derive_key(master, salt, kdf):
    return Argon2id(
        salt=salt,
        length=KEY_BYTES,
        iterations=kdf["iterations"],
        lanes=kdf["lanes"],
        memory_cost=kdf["memory_kib"],
    ).derive(master.encode("utf-8"))


def _associated_data(header):
    return json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _check_master(master):
    if len(master) < MIN_MASTER_LENGTH:
        raise VaultError(f"The master password needs at least {MIN_MASTER_LENGTH} characters.")


def write_private(path, data):
    """Replace a file in one step, readable only by its owner.

    A crash midway leaves the old file in place instead of half a vault.
    """
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")  # mode 0600
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class Vault:
    def __init__(self, path, key, header, entries):
        self.path = Path(path)
        self._key = key
        self._header = header
        self._entries = entries

    @classmethod
    def create(cls, path, master, kdf=None):
        _check_master(master)
        path = Path(path)
        if path.exists():
            raise VaultError("A vault already exists here.")
        kdf = dict(kdf or DEFAULT_KDF)
        salt = os.urandom(SALT_BYTES)
        header = {"version": VERSION, "kdf": kdf, "salt": _b64(salt)}
        vault = cls(path, _derive_key(master, salt, kdf), header, [])
        vault._save()
        return vault

    @classmethod
    def open(cls, path, master):
        header, nonce, ciphertext = cls._read(path)
        salt = base64.b64decode(header["salt"])
        key = _derive_key(master, salt, header["kdf"])
        try:
            plain = AESGCM(key).decrypt(nonce, ciphertext, _associated_data(header))
        except InvalidTag:
            raise UnlockError("Wrong master password, or the vault file was changed.") from None
        return cls(path, key, header, json.loads(plain))

    @staticmethod
    def _read(path):
        try:
            raw = json.loads(Path(path).read_text("utf-8"))
            header = raw["header"]
            nonce = base64.b64decode(raw["nonce"], validate=True)
            ciphertext = base64.b64decode(raw["ciphertext"], validate=True)
            salt = base64.b64decode(header["salt"], validate=True)
            version, kdf = header["version"], header["kdf"]
            in_limits = set(kdf) == set(KDF_LIMITS) and all(
                type(kdf[name]) is int and low <= kdf[name] <= high
                for name, (low, high) in KDF_LIMITS.items()
            )
        except (KeyError, TypeError, ValueError, binascii.Error):
            raise CorruptVaultError("This file is not a readable vault.") from None
        if version != VERSION:
            raise CorruptVaultError("This vault was made by a different version.")
        if not in_limits or len(salt) != SALT_BYTES or len(nonce) != NONCE_BYTES:
            raise CorruptVaultError("This vault has unsafe settings, so it was not opened.")
        return header, nonce, ciphertext

    def _save(self):
        nonce = os.urandom(NONCE_BYTES)  # a nonce must never repeat with the same key
        plain = json.dumps(self._entries).encode("utf-8")
        ciphertext = AESGCM(self._key).encrypt(nonce, plain, _associated_data(self._header))
        body = {"header": self._header, "nonce": _b64(nonce), "ciphertext": _b64(ciphertext)}
        write_private(self.path, json.dumps(body, indent=2).encode("utf-8"))

    def _commit(self, entries):
        """Save first; only keep the change in memory if the save worked."""
        previous, self._entries = self._entries, entries
        try:
            self._save()
        except BaseException:
            self._entries = previous
            raise

    @staticmethod
    def _same(entry, website, username):
        return (entry["website"].casefold(), entry["username"]) == (website.casefold(), username)

    def entries(self):
        return sorted((dict(e) for e in self._entries), key=lambda e: e["website"].casefold())

    def search(self, text):
        text = text.strip().casefold()
        return [e for e in self.entries()
                if text in e["website"].casefold() or text in e["username"].casefold()]

    def has(self, website, username):
        return any(self._same(e, website.strip(), username.strip()) for e in self._entries)

    def put(self, website, username, password):
        """Add an entry, or replace the one with the same website and username."""
        self.put_many([{"website": website, "username": username, "password": password}])

    def put_many(self, items):
        entries = list(self._entries)
        for item in items:
            website, username = item["website"].strip(), item["username"].strip()
            if not (website and username and item["password"]):
                raise VaultError("Website, username and password are all needed.")
            entries = [e for e in entries if not self._same(e, website, username)]
            entries.append({"website": website, "username": username, "password": item["password"]})
        self._commit(entries)

    def delete(self, website, username):
        self._commit([e for e in self._entries if not self._same(e, website, username)])

    def change_master(self, current, new):
        _check_master(new)
        Vault.open(self.path, current)  # raises UnlockError if it is wrong
        old_key, old_header = self._key, self._header
        salt = os.urandom(SALT_BYTES)
        kdf = dict(DEFAULT_KDF)
        self._key = _derive_key(new, salt, kdf)
        self._header = {"version": VERSION, "kdf": kdf, "salt": _b64(salt)}
        try:
            self._save()
        except BaseException:
            self._key, self._header = old_key, old_header
            raise


def read_legacy(path):
    """Read the old plain-text data.json format."""
    try:
        data = json.loads(Path(path).read_text("utf-8"))
        return [{"website": site, "username": item["email"], "password": item["password"]}
                for site, item in data.items()]
    except (AttributeError, KeyError, TypeError, ValueError):
        raise VaultError("data.json is not in the old password manager format.") from None
