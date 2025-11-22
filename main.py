# main.py
import sys
import os
import re
import json

from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QLabel,
    QPushButton,
    QHBoxLayout,
    QVBoxLayout,
    QTextEdit,
    QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer, Signal, QPoint, QObject, Slot, QThread
from PySide6.QtGui import QPixmap, QFont, QKeyEvent, QFontMetrics

from gemini_api import (
    default_ask_gemini,
    handle_code,
    handle_email,
    handle_save,
    handle_translate,
)
from features import handle_help, handle_memories, handle_notes, handle_browse

HERE = os.path.dirname(__file__)
ASSETS_DIR = os.path.join(HERE, "assets", "tux")
MANIFEST_PATH = os.path.join(ASSETS_DIR, "manifest.json")
_num_re = re.compile(r"(\d+)(?!.*\d)")


class QueryRouter:
    def __init__(self) -> None:
        self._commands = {}

    def register(self, name: str, handler):
        self._commands[name.lower()] = handler

    def handle(self, raw_query: str):
        text = raw_query.strip()

        if ":" in text:
            prefix, rest = text.split(":", 1)
            cmd = prefix.strip().lower()
            args = rest.strip()

            handler = self._commands.get(cmd)
            if handler:
                return handler(args)

        return default_ask_gemini(text)


router = QueryRouter()
router.register("help", handle_help)
router.register("code", handle_code)
router.register("email", handle_email)
router.register("save", handle_save)
router.register("translate", handle_translate)
router.register("mem", handle_memories)
router.register("note", handle_notes)
router.register("browse", handle_browse)


def _parse_query(query):
    return router.handle(query)


def _global_pos(event):
    try:
        return event.globalPosition().toPoint()
    except Exception:
        try:
            return event.globalPos()
        except Exception:
            return None


def _sorted_pngs(path):
    if not os.path.isdir(path):
        return []
    files = [f for f in os.listdir(path) if f.lower().endswith(".png")]

    def key(fn):
        m = _num_re.search(fn)
        return int(m.group(1)) if m else fn

    return [os.path.join(path, f) for f in sorted(files, key=key)]


def load_animation(name):
    return [QPixmap(p) for p in _sorted_pngs(os.path.join(ASSETS_DIR, name))]


class InputTextEdit(QTextEdit):
    def __init__(self, on_enter_callback=None, *a, **kw):
        super().__init__(*a, **kw)
        self._on_enter = on_enter_callback

    def keyPressEvent(self, ev: QKeyEvent):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and not (
            ev.modifiers() & Qt.ShiftModifier
        ):
            if callable(self._on_enter):
                self._on_enter()
            return
        super().keyPressEvent(ev)


# class ClickableLabel
class ClickableLabel(QLabel):
    clicked = Signal()

    def __init__(self, parent=None, drag_threshold=6):
        super().__init__(parent)
        self._press_global = None
        self._dragging = False
        self._drag_threshold = drag_threshold
        self._mouse_offset = None

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._press_global = _global_pos(ev)
            self._dragging = False
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if not self._press_global:
            return super().mouseMoveEvent(ev)
        gp = _global_pos(ev)
        if not gp:
            return super().mouseMoveEvent(ev)
        delta = gp - self._press_global
        if (
            abs(delta.x()) >= self._drag_threshold
            or abs(delta.y()) >= self._drag_threshold
        ):
            if not self._dragging:
                self._dragging = True
                parent = self.window()
                try:
                    wh = parent.windowHandle()
                    if (
                        wh is not None
                        and hasattr(wh, "startSystemMove")
                        and wh.startSystemMove()
                    ):
                        return
                except Exception:
                    pass
                if parent is not None:
                    self._mouse_offset = gp - parent.frameGeometry().topLeft()
            parent = self.window()
            if parent is not None and self._mouse_offset is not None:
                parent.move(gp - self._mouse_offset)
                ev.accept()
                return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            if not self._dragging:
                self.clicked.emit()
            self._press_global = None
            self._dragging = False
            self._mouse_offset = None
        super().mouseReleaseEvent(ev)


# class Worker
class GeminiWorker(QObject):
    started = Signal()
    finished = Signal(str)
    error = Signal(str)

    def __init__(self, query: str):
        super().__init__()
        self.query = query
        self._is_cancelled = False

    @Slot()
    def run(self):
        self.started.emit()
        try:
            if self._is_cancelled:
                self.error.emit("cancelled")
                return
            res = _parse_query(self.query)
            if self._is_cancelled:
                self.error.emit("cancelled")
                return
            text = res if isinstance(res, str) else str(res)
            self.finished.emit(text)
        except Exception as e:
            import traceback

            tb = traceback.format_exc()
            self.error.emit(f"{e}\n{tb}")

    def cancel(self):
        self._is_cancelled = True


