from pathlib import Path

import pytest

import audiobook.convert as convert_mod
import audiobook.gui as gui
from conftest import FakeEngine


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(convert_mod, "GLOBAL_LEXICON_PATH", tmp_path / "no-global.txt")
    revealed = []
    monkeypatch.setattr(gui, "reveal_in_finder", revealed.append)
    return revealed


def _txt(tmp_path: Path) -> Path:
    p = tmp_path / "Tiny.txt"
    p.write_text("Chapter 1\n\nHello there. Bye now.\n", encoding="utf-8")
    return p


def test_converts_dropped_book(qtbot, tmp_path, _isolate):
    win = gui.MainWindow(engine_factory=FakeEngine)
    qtbot.addWidget(win)
    with qtbot.waitSignal(win.queue_finished, timeout=20000):
        win.enqueue([_txt(tmp_path)])
    out = tmp_path / "Tiny - Unknown.m4b"
    assert out.exists()
    assert win.status_label.text().startswith("Done:")
    assert _isolate == [out]


def test_error_shown_and_window_survives(qtbot, tmp_path):
    win = gui.MainWindow(engine_factory=FakeEngine)
    qtbot.addWidget(win)
    bad = tmp_path / "x.docx"
    bad.write_text("x")
    with qtbot.waitSignal(win.queue_finished, timeout=20000):
        win.enqueue([bad])
    assert "EPUB" in win.status_label.text()
    with qtbot.waitSignal(win.queue_finished, timeout=20000):
        win.enqueue([_txt(tmp_path)])
    assert win.status_label.text().startswith("Done:")


def test_selected_voice_is_used(qtbot, tmp_path):
    eng = FakeEngine()
    win = gui.MainWindow(engine_factory=lambda: eng)
    qtbot.addWidget(win)
    win.voice_box.setCurrentIndex(win.voice_box.findData("bm_george"))
    with qtbot.waitSignal(win.queue_finished, timeout=20000):
        win.enqueue([_txt(tmp_path)])
    assert eng.calls and all(v == "bm_george" for _, v, _ in eng.calls)
