# Security review: before and after

A review of the first version of this project (commit `1874ad8`), and what replaced it.

## Findings

| # | Finding | Severity | Weakness |
|---|---|---|---|
| 1 | Passwords stored in plain text | Critical | [CWE-312](https://cwe.mitre.org/data/definitions/312.html) |
| 2 | No login of any kind | High | [CWE-306](https://cwe.mitre.org/data/definitions/306.html) |
| 3 | Passwords generated with a predictable generator | Medium | [CWE-338](https://cwe.mitre.org/data/definitions/338.html) |
| 4 | Password file could be committed to Git | Medium | [CWE-538](https://cwe.mitre.org/data/definitions/538.html) |
| 5 | Copied passwords stayed on the clipboard | Low | [CWE-316](https://cwe.mitre.org/data/definitions/316.html) |

### 1. Plain-text storage

`record_data()` wrote entries straight to `data.json`:

```json
{ "Example": { "email": "user@example.com", "password": "hunter2" } }
```

**Impact:** anyone who can read the file gets every password: another program running as the user, a backup, a stolen disk. The README said data was "stored securely", which was wrong.

**Fix:** entries are encrypted with AES-256-GCM. The key is derived from the master password with Argon2id (64 MiB, 3 iterations), above the OWASP minimum of 19 MiB and 2 iterations. Neither the master password nor the key is written to disk.

### 2. No login

Opening the app was enough to search any password. **Fix:** nothing can be read until the vault is unlocked, and it locks again after 5 minutes without activity.

### 3. Predictable generator

`random` is made for simulations. Its future output can be worked out from enough past output. **Fix:** `secrets`, which uses the operating system's secure source. The default length went from 12-18 to 20.

### 4. File inside the repository

`data.json` was written to the working folder with no `.gitignore`. It was never committed here (checked with `git log --all --name-only`), but one `git add .` would have done it. **Fix:** the vault lives in the user's data folder, readable only by its owner on Linux and macOS, and `.gitignore` covers both file names.

### 5. Clipboard

**Fix:** a copied password is cleared after 20 seconds, on lock and on exit, unless something else was copied since.

## Design decisions

- **Why GCM?** It encrypts and authenticates. A changed file fails to open instead of returning wrong data.
- **Why is the header authenticated too?** The salt and Argon2id settings must be readable before unlocking. They are passed to GCM as associated data, so editing them is detected.
- **Why limit the Argon2id settings?** They are read before anything can be verified. Without limits, an edited file could ask for enormous memory and freeze the computer.
- **Why a new nonce on every save?** Reusing a nonce with the same key breaks GCM.
- **Why one message for a wrong password and a changed file?** GCM can't tell them apart, so the app doesn't pretend to.

## What it does not protect against

- Malware or a keylogger while the vault is unlocked. Python also can't reliably wipe secrets from memory.
- A weak master password. Argon2id slows guessing down but doesn't stop it.
- Someone replacing the vault with an older copy of itself.
- Recovery of a deleted `data.json` from an SSD or a backup. That is why the app says to change imported passwords.