# class Main window
class TuxWindow(QWidget):
    def __init__(self):
        super().__init__()
        # flags
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)

        # load manifest fps overrides
        fps_defaults = {"idle": 8, "backflip": 14, "scratch": 10}
        self.manifest = {}
        if os.path.isfile(MANIFEST_PATH):
            try:
                with open(MANIFEST_PATH, "r", encoding="utf-8") as fh:
                    self.manifest = json.load(fh)
            except Exception:
                self.manifest = {}

        # load animations (scratch optional)
        self.animations = {
            n: load_animation(n) for n in ("idle", "backflip", "scratch")
        }
        self.animations = {k: v for k, v in self.animations.items() if v}
        self.fps = {
            k: (
                int(self.manifest.get(k, {}).get("fps", fps_defaults[k]))
                if k in fps_defaults
                else fps_defaults.get(k, 8)
            )
            for k in fps_defaults
        }

        if "idle" not in self.animations:
            raise RuntimeError("idle animation missing in assets/tux/idle")

        # tuning: make sprite a bit larger
        self._scale_fraction = 0.8  # increase sprite size
        self._scale_all_frames()
        self._compute_sprite_fixed_size()

        # top row: sprite + close
        self.sprite = ClickableLabel(self)
        self.sprite.setScaledContents(False)
        self.sprite.setAlignment(Qt.AlignCenter)
        self.sprite.setFixedSize(self._sprite_w, self._sprite_h)
        self.sprite.clicked.connect(self._on_click)

        self.close_btn = QPushButton("✕")
        self.close_btn.setFixedSize(28, 28)
        self.close_btn.setStyleSheet(
            "QPushButton{background:rgba(0,0,0,0.45);color:white;border-radius:14px;border:1px solid rgba(255,255,255,0.12);font-weight:bold}"
            "QPushButton::hover{background:rgba(255,0,0,0.7)}"
        )
        self.close_btn.clicked.connect(lambda: QApplication.instance().quit())

        top_h = QHBoxLayout()
        top_h.setContentsMargins(6, 6, 6, 6)
        top_h.setSpacing(6)
        top_h.addWidget(self.sprite)
        top_h.addWidget(self.close_btn, alignment=Qt.AlignTop)

        # SINGLE IO BOX (auto-height)
        mono = QFont("Courier New", 11)
        self.io_box = InputTextEdit(on_enter_callback=self._on_action_triggered)
        self.io_box.setFont(mono)
        self.io_box.setPlaceholderText("Ask Tux something, or just say Hello !")
        self.io_box.setStyleSheet(
            "background:#0f0f0f; color:#e6e6e6; border-radius:6px; padding:6px;"
        )
        self.io_box.setAcceptRichText(False)
        # width smaller than before
        self._chat_width = 250
        self.io_box.setFixedWidth(self._chat_width)
        # initial height: single-line
        self._line_height = QFontMetrics(mono).height()
        self._io_padding = 14  # top+bottom padding approx (tweak)
        self._min_lines = 1
        self._max_lines = 10
        self._set_io_height_for_lines(self._min_lines)

        # action button
        self.action_btn = QPushButton("Ask Tux")
        self.action_btn.setFixedWidth(100)
        self.action_btn.clicked.connect(self._on_action_clicked)

        bottom_h = QHBoxLayout()
        bottom_h.setContentsMargins(6, 6, 6, 6)
        bottom_h.setSpacing(8)
        bottom_h.addWidget(self.io_box)
        bottom_h.addWidget(self.action_btn, alignment=Qt.AlignBottom)

        main_v = QVBoxLayout(self)
        main_v.setContentsMargins(0, 0, 0, 0)
        main_v.setSpacing(6)
        main_v.addLayout(top_h)
        main_v.addLayout(bottom_h)

        # animation state
        self.action = "idle"
        self.frames = self.animations.get("idle", [])
        self.index = 0
        self.one_shot = False

        self._apply_frame(0)

        # animation timer
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self._set_interval(self.action)
        self.timer.start()

        # worker
        self._thread = None
        self._worker = None

        # connect text change for auto-height
        self.io_box.textChanged.connect(self._on_io_text_changed)

        # dragging
        self._drag_offset = None
        self._resize_window()

    # scaling helpers
    def _scale_all_frames(self):
        scr = QApplication.primaryScreen()
        if not scr:
            return
        avail = scr.availableGeometry()
        max_w, max_h = int(avail.width() * self._scale_fraction), int(
            avail.height() * self._scale_fraction
        )
        for k, frames in list(self.animations.items()):
            scaled = []
            for p in frames:
                w, h = p.width(), p.height()
                if w > max_w or h > max_h:
                    s = min(max_w / w, max_h / h)
                    scaled.append(
                        p.scaled(
                            int(w * s),
                            int(h * s),
                            Qt.KeepAspectRatio,
                            Qt.SmoothTransformation,
                        )
                    )
                else:
                    scaled.append(p)
            self.animations[k] = scaled

    def _compute_sprite_fixed_size(self):
        max_w = 0
        max_h = 0
        for frames in self.animations.values():
            for p in frames:
                max_w = max(max_w, p.width())
                max_h = max(max_h, p.height())
        if max_w == 0:
            max_w = 64
        if max_h == 0:
            max_h = 64
        self._sprite_w = max_w
        self._sprite_h = max_h

    # io_box sizing
    def _set_io_height_for_lines(self, lines: int):
        lines = max(self._min_lines, min(self._max_lines, int(lines)))
        height = int(self._line_height * lines + self._io_padding)
        self.io_box.setFixedHeight(height)

    def _on_io_text_changed(self):
        text = self.io_box.toPlainText()
        if not text:
            # empty -> single-line appearance
            self._set_io_height_for_lines(1)
            return
        # count lines roughly by '\n' and wrapping: use document block count as better estimate
        doc = self.io_box.document()
        blocks = doc.blockCount()
        # also consider visual wrapping: approximate by dividing document layout height by line height
        layout_h = doc.size().height()
        approx_lines = max(blocks, int(layout_h / max(1.0, self._line_height)))
        self._set_io_height_for_lines(approx_lines)

    def _resize_window(self, fixed=False):
        # window width should fit chat width (independent of sprite)
        btn_w = self.close_btn.width()
        total_w = max(self._sprite_w + btn_w + 24, self._chat_width + btn_w + 36)
        total_h = self._sprite_h + 24 + self.io_box.height() + 24
        if fixed:
            self.setFixedSize(total_w, total_h)
        else:
            self.resize(total_w, total_h)

    def _set_interval(self, action):
        self.timer.setInterval(max(1, int(1000 / self.fps.get(action, 8))))

    def _apply_frame(self, idx):
        if self.frames:
            self.sprite.setPixmap(self.frames[idx])

    def _tick(self):
        if not self.frames:
            return
        self.index += 1
        if self.index >= len(self.frames):
            if self.one_shot:
                self.play("idle", loop=True)
                return
            self.index = 0
        self._apply_frame(self.index)

    def play(self, name, loop=True):
        f = self.animations.get(name)
        if not f:
            return
        self.action = name
        self.frames = f
        self.index = 0
        self.one_shot = not loop
        self._set_interval(name)
        self._apply_frame(0)
        self._resize_window(fixed=False)

    def _on_click(self):
        if self.one_shot:
            return
        if self.animations.get("backflip"):
            self.play("backflip", loop=False)

    # Enter callback from InputTextEdit
    def _on_action_triggered(self):
        self._on_action_clicked()

    def _on_action_clicked(self):
        if self.action_btn.text() == "Ask Tux":
            query = self.io_box.toPlainText().strip()
            if not query:
                return
            # disable editing & button
            self.io_box.setReadOnly(True)
            self.action_btn.setEnabled(False)
            # show thinking text
            self.io_box.setPlainText("Tux is thinking...")
            self._on_io_text_changed()  # adjust height for thinking line
            # start worker
            self._start_worker(query)
        else:
            # Reset
            self.io_box.clear()
            self.io_box.setReadOnly(False)
            self.io_box.setFocus()
            self.action_btn.setText("Ask Tux")
            self.action_btn.setEnabled(True)
            self._on_io_text_changed()
            self._resize_window()

    def _start_worker(self, query: str):
        self._thread = QThread()
        self._worker = GeminiWorker(query)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.started.connect(self._on_worker_started, Qt.QueuedConnection)
        self._worker.finished.connect(self._on_worker_finished, Qt.QueuedConnection)
        self._worker.error.connect(self._on_worker_error, Qt.QueuedConnection)
        self._worker.finished.connect(self._thread.quit, Qt.QueuedConnection)
        self._worker.error.connect(self._thread.quit, Qt.QueuedConnection)
        self._worker.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _on_worker_started(self):
        if "scratch" in self.animations:
            self.play("scratch", loop=True)

    def _on_worker_finished(self, text: str):
        self.io_box.setPlainText(text)
        self._on_io_text_changed()
        self.action_btn.setText("Reset")
        self.action_btn.setEnabled(True)
        self.play("idle", loop=True)
        self._resize_window()

    def _on_worker_error(self, err: str):
        self.io_box.setPlainText(f"Error: {err}")
        self._on_io_text_changed()
        self.action_btn.setText("Reset")
        self.action_btn.setEnabled(True)
        self.play("idle", loop=True)
        self._resize_window()

    # dragging fallback
    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            gp = _global_pos(ev)
            if gp:
                self._drag_offset = gp - self.frameGeometry().topLeft()
                ev.accept()
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._drag_offset and (ev.buttons() & Qt.LeftButton):
            gp = _global_pos(ev)
            if gp:
                try:
                    wh = self.windowHandle()
                    if (
                        wh is not None
                        and hasattr(wh, "startSystemMove")
                        and wh.startSystemMove()
                    ):
                        self._drag_offset = None
                        return
                except Exception:
                    pass
                self.move(gp - self._drag_offset)
                ev.accept()
                return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        self._drag_offset = None
        super().mouseReleaseEvent(ev)

    def closeEvent(self, ev):
        if self._worker and isinstance(self._worker, GeminiWorker):
            try:
                self._worker.cancel()
            except Exception:
                pass
        QApplication.instance().quit()
        super().closeEvent(ev)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = TuxWindow()
    screen = app.primaryScreen()
    if screen:
        rect = screen.availableGeometry()
        w.move(rect.center() - QPoint(w.width() // 2, w.height() // 2))
    w.show()
    sys.exit(app.exec())
