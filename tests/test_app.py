"""Drives the real window. Needs Tk and a display (use xvfb-run on a server)."""
import json
import sys
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import main

MASTER = "correct horse battery"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(main.messagebox, "askyesno", lambda *_a, **_k: True)
    try:
        window = main.App(tmp_path / "v" / "vault.json", tmp_path / "data.json")
    except tk.TclError as error:
        pytest.skip(str(error))
    yield window
    window.close()


def unlock(app, master=MASTER):
    app.master_entry.insert(0, master)
    if app.confirm_entry is not None:
        app.confirm_entry.insert(0, master)
    app.unlock()


def test_save_lock_unlock_copy(app):
    unlock(app)
    app._fill("GitHub", "me@example.com")
    app.generate()
    password = app.password.get()
    app.save()
    app.lock()
    assert app.vault is None

    unlock(app, "wrong horse battery")
    assert app.vault is None and "Wrong" in app.status.cget("text")
    app.master_entry.delete(0, "end")
    unlock(app)

    app.table.selection_set(app.table.get_children()[0])
    app.update()
    assert app.password.get() == password and app.password.cget("show") == "*"
    app.copy()
    assert app.clipboard_get() == password
    app.lock()
    assert app.clipboard_get() == ""


def test_clipboard_leaves_other_text_alone(app):
    unlock(app)
    app._fill("Site", "user", "pw-to-copy")
    app.copy()
    app.clipboard_clear()
    app.clipboard_append("something else")
    app._clear_clipboard()
    assert app.clipboard_get() == "something else"


def test_auto_lock(app, monkeypatch):
    monkeypatch.setattr(main, "LOCK_AFTER_MS", 30)
    unlock(app)
    app.after(120, app.quit)
    app.mainloop()
    assert app.vault is None


def test_import_moves_plain_text_passwords(app):
    app.legacy_path.write_text(json.dumps({"Example": {"email": "a@b.c", "password": "old"}}))
    unlock(app)
    assert app.vault.has("Example", "a@b.c")
    assert not app.legacy_path.exists()


def test_locking_during_a_question_changes_nothing(app, monkeypatch):
    unlock(app)
    app.vault.put("Site", "user", "original")
    app._fill("Site", "user", "replacement")

    def lock_then_yes(*_a, **_k):
        app.lock()
        return True
    monkeypatch.setattr(main.messagebox, "askyesno", lock_then_yes)
    app.save()
    unlock(app)
    assert app.vault.search("site")[0]["password"] == "original"
