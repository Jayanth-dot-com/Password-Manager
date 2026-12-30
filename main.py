"""Password Manager window. All encryption is in vault.py."""
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from generator import generate_password
from vault import MIN_MASTER_LENGTH, Vault, VaultError, read_legacy

HERE = Path(__file__).resolve().parent
LOCK_AFTER_MS = 5 * 60 * 1000
CLIPBOARD_CLEAR_MS = 20 * 1000


def default_vault_path():
    """Keep the vault outside the project folder, so it can't be committed."""
    if custom := os.environ.get("PASSWORD_VAULT"):
        return Path(custom).expanduser()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "password-manager" / "vault.json"


class App(tk.Tk):
    def __init__(self, vault_path=None, legacy_path=HERE / "data.json"):
        super().__init__()
        self.title("Password Manager")
        self.config(padx=30, pady=20)
        self.vault_path = Path(vault_path or default_vault_path())
        self.legacy_path = Path(legacy_path)
        self.vault = None
        self._lock_timer = None
        self._copied = None
        try:
            self.logo = tk.PhotoImage(file=HERE / "images" / "download.png")
        except tk.TclError:
            self.logo = None
        self.frame = ttk.Frame(self)
        self.frame.grid()
        for event in ("<Key>", "<Button>"):
            self.bind_all(event, self._restart_lock_timer, add="+")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.show_lock_screen()

    # ---- shared helpers ----
    def _new_screen(self):
        self.frame.destroy()
        self.frame = ttk.Frame(self)
        self.frame.grid()
        if self.logo:
            ttk.Label(self.frame, image=self.logo).grid(column=0, row=0, columnspan=4, pady=(0, 12))

    def _field(self, label, row, show=""):
        ttk.Label(self.frame, text=label).grid(column=0, row=row, sticky="e", padx=(0, 8), pady=3)
        entry = ttk.Entry(self.frame, width=32, show=show)
        entry.grid(column=1, row=row, columnspan=2, sticky="ew", pady=3)
        return entry

    def _say(self, text):
        self.status.config(text=text)

    def _ask(self, title, question):
        """Yes/no question. Counts as "no" if the vault auto-locked meanwhile."""
        return messagebox.askyesno(title, question) and self.vault is not None

    # ---- locking ----
    def _restart_lock_timer(self, _event=None):
        if self._lock_timer:
            self.after_cancel(self._lock_timer)
            self._lock_timer = None
        if self.vault:
            self._lock_timer = self.after(LOCK_AFTER_MS, self.lock)

    def lock(self):
        self.vault = None
        self._restart_lock_timer()
        self._clear_clipboard()
        for child in self.winfo_children():  # close any open dialog
            if isinstance(child, tk.Toplevel):
                child.destroy()
        self.show_lock_screen()

    def close(self):
        self._clear_clipboard()
        self.destroy()

    def show_lock_screen(self):
        self._new_screen()
        is_new = not self.vault_path.exists()
        self.master_entry = self._field("Master password:", 1, show="*")
        self.confirm_entry = self._field("Type it again:", 2, show="*") if is_new else None
        ttk.Button(self.frame, text="Create vault" if is_new else "Unlock", command=self.unlock).grid(
            column=1, row=3, columnspan=2, sticky="ew", pady=6)
        self.status = ttk.Label(self.frame, wraplength=360)
        self.status.grid(column=0, row=4, columnspan=4)
        if is_new:
            self._say(f"Use {MIN_MASTER_LENGTH} or more characters; a few random words work well. "
                      "It can't be recovered if you forget it.")
        self.frame.bind_all("<Return>", self._on_return)
        self.master_entry.focus()

    def _on_return(self, _event):
        if self.vault is None and self.focus_get() in (self.master_entry, self.confirm_entry):
            self.unlock()

    def unlock(self):
        master = self.master_entry.get()
        try:
            if self.confirm_entry is not None:
                if master != self.confirm_entry.get():
                    raise VaultError("The two passwords don't match.")
                self.vault_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                self.vault = Vault.create(self.vault_path, master)
            else:
                self.vault = Vault.open(self.vault_path, master)
        except (VaultError, OSError) as error:
            self._say(str(error))
            return
        self._restart_lock_timer()
        self.show_main_screen()
        self.offer_import()

    # ---- main screen ----
    def show_main_screen(self):
        self._new_screen()
        self.website = self._field("Website:", 1)
        self.username = self._field("Email/Username:", 2)
        self.password = self._field("Password:", 3, show="*")
        ttk.Button(self.frame, text="Generate", command=self.generate).grid(column=3, row=3, padx=(6, 0))
        self.reveal = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.frame, text="Show", variable=self.reveal, command=self._apply_reveal).grid(
            column=3, row=2, padx=(6, 0))
        for column, (text, command) in enumerate(
                (("Save", self.save), ("Copy password", self.copy), ("Delete", self.delete))):
            ttk.Button(self.frame, text=text, command=command).grid(
                column=column, row=4, sticky="ew", padx=2, pady=8)
        ttk.Button(self.frame, text="Clear", command=self.clear).grid(column=3, row=4, sticky="ew", padx=2)

        self.query = self._field("Search:", 5)
        self.query.bind("<KeyRelease>", lambda _e: self.refresh())
        self.table = ttk.Treeview(self.frame, columns=("website", "username"), show="headings", height=8)
        self.table.heading("website", text="Website")
        self.table.heading("username", text="Email/Username")
        self.table.grid(column=0, row=6, columnspan=4, sticky="ew", pady=6)
        self.table.bind("<<TreeviewSelect>>", self.select)
        ttk.Button(self.frame, text="Change master password", command=self.change_master).grid(
            column=0, row=7, columnspan=2, sticky="ew", padx=2)
        ttk.Button(self.frame, text="Lock now", command=self.lock).grid(
            column=2, row=7, columnspan=2, sticky="ew", padx=2)
        self.status = ttk.Label(self.frame, wraplength=420)
        self.status.grid(column=0, row=8, columnspan=4, pady=(8, 0))
        self.refresh()
        self.website.focus()

    def refresh(self):
        self.table.delete(*self.table.get_children())
        self.rows = {}
        for entry in self.vault.search(self.query.get()):
            row = self.table.insert("", "end", values=(entry["website"], entry["username"]))
            self.rows[row] = entry

    def _fill(self, website="", username="", password=""):
        for field, value in ((self.website, website), (self.username, username), (self.password, password)):
            field.delete(0, "end")
            field.insert(0, value)

    def _apply_reveal(self):
        self.password.config(show="" if self.reveal.get() else "*")

    def select(self, _event=None):
        if chosen := self.table.selection():
            self.reveal.set(False)
            self._apply_reveal()
            self._fill(**self.rows[chosen[0]])

    def clear(self):
        self._fill()
        self.website.focus()

    def generate(self):
        self.password.delete(0, "end")
        self.password.insert(0, generate_password())
        self._say("New password ready. Press Save to keep it.")

    def save(self):
        site, user, password = self.website.get(), self.username.get(), self.password.get()
        if self.vault.has(site, user) and not self._ask(
                "Replace password?", f"{site} already has a password for {user}. Replace it?"):
            return
        try:
            self.vault.put(site, user, password)
        except (VaultError, OSError) as error:
            self._say(str(error))
            return
        self._fill()
        self.refresh()
        self._say(f"Saved {site.strip()}.")

    def delete(self):
        site, user = self.website.get().strip(), self.username.get().strip()
        if not self.vault.has(site, user):
            self._say("Pick an entry from the list first.")
        elif self._ask("Delete?", f"Delete {user} at {site}? This can't be undone."):
            try:
                self.vault.delete(site, user)
            except OSError as error:
                self._say(str(error))
                return
            self._fill()
            self.refresh()
            self._say(f"Deleted {site}.")

    # ---- clipboard ----
    def copy(self):
        password = self.password.get()
        if not password:
            self._say("There is no password to copy.")
            return
        self.clipboard_clear()
        self.clipboard_append(password)
        self._copied = password
        self.after(CLIPBOARD_CLEAR_MS, self._clear_clipboard, password)
        self._say(f"Copied. The clipboard clears in {CLIPBOARD_CLEAR_MS // 1000} seconds.")

    def _clear_clipboard(self, only=None):
        """Clear our password, but leave anything the user copied since."""
        if self._copied is None or (only is not None and only != self._copied):
            return
        try:
            if self.clipboard_get() == self._copied:
                self.clipboard_clear()
                self.clipboard_append("")
        except tk.TclError:
            pass  # empty, or holds something that is not text
        self._copied = None

    # ---- master password and old data ----
    def change_master(self):
        answers = []
        for prompt in ("Current master password:", "New master password:", "New master password again:"):
            answer = simpledialog.askstring("Change master password", prompt, show="*", parent=self)
            if answer is None or self.vault is None:
                return
            answers.append(answer)
        current, new, again = answers
        if new != again:
            self._say("The two new passwords don't match.")
            return
        try:
            self.vault.change_master(current, new)
        except (VaultError, OSError) as error:
            self._say(str(error))
            return
        self._say("Master password changed.")

    def offer_import(self):
        if not self.legacy_path.exists() or not self._ask(
                "Old passwords found",
                "data.json holds passwords in plain text. Move them into the encrypted vault?"):
            return
        try:
            old = read_legacy(self.legacy_path)
            new = [e for e in old if not self.vault.has(e["website"], e["username"])]
            self.vault.put_many(new)
        except (VaultError, OSError) as error:
            self._say(str(error))
            return
        self.refresh()
        skipped = len(old) - len(new)
        note = f" {skipped} already in the vault were left as they are." if skipped else ""
        if self._ask("Delete the plain-text file?",
                               f"Moved {len(new)} passwords.{note} Delete data.json now?"):
            try:
                self.legacy_path.unlink()
            except OSError as error:
                self._say(str(error))
                return
        if self.vault is None:
            return
        self._say("Change these passwords on their websites: they were stored unprotected.")


if __name__ == "__main__":
    App().mainloop()
