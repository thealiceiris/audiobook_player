"""Drag-and-drop window: drop a book, pick a voice, get an .m4b."""

import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .convert import Cancelled, ConvertOptions, Progress, convert_book, render_preview
from .errors import AudiobookError
from .extract import SUPPORTED
from .pronounce import EXAMPLE_LEXICON, GLOBAL_LEXICON_PATH, load_lexicon
from .tts import DEFAULT_VOICE, VOICES, KokoroEngine, TTSEngine

PREVIEW_TEXT = (
    "The rain had not stopped for three days, and the river beneath the old stone bridge ran high and brown. "
    "“Are you coming?” Martha called. Nobody answered."
)

STYLE = """
QWidget { font-size: 13px; }
#drop { border: 2px dashed palette(mid); border-radius: 14px; padding: 28px; font-size: 15px; color: palette(text); }
#drop[hover="true"] { border-color: palette(highlight); background: palette(alternate-base); }
#status { color: palette(text); }
#status[error="true"] { color: #c62828; }
#hint { color: palette(placeholder-text); font-size: 12px; }
QProgressBar { border: none; background: palette(alternate-base); border-radius: 4px; height: 8px; }
QProgressBar::chunk { background: palette(highlight); border-radius: 4px; }
"""


def reveal_in_finder(path: Path) -> None:
    subprocess.run(["open", "-R", str(path)], check=False)


def _fmt_eta(seconds: float | None) -> str:
    if seconds is None:
        return "estimating time left…"
    if seconds < 90:
        return "under 2 minutes left"
    return f"about {round(seconds / 60)} min left"


class _Job(QObject):
    """Runs one conversion (or preview) on a worker thread."""

    progress = Signal(object)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[["_Job"], object]):
        super().__init__()
        self._fn = fn
        self.cancelled = False

    def run(self) -> None:
        try:
            self.done.emit(self._fn(self))
        except Cancelled:
            self.failed.emit("Cancelled. Drop the book again to pick up where it stopped.")
        except AudiobookError as e:
            self.failed.emit(str(e))
        except Exception as e:  # keep the window alive whatever happens
            self.failed.emit(f"Something went wrong: {e}")


class DropZone(QLabel):
    dropped = Signal(list)

    def __init__(self):
        super().__init__("Drop a book here\nEPUB, PDF or TXT — or click to choose")
        self.setObjectName("drop")
        self.setAlignment(Qt.AlignCenter)
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(140)

    def _set_hover(self, on: bool) -> None:
        self.setProperty("hover", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._set_hover(True)

    def dragLeaveEvent(self, e):
        self._set_hover(False)

    def dropEvent(self, e):
        self._set_hover(False)
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped.emit(paths)

    def mousePressEvent(self, e):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose books", str(Path.home()),
                                                "Books (*.epub *.pdf *.txt)")
        if files:
            self.dropped.emit([Path(f) for f in files])


