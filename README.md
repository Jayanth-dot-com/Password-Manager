# Password Manager

A desktop password manager in Python and Tkinter. Passwords are kept in one encrypted file, unlocked with a master password.

The first version of this project stored every password in plain text. [SECURITY_REVIEW.md](SECURITY_REVIEW.md) explains what was wrong, how it could be abused, and how each problem was fixed.

![Main window](images/screenshot.png)

## Features

- Encrypted vault: AES-256-GCM, with the key derived from your master password by Argon2id
- Detects a vault file that has been changed
- Password generator based on the operating system's secure randomness
- Search, and more than one account per website
- Locks itself after 5 minutes without activity
- Clears a copied password from the clipboard after 20 seconds
- Imports the old plain-text `data.json`, then offers to delete it

## Run it

Needs Python 3.10 or newer with Tk (`sudo apt install python3-tk` on Debian/Ubuntu, `sudo pacman -S tk` on Arch).

```
git clone https://github.com/Jayanth-dot-com/Password-Manager.git
cd Password-Manager
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

The vault is saved outside this folder so it can't be committed by accident:

- Linux and macOS: `~/.local/share/password-manager/vault.json`
- Windows: `%APPDATA%\password-manager\vault.json`

Set `PASSWORD_VAULT` to use another file. **A forgotten master password can't be recovered.**

## Tests

```
pip install pytest
python -m pytest
```

## Code

| File | Job |
|---|---|
| `vault.py` | Encryption, file format, saving |
| `generator.py` | Password generator |
| `main.py` | The window |
| `tests/` | Vault tests, and tests that drive the real window |

## Limits

This is a learning project and has not been independently audited. For passwords that matter, use an established manager such as Bitwarden or KeePassXC. It can't protect you from malware on an unlocked computer, and a clipboard-history tool may keep its own copy of what you copy.

## License

MIT