class MainWindow(QMainWindow):
    queue_finished = Signal()

    def __init__(self, engine_factory: Callable[[], TTSEngine] = KokoroEngine):
        super().__init__()
        self._engine_factory = engine_factory
        self._engine: TTSEngine | None = None
        self._queue: list[Path] = []
        self._thread: QThread | None = None
        self._job: _Job | None = None

        self.setWindowTitle("Audiobook Converter")
        self.resize(440, 400)
        self.setStyleSheet(STYLE)

        self.drop = DropZone()
        self.drop.dropped.connect(self.enqueue)

        self.voice_box = QComboBox()
        for vid, label in VOICES.items():
            self.voice_box.addItem(label, vid)
        self.voice_box.setCurrentIndex(self.voice_box.findData(DEFAULT_VOICE))

        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(16, 26)  # ×0.05 → 0.80 … 1.30
        self.speed.setValue(20)
        self.speed_label = QLabel()
        self.speed.valueChanged.connect(self._update_speed_label)
        self._update_speed_label()

        self.preview_btn = QPushButton("Preview")
        self.preview_btn.clicked.connect(self._preview)
        self.lexicon_btn = QPushButton("Pronunciations…")
        self.lexicon_btn.clicked.connect(self._open_lexicon)

        self.status_label = QLabel("Ready.")
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)
        self.detail_label = QLabel("")
        self.detail_label.setObjectName("hint")
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._cancel)
        self.cancel_btn.hide()

        voice_row = QHBoxLayout()
        voice_row.addWidget(QLabel("Voice"))
        voice_row.addWidget(self.voice_box, 1)
        voice_row.addWidget(self.preview_btn)
        speed_row = QHBoxLayout()
        speed_row.addWidget(QLabel("Speed"))
        speed_row.addWidget(self.speed, 1)
        speed_row.addWidget(self.speed_label)
        tools_row = QHBoxLayout()
        tools_row.addWidget(self.lexicon_btn)
        tools_row.addStretch(1)
        tools_row.addWidget(self.cancel_btn)

        col = QVBoxLayout()
        col.setContentsMargins(20, 20, 20, 20)
        col.setSpacing(12)
        col.addWidget(self.drop)
        col.addLayout(voice_row)
        col.addLayout(speed_row)
        col.addSpacing(4)
        col.addWidget(self.status_label)
        col.addWidget(self.progress)
        col.addWidget(self.detail_label)
        col.addStretch(1)
        col.addLayout(tools_row)
        root = QWidget()
        root.setLayout(col)
        self.setCentralWidget(root)

    # ----- settings -----
    def _speed_value(self) -> float:
        return round(self.speed.value() * 0.05, 2)

    def _update_speed_label(self) -> None:
        self.speed_label.setText(f"{self._speed_value():.2f}×")

    def _voice(self) -> str:
        return self.voice_box.currentData()

    def _engine_instance(self) -> TTSEngine:
        if self._engine is None:
            self._engine = self._engine_factory()
        return self._engine

    def _set_status(self, text: str, error: bool = False) -> None:
        self.status_label.setText(text)
        self.status_label.setProperty("error", error)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    # ----- queue -----
    def enqueue(self, paths: list[Path]) -> None:
        self._queue.extend(Path(p) for p in paths)
        if self._thread is None:
            self._next()
        else:
            self._update_queue_hint()

    def _update_queue_hint(self) -> None:
        if self._queue:
            self.detail_label.setText(f"{len(self._queue)} more book(s) waiting")

    def _start(self, job: _Job, on_done) -> None:
        thread = QThread(self)
        job.moveToThread(thread)
        thread.started.connect(job.run)
        job.progress.connect(self._on_progress)
        job.done.connect(on_done)
        job.failed.connect(self._on_failed)
        job.done.connect(thread.quit)
        job.failed.connect(thread.quit)
        thread.finished.connect(self._on_thread_finished)
        self._thread, self._job = thread, job
        self.preview_btn.setEnabled(False)
        thread.start()

    def _next(self) -> None:
        if not self._queue:
            self.progress.hide()
            self.cancel_btn.hide()
            self.queue_finished.emit()
            return
        path = self._queue.pop(0)
        options = ConvertOptions(voice=self._voice(), speed=self._speed_value())
        self._set_status(f"Converting “{path.name}”…")
        self.detail_label.setText("Loading the voice model…" if self._engine is None else "")
        self.progress.setValue(0)
        self.progress.show()
        self.cancel_btn.show()

        def work(job: _Job):
            return convert_book(path, options, self._engine_instance(),
                                on_progress=job.progress.emit, should_cancel=lambda: job.cancelled)

        job = _Job(work)
        self._start(job, self._on_book_done)

    def _on_progress(self, p: Progress) -> None:
        self.progress.setValue(int(p.fraction * 1000))
        self._set_status(f"Chapter {p.chapter_index + 1} of {p.chapter_count} — {p.chapter_title}")
        hint = _fmt_eta(p.eta_seconds) if p.fraction < 1 else p.message
        if self._queue:
            hint += f"  ·  {len(self._queue)} more waiting"
        self.detail_label.setText(hint)

    def _on_book_done(self, out: Path) -> None:
        self._set_status(f"Done: {out.name}")
        self.detail_label.setText(str(out.parent))
        reveal_in_finder(out)

    def _on_failed(self, message: str) -> None:
        self._set_status(message, error=True)
        self.detail_label.setText("")

    def _on_thread_finished(self) -> None:
        self._thread.deleteLater()
        self._thread, self._job = None, None
        self.preview_btn.setEnabled(True)
        self._next()

    def _cancel(self) -> None:
        self._queue.clear()
        if self._job is not None:
            self._job.cancelled = True
            self.detail_label.setText("Stopping after the current sentence…")

    # ----- preview & pronunciations -----
    def _preview(self) -> None:
        if self._thread is not None:
            return
        voice, speed = self._voice(), self._speed_value()
        self._set_status("Preparing a preview…")

        def work(job: _Job):
            import soundfile as sf

            engine = self._engine_instance()
            audio = render_preview(PREVIEW_TEXT, voice, speed, engine, load_lexicon([GLOBAL_LEXICON_PATH]))
            with tempfile.TemporaryDirectory() as td:
                wav = Path(td) / "preview.wav"
                sf.write(wav, audio, engine.sample_rate)
                subprocess.run(["afplay", str(wav)], check=False)
            return None

        def done(_):
            self._set_status("Ready.")

        self._start(_Job(work), done)

    def _open_lexicon(self) -> None:
        if not GLOBAL_LEXICON_PATH.exists():
            GLOBAL_LEXICON_PATH.parent.mkdir(parents=True, exist_ok=True)
            GLOBAL_LEXICON_PATH.write_text(EXAMPLE_LEXICON, encoding="utf-8")
        subprocess.run(["open", "-e", str(GLOBAL_LEXICON_PATH)], check=False)
        self.detail_label.setText("Edit the list, save it, and it applies to the next conversion or preview.")

    def closeEvent(self, e):
        if self._job is not None:
            self._job.cancelled = True
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(5000)
        super().closeEvent(e)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Audiobook Converter")
    win = MainWindow()
    win.show()
    extra = [Path(a) for a in sys.argv[1:] if Path(a).suffix.lower() in SUPPORTED]
    if extra:
        win.enqueue(extra)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
