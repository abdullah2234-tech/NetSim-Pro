"""NetSim Pro: replay immutable engine snapshots using a Qt desktop view."""

import csv
import json
import os
import sys
import time
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import art
import projects
import team
from engine import (
    ACKONLY,
    BIT,
    GBN,
    HOST_A,
    HOST_B,
    IDEAL,
    NAK,
    PROTOCOLS,
    SCENARIOS,
    SR,
    STOP,
    TCP,
    UDP,
    Config,
    Simulation,
    Sockets,
    comparison,
    preset,
)

INK = "#172923"
MUTED = "#53645E"
LINE = "#E3E8E4"
BG = "#F7F8F5"
WHITE = "#FFFFFF"
PURPLE = "#244E3D"
LILAC = "#E4F2E9"
TEAL = "#18634A"
MINT = "#D5F3E0"
RED = "#A82E3E"
ROSE = "#FFE5E6"
BLUE = "#305DA8"
SKY = "#E2EDFD"
GOLD = "#8C4C12"
SAND = "#FFECCF"
HERE = Path(__file__).resolve().parent
ICON = HERE / "NetSim.ico"
PAGES = ["Simulator", "Compare", "Sockets", "Live demo"]
LABELS = {
    UDP: "No handshake. Check each datagram and discard damaged data.",
    IDEAL: "An ideal channel is assumed. A flipped bit can reach the app.",
    NAK: "ACK and NAK recover data errors. Damaged feedback can cause duplicates.",
    BIT: "A one-bit sequence number lets the receiver reject duplicate data.",
    ACKONLY: "A repeated ACK replaces the NAK. There is still no loss timer.",
    STOP: "Send one packet, wait for an ACK and retry after a timeout.",
    GBN: "A cumulative ACK moves the window. Timeout resends all outstanding data.",
    SR: "Keep out-of-order data and retry only the packet whose timer expires.",
    TCP: "The sender respects both the receiver window and congestion window.",
}

STYLE = """
QTabWidget::pane {border:none;background:white;} QTabBar::tab{padding:12px 19px;background:white;color:#56635E;font:15px "Segoe UI";} QTabBar::tab:selected{color:#193C2F;border-bottom:2px solid #193C2F;} QComboBox::drop-down{border:none;width:30px;} QComboBox::down-arrow{image:none;} QDialog,QMenu {background:white;color:#1D2E29;font: 14px 'Segoe UI';}
QLabel {background:transparent; color:#33463F; font: 14px 'Segoe UI';}
QPushButton,QLineEdit,QSpinBox,QComboBox,QPlainTextEdit {border:1px solid #DFE5DF;color:#1D2E29;
 background:#F8FAF7;border-radius:7px;padding:6px;font:14px 'Segoe UI';min-height:20px;}
QLineEdit:disabled,QComboBox:disabled{background:#F4F5F5;color:#8D9893;border-color:#EFF1EF;}
QPushButton {padding:7px 16px;font-weight:600;}
QPushButton:hover,QMenu::item:selected {background:#E5F3EA;color:#214D3E;}
QPushButton#primary {background:#214D3E;color:white;border:1px solid #214D3E;}
QMenu {border:1px solid #DDE2F0;padding:5px;}
QMenu::item {padding:8px 22px;}
QLineEdit:focus,QSpinBox:focus,QComboBox:focus {border:1px solid #214D3E;}
"""


def event_color(k):
    if k in ("ACK", "Confirm", "SYN ACK", "Old ACK"):
        return (BLUE, SKY)
    if k in ("Deliver", "Complete", "Demux"):
        return (TEAL, MINT)
    if k in ("Loss", "ACK loss", "Discard", "Stalled", "Partial", "Damaged", "ACK error"):
        return (RED, ROSE)
    if k in ("Timeout", "Buffer", "Duplicate", "Corrupt", "NAK", "NAK in"):
        return (GOLD, SAND)
    return (PURPLE, LILAC)


from PySide6.QtGui import QIntValidator


class Number(QLineEdit):
    """A numeric editor with visible bounds and keyboard increment support."""

    def __init__(self, low, high, value):
        super().__init__(str(value))
        self.low, self.high = low, high
        self.setValidator(QIntValidator(low, high, self))
        self.setPlaceholderText(f"{low} to {high}")
        self.setTextMargins(2, 0, 52, 0)

    def value(self):
        try:
            return int(self.text().strip())
        except ValueError:
            return -1

    def setValue(self, value):
        self.setText(str(max(self.low, min(self.high, value))))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Up, Qt.Key_Down):
            self.setValue(self.value() + (1 if e.key() == Qt.Key_Up else -1))
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if e.position().x() >= self.width() - 58 and e.button() == Qt.LeftButton:
            self.setValue(self.value() + (1 if e.position().x() > self.width() - 29 else -1))
            self.setFocus()
        else:
            super().mousePressEvent(e)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x = self.width() - 43
        y = self.height() / 2
        for j in range(2):
            color = TEAL if self.isEnabled() else "#B8C1BD"
            p.setPen(QPen(QColor(color), 1.65, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x - 5, y), QPointF(x + 5, y))
            if j:
                p.drawLine(QPointF(x, y - 5), QPointF(x, y + 5))
            x += 27
        p.end()


class MenuField(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x = self.width() - 18
        y = self.height() / 2
        art.curve(p, MUTED, x - 5, y - 2, (x, y + 3), (x + 5, y - 2), width=1.7)
        p.end()


SHORTCUTS = {
    "Play": "Space to play or pause",
    "Pause": "Space to pause",
    "Back": "Left arrow",
    "Step": "Right arrow",
    "Reset": "Home",
    "Finish": "End",
    "Track": "Use the arrow keys to step",
    "Live demo": "F11 switches full screen on and off",
}


class Settings(QDialog):
    """One page per decision, with related fields kept together."""

    def __init__(self, parent, c):
        super().__init__(parent)
        self.setWindowTitle("Simulation settings")
        self.setMinimumWidth(530)
        self.controls = {}
        self.tabs = QTabWidget()
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.addWidget(self.tabs)

        def section(name, note):
            page = QWidget()
            page.setStyleSheet("background:white;")
            self.tabs.addTab(page, name)
            self.form = QFormLayout(page)
            self.form.setContentsMargins(5, 14, 5, 10)
            self.form.setHorizontalSpacing(42)
            self.form.setVerticalSpacing(11)
            self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            label = QLabel(note)
            label.setMinimumWidth(410)
            label.setWordWrap(True)
            label.setStyleSheet('color:#516762; font:14px "Segoe UI";padding-bottom:8px;')
            self.form.addRow(label)

        def field(key, title, lo=0, hi=100, items=None):
            value = getattr(c, key)
            if items:
                w = MenuField()
                w.addItems(items)
                w.setCurrentText(value)
            elif key == "message":
                w = QLineEdit(value)
                w.setPlaceholderText("Use generated data")
            else:
                w = Number(lo, hi, value)
                w.setMinimumWidth(228)
                help_text = {
                    "window": "Go-Back-N and Selective Repeat sender window. ",
                    "rwnd": "Selective Repeat and TCP receive capacity. ",
                    "timeout": "Time before retrying an unconfirmed packet. ",
                    "capacity": "Maximum data packets travelling on the link. ",
                }
                w.setToolTip(help_text.get(key, "") + f"From {lo} to {hi}")
            w.setAccessibleName(title)
            self.form.addRow(title, w)
            self.controls[key] = w

        section(
            "Data",
            "Enter a message or leave it blank to generate a file. Each run supports up to 128 segments.",
        )
        field("protocol", "Protocol", items=PROTOCOLS)
        field("message", "Message")
        field("size", "Generated size (bytes)", 1, 65535)
        field("mss", "Segment payload (bytes)", 1, 1024)
        field("source", "Source port", 1, 65535)
        field("dest", "Destination port", 1, 65535)
        section(
            "Network",
            "Delay applies in each direction. Slots count segments. The link drops excess packets when all its slots are in use.",
        )
        field("delay", "One-way delay (ms)", 5, 500)
        field("timeout", "Timeout (ms)", 10, 3000)
        field("window", "GBN / SR send slots", 1, 16)
        field("rwnd", "SR / TCP receive slots", 1, 32)
        field("capacity", "Link slots", 1, 32)
        field("seed", "Random seed", 0, 99999)
        self.rtt = QLabel()
        self.suggest = QPushButton("Use suggested")
        self.suggest.clicked.connect(lambda: self.controls["timeout"].setValue(self.recommended()))
        self.form.addRow(self.rtt, self.suggest)
        self.reason = QLabel()
        self.reason.setStyleSheet('color:#3E6255;font:13px "Segoe UI";')
        self.form.addRow(self.reason)
        section(
            "Faults",
            "Choose one packet to interrupt or apply a probability to each attempt. Only protocols with feedback use ACK faults.",
        )
        field(
            "fault",
            "One-time fault",
            items=["None", "Drop data", "Flip data", "Drop ACK", "Flip ACK"],
        )
        field("target", "Packet number", 1, 128)
        field("loss", "Data loss (%)")
        field("corrupt", "Data corruption (%)")
        field("ackloss", "ACK loss (%)")
        field("ackbad", "ACK corruption (%)")
        self.ack_note = QLabel()
        self.ack_note.setStyleSheet("color:#81511C")
        self.form.addRow(self.ack_note)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet('font:13px "Segoe UI";color:#A82E3E')
        root.addWidget(self.error)
        row = QHBoxLayout()
        root.addLayout(row)
        self.preview = QLabel()
        row.addWidget(self.preview)
        row.addStretch()
        for name, fn in [("Cancel", self.reject), ("Apply", self.accept)]:
            b = QPushButton(name)
            if name == "Apply":
                b.setObjectName("primary")
                b.setDefault(True)
            b.clicked.connect(fn)
            row.addWidget(b)
        for w in self.controls.values():
            signal = (
                w.textChanged
                if isinstance(w, QLineEdit)
                else w.currentTextChanged
                if isinstance(w, QComboBox)
                else w.valueChanged
            )
            signal.connect(self.refresh)
        self.refresh()

    def read(self):
        return Config(
            **{
                k: (
                    w.value()
                    if isinstance(w, Number)
                    else w.text()
                    if isinstance(w, QLineEdit)
                    else w.currentText()
                )
                for k, w in self.controls.items()
            }
        )

    def recommended(self):
        return max(15, self.controls["delay"].value() * 5 // 2 + 5)

    def refresh(self, *args):
        w = self.controls
        p = w["protocol"].currentText()
        self.setWindowTitle("Simulation settings    /    " + p)
        self.reason.setText(
            {
                GBN: "Go-Back-N uses a sender window and a one-packet receiver.",
                SR: "Selective Repeat uses both send and receive windows.",
                TCP: "TCP adjusts its own send limit using congestion and receive windows.",
            }.get(
                p,
                "No sliding window or timer is used."
                if p in (UDP, IDEAL)
                else "Stop-and-wait sends one packet at a time.",
            )
        )
        feedback = p not in (UDP, IDEAL)
        timed = p in (STOP, SR, GBN, TCP)
        for key, enabled in [
            ("ackloss", feedback),
            ("ackbad", feedback),
            ("timeout", timed),
            ("rwnd", p in (SR, TCP)),
            ("window", p in (SR, GBN)),
        ]:
            w[key].setEnabled(enabled)
        self.ack_note.setText("" if feedback else "This protocol sends no acknowledgments.")
        f = w["fault"]
        for i in [3, 4]:
            f.model().item(i).setEnabled(feedback)
        if not feedback and f.currentIndex() >= 3:
            with QSignalBlocker(f):
                f.setCurrentIndex(0)
        c = self.read()
        rtt = 2 * c.delay
        short = timed and c.timeout <= rtt
        self.rtt.setText(f"Round trip   {max(0, rtt)} ms")
        self.rtt.setStyleSheet("color:#994610" if short else "color:#18634A")
        self.suggest.setText(f"Use suggested   {self.recommended()} ms")
        self.suggest.setEnabled(timed)
        self.controls["size"].setEnabled(not c.message)
        self.controls["target"].setEnabled(c.fault != "None")
        if c.mss <= 0 or (not c.message and c.size <= 0):
            self.preview.setText("Enter a size")
            self.error.setText("File size and segment payload must be positive.")
            return
        n = len(c.data())
        self.preview.setText(f"{n} B   /   {(n + c.mss - 1) // c.mss} segments")
        self.error.clear()
        if short:
            self.error.setText("Timeout is at or below the round trip. Early retries may occur.")
        parts = (n + c.mss - 1) // c.mss
        if parts > 128:
            self.error.setText("Increase segment size to keep the packet count at 128 or fewer.")
        elif c.fault != "None" and c.target > parts:
            self.error.setText(
                f"On Faults, choose a packet between 1 and {parts} or set the fault to None."
            )

    def accept(self):
        self.result_config = self.read()
        for i, (key, w) in enumerate(self.controls.items()):
            if isinstance(w, Number) and not w.low <= w.value() <= w.high:
                if not w.isEnabled():
                    w.setValue(w.low)
                    self.result_config = self.read()
                    continue
                self.tabs.setCurrentIndex(i // 6)
                w.setFocus()
                self.error.setText(f"Choose a value between {w.low} and {w.high}.")
                return
        try:
            self.result_config.validate()
        except ValueError as exc:
            self.error.setText(str(exc))
            self.tabs.setCurrentIndex(2 if "existing" in str(exc) else 0)
            return
        if self.result_config.protocol in (UDP, IDEAL):
            self.result_config = replace(self.result_config, ackloss=0, ackbad=0)
        super().accept()


class Composer(QLineEdit):
    """Shortcut keys stay with the editor while the student is typing."""

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.parent().discard_draft()
            return
        super().keyPressEvent(event)


class Delivery(QDialog):
    def __init__(self, parent, c):
        super().__init__(parent)
        self.setWindowTitle("Try delivery")
        self.setMinimumWidth(544)
        self.c = c
        self.sock = Sockets(c)
        form = QFormLayout(self)
        form.setContentsMargins(26, 22, 26, 22)
        form.setVerticalSpacing(14)
        label = QLabel("Send a test message")
        label.setStyleSheet('font:600 22px "Segoe UI";color:#19392E;')
        form.addRow(label)
        form.addRow(
            QLabel(
                "Inbox    "
                + str(c.source)
                + " → "
                + str(c.dest)
                + "        Chat    "
                + str(self.sock.clients["Chat"])
                + " → "
                + str(self.sock.other)
            )
        )
        self.protocol = MenuField()
        self.protocol.addItems([UDP, TCP])
        self.protocol.setCurrentText(TCP if c.protocol == TCP else UDP)
        self.msg = QLineEdit("Hello from the lab")
        self.msg.setMaxLength(150)
        self.src = Number(1, 65535, self.sock.clients["Chat"])
        self.dst = Number(1, 65535, self.sock.other)
        for name, field in [
            ("Protocol", self.protocol),
            ("Message", self.msg),
            ("Source port", self.src),
            ("Destination port", self.dst),
        ]:
            form.addRow(name, field)
        self.note = QLabel("Change only the source port and try both protocols.")
        self.note.setTextFormat(Qt.PlainText)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(68)
        form.addRow(self.note)
        row = QHBoxLayout()
        row.setSpacing(9)
        for name, fn in [
            ("Inbox ports", lambda: self.route(False)),
            ("Chat ports", lambda: self.route(True)),
            ("Done", self.accept),
            ("Send", self.send),
        ]:
            btn = QPushButton(name)
            btn.clicked.connect(fn)
            if name == "Send":
                btn.setDefault(True)
                btn.setObjectName("primary")
            row.addWidget(btn)
        form.addRow(row)

    def route(self, chat):
        self.src.setValue(self.sock.clients["Chat"] if chat else self.c.source)
        self.dst.setValue(self.sock.other if chat else self.c.dest)

    def send(self):
        s, d = self.src.value(), self.dst.value()
        msg = self.msg.text()
        p = self.protocol.currentText()
        if not msg or not (1 <= s <= 65535 and 1 <= d <= 65535):
            self.note.setText("Enter a message and ports from 1 to 65535.")
            return
        test = Sockets(replace(self.c, protocol=p))
        app = test.deliver(s, d, msg.encode())
        reason = "No matching connection" if p == TCP else "No socket on this port"
        status = (app + " received “" + test.mail[app][-1].decode() + "”") if app else reason
        self.note.setText(f"{p}    {s} → {d}\n" + status)
        self.note.setStyleSheet(
            "padding:10px;border-radius:12px;background:"
            + ("#DEF5EA;color:#144635" if app else "#FFF0D9;color:#7C4117")
        )
        if self.parent().c.protocol != p:
            self.parent().change_protocol(p)
        self.parent().probe = (p, s, d, status, app)
        self.parent().update()
        return app


def save_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(dict.fromkeys((k for row in rows for k in row))))
        w.writeheader()
        w.writerows(rows)


class Lab(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NetSim Pro 3  |  Transport layer lab")
        self.setWindowIcon(QIcon(str(ICON)))
        self.commands = []
        for shortcut, action in [
            ("Ctrl+S", self.save_project),
            ("Ctrl+O", self.open_project),
            ("Ctrl+N", self.new_run),
        ]:
            command = QShortcut(QKeySequence(shortcut), self)
            command.activated.connect(lambda fn=action: fn() if self.commit_message() else None)
            self.commands.append(command)
        self.setMinimumSize(900, 570)
        self.resize(1280, 800)
        self.setMouseTracking(True)
        self.page = 4
        self.init_workspace()
        self.hover = ""
        self.hits = []
        self.speed = 2
        self.scenario = "Clean link"
        self.demo = 0
        self.panel = 0
        self.bench = comparison()
        self.compare_name = "Lost packet"
        self.measure = "time_ms"
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.load(preset(self.scenario), self.scenario)
        self.index = 0
        self.focus_key = None
        self.details = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.playing = False
        self.phase = 1.0

    def load(self, c, name="Custom"):
        self.playing = False
        self.timer.stop()
        if hasattr(self, "sim") and self.page == 0 and (self.index or self.scenario == "Custom"):
            self.remember()
        self.scenario = name
        self.edited = False
        self.editor.setText(c.message)
        self.editor.setPlaceholderText(f"Type a message or use {c.size:,} generated bytes")
        self.probe = None
        self.c = c
        self.sim = Simulation(c).run()
        self.events = self.sim.events
        self.index = 0
        self.phase = 1.0
        self.panel = int(c.protocol == TCP)
        self.details = False
        self.focus_key = None
        self.update()

    def switch(self, p):
        self.pause()
        if self.page == 0 and p != 0 and (self.index or self.scenario == "Custom"):
            self.remember()
        if p == 1 and self.page != 1:
            self.reset_chart()
        self.page = p
        self.focus_key = None
        self.hover = ""
        self.update()

    def pause(self):
        self.timer.stop()
        self.playing = False
        self.phase = 1.0
        self.update()

    def seek(self, j):
        self.pause()
        self.index = max(0, min(len(self.events) - 1, j))
        self.update()

    def play(self):
        if self.playing:
            self.pause()
            return
        if self.index == len(self.events) - 1:
            self.index = 0
        self.remember()
        self.playing = True
        self.phase = 0
        self.clock = time.monotonic()
        self.timer.start(22)
        self.update()

    def tick(self):
        now = time.monotonic()
        self.phase += (now - self.clock) * self.speed / 0.48
        self.clock = now
        if self.phase >= 1:
            if self.index + 1 >= len(self.events):
                self.pause()
                return
            self.index += 1
            self.phase = 0
        self.update()

    def settings(self):
        self.pause()
        dlg = Settings(self, self.c)
        if dlg.exec():
            self.load(dlg.result_config)
            self.switch(2 if self.page == 2 else 0)

    def export(self):
        self.pause()
        menu = QMenu(self)
        actions = [
            ("Event log (.csv)", "events.csv"),
            ("Run with settings (.json)", "run.json"),
            ("All 45 comparisons (.csv)", "comparison.csv"),
            ("Current view (.png)", "screen.png"),
        ]
        if self.page == 1:
            actions.insert(0, ("Shown comparison (.csv)", "shown.csv"))
        for label, path in actions:
            menu.addAction(label).triggered.connect(lambda checked=False, p=path: self.save(p))
        menu.addSeparator()
        menu.addAction("Lab notes (.pdf)").triggered.connect(lambda: team.edit(self))
        menu.exec(self.mapToGlobal(self.toPoint(970, 64)))

    def save(self, filename):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save evidence",
            team.suggested("NetSim-" + filename),
            "Files (*." + filename.split(".")[-1] + ")",
        )
        if not path:
            return
        try:
            if filename.endswith("csv"):
                save_csv(
                    path,
                    self.result_rows()
                    if filename.startswith("shown")
                    else self.bench
                    if filename.startswith("comparison")
                    else self.events,
                )
            elif filename.endswith("json"):
                Path(path).write_text(
                    json.dumps(
                        dict(
                            config=asdict(self.c),
                            position=self.index,
                            stats=self.sim.stats,
                            events=self.events,
                        ),
                        indent=2,
                    ),
                    encoding="utf8",
                )
            elif not self.grab().save(path, "PNG"):
                raise OSError("Cannot write this image.")
        except OSError as e:
            QMessageBox.warning(self, "Export failed", str(e))

    def choose(self, x, y, items, current, fn):
        self.pause()
        menu = QMenu(self)
        for item in items:
            a = menu.addAction(str(item))
            a.setCheckable(True)
            a.setChecked(item == current)
            a.triggered.connect(lambda _=False, item=item: fn(item))
        menu.exec(self.mapToGlobal(self.toPoint(x, y)))
        self.update()

    def toPoint(self, x, y):
        return QPointF(self.ox + self.scale * x, self.oy + self.scale * y).toPoint()

    def local(self, e):
        return QPointF(
            (e.position().x() - self.ox) / self.scale, (e.position().y() - self.oy) / self.scale
        )

    def mouseMoveEvent(self, e):
        pt = self.local(e)
        key = next((key for r, key, f in reversed(self.hits) if r.contains(pt)), "")
        if key != self.hover:
            self.hover = key
            if self.page == 4:
                self.motion.start(16)
            self.setToolTip(SHORTCUTS.get(key, ""))
            self.setCursor(Qt.PointingHandCursor if key else Qt.ArrowCursor)
            self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        pt = self.local(e)
        if self.page == 0 and self.edited:
            if self.draft()[0] is None:
                for r, key, fn in self.hits:
                    if key in ("Discard", "Repair", "Configure session") and r.contains(pt):
                        if key == "Discard":
                            self.discard_draft()
                        else:
                            self.fix_draft()
                        break
                return
            self.commit_message()
        self.setFocus()
        self.click = pt
        self.focus_key = None
        for r, key, fn in reversed(self.hits):
            if r.contains(pt):
                fn()
                self.update()
                return

    def wheelEvent(self, e):
        if self.page == 0 and self.commit_message():
            self.seek(self.index + (-1 if e.angleDelta().y() > 0 else 1))

    def box(self, x, y, w, h, bg=WHITE, r=12, edge=None):
        self.q.setBrush(QColor(bg))
        self.q.setPen(QPen(QColor(edge), 1) if edge else Qt.NoPen)
        self.q.drawRoundedRect(QRectF(x, y, w, h), r, r)

    def line(self, x, y, u, v, col=LINE, weight=1, dash=False):
        pen = QPen(QColor(col), weight, Qt.DashLine if dash else Qt.SolidLine, Qt.RoundCap)
        self.q.setPen(pen)
        self.q.drawLine(QPointF(x, y), QPointF(u, v))

    def dot(self, x, y, r, col):
        self.q.setBrush(QColor(col))
        self.q.setPen(Qt.NoPen)
        self.q.drawEllipse(QPointF(x, y), r, r)

    def text(self, x, y, s, size=15, col=INK, bold=0, w=0, align="l", mono=False):
        font = QFont("Consolas" if mono else "Segoe UI")
        font.setPixelSize(self.fs(size))
        if size >= 26:
            font.setLetterSpacing(QFont.AbsoluteSpacing, -0.48)
        font.setWeight([QFont.Normal, QFont.DemiBold, QFont.Bold][bold])
        self.q.setFont(font)
        self.q.setPen(QColor(col))
        s = str(s)
        if w:
            s = QFontMetricsF(font).elidedText(s, Qt.ElideRight, w)
        dx = {"l": 0, "c": -1, "r": -2}[align]
        self.q.drawText(
            QRectF(x + dx * 700, y - 40, 1400, 80),
            Qt.AlignVCenter | {"l": Qt.AlignLeft, "c": Qt.AlignHCenter, "r": Qt.AlignRight}[align],
            s,
        )

    def paragraph(self, x, y, w, h, s, size=15, col=MUTED):
        f = QFont("Segoe UI")
        f.setPixelSize(self.fs(size))
        self.q.setFont(f)
        self.q.setPen(QColor(col))
        self.q.drawText(QRectF(x, y, w, h), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, s)

    def hit(self, x, y, w, h, key, fn):
        self.hits.append((QRectF(x, y, w, h), key, fn))

    def fs(self, size):
        return max(size, round(min(size, 13.05) / self.scale))

    def keyPressEvent(self, e):
        k = e.key()
        if self.focus_key and not any(key == self.focus_key for _, key, _ in self.hits):
            self.focus_key = None
        if e.modifiers() & Qt.ControlModifier and k in (Qt.Key_S, Qt.Key_N, Qt.Key_O):
            if self.commit_message():
                {Qt.Key_S: self.save_project, Qt.Key_N: self.new_run, Qt.Key_O: self.open_project}[
                    k
                ]()
        elif k == Qt.Key_F11 or (k == Qt.Key_Escape and self.projecting):
            if self.commit_message():
                self.toggle_projection()
        elif k == Qt.Key_Escape and self.page == 0 and self.details:
            self.details = False
        elif k == Qt.Key_Escape:
            self.switch(4)
        elif k in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_Space) and self.focus_key:
            action = next((f for r, key, f in self.hits if key == self.focus_key), None)
            if action:
                if self.focus_key != "Track":
                    action()
                elif k == Qt.Key_Space:
                    self.play()
        elif self.page == 0:
            if k == Qt.Key_Space:
                self.play()
            if k in (Qt.Key_Left, Qt.Key_Down):
                self.seek(self.index - 1)
            if k in (Qt.Key_Right, Qt.Key_Up):
                self.seek(self.index + 1)
            if k == Qt.Key_Home:
                self.seek(0)
            if k == Qt.Key_End:
                self.seek(len(self.events) - 1)
        elif self.page == 3:
            if k == Qt.Key_Left:
                self.set_demo(self.demo - 1)
            if k == Qt.Key_Right:
                self.set_demo(self.demo + 1)
        self.update()

    def focusNextPrevChild(self, forward):
        keys = [k for r, k, f in getattr(self, "hits", [])]
        if not keys:
            return False
        if self.page == 0 and not self.projecting and self.c.protocol in keys:
            keys.insert(keys.index(self.c.protocol), "Message field")
        current = self.focus_key
        if self.editor.hasFocus():
            if not self.commit_message():
                return True
            current = "Message field"
            keys = [
                self.c.protocol if j > 0 and keys[j - 1] == "Message field" else key
                for j, key in enumerate(keys)
            ]
        ix = keys.index(current) if current in keys else (-1 if forward else 0)
        target = keys[(ix + (1 if forward else -1)) % len(keys)]
        if target == "Message field":
            self.editor.setFocus()
            self.focus_key = None
        else:
            self.focus_key = target
        self.update()
        return True

    def playback_label(self):
        if self.playing:
            return "Pause"
        if self.index == len(self.events) - 1:
            return "Replay"
        return "Resume" if self.index else "Run simulation"

    def button(self, x, y, w, h, label, fn, primary=False, key=None, small=False):
        key = key or label
        if self.page == 0 and key in ("Step", "Finish") and self.index == len(self.events) - 1:
            self.box(x, y, w, h, "#F1F4F2", 15)
            self.text(x + w / 2, y + h / 2 - 1, label, 16, "#65756F", 1, w - 8, "c")
            return
        over = self.hover == key
        base = ("#245742" if over else INK) if primary else ("#EAF3ED" if over else WHITE)
        self.box(x, y, w, h, base, min(h / 2, 16), None if primary else "#D7DFDA")
        self.text(
            x + w / 2,
            y + h / 2 - 1,
            label,
            15 if small else 16,
            WHITE if primary else INK,
            1,
            w - 10,
            "c",
        )
        self.hit(x, y, w, h, key, fn)

    def select(self, x, y, w, label, items, current, fn):
        self.box(x, y, w, 44, WHITE, 14, "#8EA99D" if self.hover == label else "#D7DFDA")
        self.text(x + 16, y + 21, label, 16, INK, 1, w - 45)
        art.curve(
            self.q, MUTED, x + w - 28, y + 20, (x + w - 23, y + 25), (x + w - 18, y + 20), width=1.7
        )
        self.hit(x, y, w, 44, label, lambda: self.choose(x, y + 45, items, current, fn))

    def arrow(self, x, y, color=INK, diagonal=False):
        p = self.q
        p.save()
        p.translate(x, y)
        if diagonal:
            p.rotate(-45)
        self.line(-8, 0, 8, 0, color, 1.8)
        self.line(1, -7, 8, 0, color, 1.8)
        self.line(1, 7, 8, 0, color, 1.8)
        p.restore()

    def avatar(self):
        self.pause()
        m = QMenu(self)
        for role, prompt in team.TEAM:
            a = m.addAction(role + "    " + prompt)
            a.setEnabled(False)
        m.addSeparator()
        m.addAction("Record lab notes").triggered.connect(lambda: team.edit(self))
        m.addAction("Keyboard shortcuts").triggered.connect(
            lambda: QMessageBox.information(
                self,
                "Controls",
                "F11      Full screen\nEsc      Close details or return home\nTab      Focus the next action\nEnter   Select a focused action\n\nIn the simulator\nSpace   Play or pause with no button focused\n←  →    Previous or next event\nHome   Restart\nEnd       Jump to the result",
            )
        )
        m.exec(self.mapToGlobal(self.toPoint(868, 62)))

    def header(self):
        art.mark(self.q, 74, 40, 1.05)
        self.text(102, 38, "NetSim", 23, INK, 2)
        self.text(186, 39, "Pro 3", 19, TEAL, 1)
        self.hit(50, 15, 174, 50, "Brand", lambda: self.switch(4))
        for i, (x, w, name) in enumerate(
            [
                (323, 98, "Home"),
                (427, 129, "Simulator"),
                (562, 123, "Compare"),
                (691, 112, "Sockets"),
                (809, 122, "Live demo"),
            ]
        ):
            index = [4, 0, 1, 2, 3][i]
            active = index == self.page
            if active or self.hover == name:
                self.box(x, 19, w, 42, "#E5ECE7" if active else "#EEF1ED", 21)
            self.text(x + w / 2, 39, name, 16, INK if active else MUTED, int(active), w - 6, "c")
            self.hit(x, 19, w, 42, name, lambda n=index: self.switch(n))
        self.button(966, 19, 85, 42, "File", self.file_menu, small=True)
        self.button(1062, 19, 106, 42, "Export  ↓", self.export, small=True)
        self.dot(1205, 40, 21, "#DBEAE0" if self.hover != "Profile" else "#C1DFCC")
        self.text(1205, 39, "NS", 15, INK, 1, 0, "c")
        self.hit(1182, 18, 46, 44, "Profile", self.avatar)

    def paintEvent(self, event):
        self.hits = []
        p = QPainter(self)
        self.q = p
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.fillRect(self.rect(), QColor(BG))
        self.scale = min(self.width() / 1280, self.height() / 800)
        self.ox = (self.width() - 1280 * self.scale) / 2
        self.oy = max(0, (self.height() - 800 * self.scale) / 2)
        p.translate(self.ox, self.oy)
        p.scale(self.scale, self.scale)
        try:
            self.position_editor()
            if self.projecting:
                self.projector_header()
            else:
                self.header()
            if self.projecting and self.page == 0:
                self.big_replay()
            else:
                [self.simulator, self.compare, self.sockets, self.walkthrough, self.home][
                    self.page
                ]()
            if self.focus_key:
                for r, key, fn in self.hits:
                    if key == self.focus_key:
                        p.setPen(QPen(QColor("#155D4F"), 2.4))
                        p.setBrush(Qt.NoBrush)
                        p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 13, 13)
        finally:
            p.end()

    def home(self):
        h = datetime.now().hour
        greeting = "morning" if 4 <= h < 12 else "afternoon" if 12 <= h < 17 else "evening"
        p = self.q
        panel = QPainterPath()
        panel.addRoundedRect(QRectF(23, 87, 1234, 690), 32, 32)
        p.save()
        p.setClipPath(panel)
        g = QRadialGradient(273, 117, 838)
        g.setColorAt(0, QColor("#D9F2E2"))
        g.setColorAt(0.65, QColor("#F0F4EE"))
        g.setColorAt(1, QColor("#F9F8F4"))
        p.fillPath(panel, QBrush(g))
        p.restore()
        self.text(64, 149, "Good " + greeting + "!", 41, INK)
        self.text(
            66,
            195,
            self.notice or datetime.now().strftime("%A, %d %B  •  Transport layer lab"),
            17,
            MUTED,
        )
        if self.recent:
            self.button(
                940,
                130,
                237,
                46,
                "Continue last run  →",
                lambda: self.restore_run(*projects.unpack(self.recent[0])),
            )
        actions = [
            ("Simulator", "Send a message", "Open lab", self.new_run),
            ("Compare", "Test five protocols", "See results", lambda: self.switch(1)),
            ("Live demo", "Present in class", "Start demo", lambda: self.switch(3)),
        ]
        for i, (name, info, label, fn) in enumerate(actions):
            x = 63 + 392 * i
            key = "card" + str(i)
            over = self.hover == key
            y = 232 - round(5 * self.home_motion[i])
            for dy in range(1, 6):
                self.box(x + 2, y + dy * 2, 365, 217, "#03243E34", 24)
            art.scene(p, x, y, 370, 218, i, over)
            self.text(x + 24, y + 43, name, 25, INK, 1)
            self.text(x + 25, y + 81, info, 16, "#35453E")
            if not i:
                self.box(x + 23, y + 145, 158, 46, INK, 23)
            self.text(x + (25 if i else 41), y + 167, label, 15, WHITE if not i else INK, 1)
            self.arrow(x + (133 if i else 158), y + 168, WHITE if not i else INK)
            self.hit(x, 228, 370, 222, key, fn)
        self.box(63, 479, 1154, 279, WHITE, 23)
        active = self.recent_tab and self.recent
        self.text(92, 515, "Quick experiments", 20, MUTED if active else INK, 1)
        self.hit(84, 494, 201, 44, "Quick experiments", lambda: setattr(self, "recent_tab", False))
        if self.recent:
            self.text(321, 515, "Recent", 20, INK if active else MUTED, 1)
            self.hit(304, 494, 102, 44, "Recent", lambda: setattr(self, "recent_tab", True))
            self.line(321 if active else 92, 539, 384 if active else 269, 539, TEAL, 2)
        if active:
            self.text(1181, 516, "Open project  ↗", 15, TEAL, 1, 0, "r")
            self.hit(1034, 493, 165, 46, "Import", self.open_project)
            for i, entry in enumerate(self.recent[:3]):
                cfg, idx = projects.unpack(entry)
                yy = 575 + 69 * i
                key = "recent" + str(i)
                if self.hover == key:
                    self.box(79, yy - 29, 1120, 58, "#F5F8F6", 13)
                if i:
                    self.line(92, yy - 33, 1185, yy - 33)
                self.box(93, yy - 20, 41, 41, MINT, 13)
                self.mini(113, yy, 2)
                self.text(154, yy, cfg.protocol, 17, INK, 1)
                self.text(
                    357,
                    yy,
                    projects.scenario_name(cfg)
                    + "    ·    "
                    + str(len(cfg.data()))
                    + " B    ·    "
                    + str((len(cfg.data()) + cfg.mss - 1) // cfg.mss)
                    + " pkt    ·    Event "
                    + str(idx + 1),
                    17,
                    "#40574E",
                    0,
                    529,
                )
                self.text(1100, yy, entry["saved"], 16, MUTED, 0, 182, "r")
                self.arrow(1164, yy, INK, True)
                self.hit(79, yy - 31, 1120, 62, key, lambda c=cfg, j=idx: self.restore_run(c, j))
            return
        self.text(1181, 516, "All scenarios", 15, TEAL, 1, 0, "r")
        self.hit(
            1050,
            493,
            149,
            46,
            "All scenarios",
            lambda: self.choose(
                941,
                540,
                SCENARIOS,
                "",
                lambda n: self.replay(
                    n,
                    TCP if n in ("Busy link", "Slow receiver") else UDP if n == "Bit error" else SR,
                ),
            ),
        )
        for i, (name, protocol, desc, tint) in enumerate(
            [
                (
                    "Lost packet",
                    SR,
                    "Watch the receiver hold packets until the missing one arrives.",
                    "#E4F3EB",
                ),
                ("Bit error", UDP, "See how a checksum catches a damaged message.", "#FFEBD6"),
                ("Slow receiver", TCP, "Find out why the sender waits for space.", "#EEE8FC"),
            ]
        ):
            yy = 575 + 69 * i
            key = "try" + str(i)
            if self.hover == key:
                self.box(79, yy - 29, 1120, 58, "#F5F8F6", 13)
            if i:
                self.line(92, yy - 33, 1185, yy - 33)
            self.box(93, yy - 20, 41, 41, tint, 13)
            self.mini(113, yy, i)
            self.text(154, yy - 1, name, 17, INK, 1)
            self.text(353, yy - 1, desc, 17, "#40574E", 0, 584 if self.scale > 0.79 else 759)
            if self.scale > 0.79:
                self.text(1106, yy - 1, protocol, 15, INK, 1, 158, "r")
            self.arrow(1164, yy, INK, True)
            self.hit(79, yy - 31, 1120, 62, key, lambda a=name, b=protocol: self.replay(a, b))

    def mini(self, x, y, i):
        if i == 0:
            for a in [-9, 9]:
                self.dot(x + a, y, 3, TEAL)
            self.line(x - 4, y, x + 4, y, TEAL, 1.6, True)
            self.line(x + 3, y - 9, x - 3, y + 9, TEAL, 1.7)
        elif i == 1:
            art.curve(
                self.q,
                GOLD,
                x,
                y - 10,
                (x + 9, y - 6),
                (x + 9, y + 2),
                (x + 8, y + 7, x, y + 10, x, y + 10),
                (x - 8, y + 7, x - 9, y + 2, x - 9, y + 2),
                (x - 9, y - 6),
                (x, y - 10),
                width=1.65,
            )
            self.line(x, y - 4, x, y + 1, GOLD, 1.8)
            self.dot(x, y + 5, 1, GOLD)
        else:
            self.box(x - 10, y - 10, 20, 20, "#EEE8FC", 10, "#584790")
            self.line(x, y, x, y - 5, "#584790", 1.7)
            self.line(x, y, x + 5, y + 3, "#584790", 1.7)

    def replay(self, name, p, kind=None):
        self.load(preset(name, p), name)
        self.switch(0)
        if kind:
            self.seek(
                next(
                    (j for j, e in enumerate(self.events) if e["kind"] == kind),
                    len(self.events) - 1,
                )
            )
            self.details = True
            self.panel = (
                1 if (p == TCP and kind == "Timeout") or (p == SR and kind == "Buffer") else 0
            )

    def change_protocol(self, p):
        c = replace(self.c, protocol=p)
        if p in (UDP, IDEAL):
            c = replace(
                c, ackloss=0, ackbad=0, fault="None" if c.fault.endswith("ACK") else c.fault
            )
        self.load(
            c, projects.scenario_name(c) if c != replace(self.c, protocol=p) else self.scenario
        )

    def link_change(self, name):
        c = preset(name, self.c.protocol)
        if self.c.message or (self.c.size, self.c.mss, self.c.source, self.c.dest) != (
            960,
            80,
            51000,
            8080,
        ):
            c = replace(
                c,
                message=self.c.message,
                size=self.c.size,
                mss=self.c.mss,
                source=self.c.source,
                dest=self.c.dest,
            )
            c = replace(c, target=min(c.target, (len(c.data()) + c.mss - 1) // c.mss))
            if c.fault != "None" and c.target != preset(name).target:
                name = "Custom"
        if c.protocol in (UDP, IDEAL):
            c = replace(c, ackloss=0, ackbad=0)
        self.load(c, name)

    def event_copy(self, e):
        k = e["kind"]
        n = e["i"] + 1
        if (
            self.index == 0
            and self.sim.p in (UDP, IDEAL)
            and (self.c.fault.endswith("ACK") or self.c.ackloss or self.c.ackbad)
        ):
            return "No acknowledgments", "ACK faults have no effect on this protocol."
        if self.index == 0 and self.sim.timed and self.c.timeout <= 2 * self.c.delay:
            return (
                "Short timeout",
                f"Timer {self.c.timeout} ms   ·   Round trip {2 * self.c.delay} ms. Early retries may occur.",
            )
        if self.index == 0:
            return (
                "Ready to send",
                f"{len(self.sim.data)} B in {self.sim.n} segment{'s' if self.sim.n != 1 else ''}",
            )
        if self.index == len(self.events) - 1:
            return (
                "Transfer complete" if k == "Complete" else "Transfer " + k.lower(),
                e["detail"],
            )
        titles = {
            "Loss": "Packet %d lost" % n,
            "Send": "Sending packet %d" % n,
            "Deliver": "Packet %d delivered" % n,
            "Retry": "Resending packet %d" % n,
            "Corrupt": "Packet %d damaged" % n,
            "ACK loss": "ACK lost for packet %d" % n,
            "Timeout": "Packet %d timed out" % n,
            "Buffer": "Packet %d buffered" % n,
            "Confirm": "ACK received",
            "Old ACK": "Repeated ACK",
            "ACK error": "Damaged feedback",
            "Mux": "Assigning source ports",
            "Demux": "Choosing the destination socket",
        }
        title = titles.get(k, k + (f"   /   Packet {n}" if n else ""))
        desc = e["detail"]
        if k == "Loss" and "full" not in desc:
            desc = "The packet never reached the receiver."
        if k == "Corrupt" and self.sim.p == UDP:
            desc = f"The receiver discards packet {n}. UDP will not retransmit it."
        if (
            k == "Timeout"
            and self.index + 1 < len(self.events)
            and self.events[self.index + 1]["kind"] == "Retry limit"
        ):
            return title, "Retry limit reached. Waiting for in-flight packets."
        if k == "Timeout" and self.sim.p == TCP:
            desc = "The congestion window drops to one. Retry the oldest packet."
        if k == "Send":
            desc = f"{e['length']} bytes on the way to port {self.c.dest}."
        return title, desc

    def simulator(self):
        c, s = self.c, self.sim
        e = self.events[self.index]
        k = e["kind"]
        last = self.index == len(self.events) - 1
        draft, hint = self.draft()
        self.text(58, 100, "Message", 14, MUTED, 1)
        size = len(draft.data()) if draft else 0
        packets = (size + c.mss - 1) // c.mss
        summary = (
            hint
            or f"{size} byte{'s' if size != 1 else ''}   ·   {packets} packet{'s' if packets != 1 else ''}"
        )
        self.text(524, 100, summary, 14, GOLD if hint else TEAL, 1, 374, "r")
        self.text(554, 100, "Protocol", 14, MUTED, 1)
        self.text(814, 100, "Link conditions", 14, MUTED, 1)
        self.select(550, 117, 246, c.protocol, PROTOCOLS, c.protocol, self.change_protocol)
        applicable = [
            n for n in SCENARIOS if c.protocol not in (UDP, IDEAL) or not n.endswith("ACK")
        ]
        if c.protocol not in (TCP, SR):
            applicable.remove("Slow receiver")
        self.select(810, 117, 214, self.scenario, applicable, self.scenario, self.link_change)
        self.button(1038, 117, 185, 44, "Settings", self.settings, key="Configure session")
        if self.edited:
            self.box(55, 183, 1170, 343, "#E3F4EA", 25)
            self.text(640, 254, "Preview your message", 29, INK, 1, 0, "c")
            self.text(640, 309, hint or summary, 18, GOLD if hint else TEAL, 1, 990, "c")
            if draft:
                n = (len(draft.data()) + draft.mss - 1) // draft.mss
                preview = draft.data()
                for j in range(min(n, 8)):
                    x = 640 + (j - (min(n, 8) - 1) / 2) * 120
                    self.box(x - 54, 338, 108, 80, WHITE, 15)
                    self.text(
                        x,
                        359,
                        ("#" + str(j + 1)) if j != 7 or n == 8 else f"+{n - 7}",
                        17,
                        TEAL,
                        1,
                        0,
                        "c",
                    )
                    chunk = preview[j * c.mss : (j + 1) * c.mss]
                    try:
                        snippet = chunk.decode("utf8")
                    except UnicodeDecodeError:
                        snippet = chunk.hex(" ")
                    self.text(
                        x, 392, snippet if j != 7 or n == 8 else "more", 16, INK, 0, 89, "c", True
                    )
                self.button(507, 443, 266, 50, "Run simulation", self.play, True, "Play")
            else:
                self.button(425, 443, 192, 50, "Discard edit", self.discard_draft, False, "Discard")
                self.button(631, 443, 235, 50, "Edit settings", self.fix_draft, True, "Repair")
            self.text(
                640, 578, "Enter applies the message. Esc cancels the edit.", 18, MUTED, 0, 0, "c"
            )
            if draft:
                self.text(
                    640, 633, f"Each packet carries up to {c.mss} bytes.", 17, TEAL, 1, 0, "c"
                )
                self.button(517, 665, 246, 45, "Change segment size", self.settings)
            return
        self.box(55, 183, 1170, 343, WHITE, 25)
        self.box(56, 184, 1168, 234, "#EEF6F0", 24)
        self.box(56, 387, 1168, 32, "#EEF6F0", 0)
        # Keep both hosts in the same location throughout the replay.
        for i, (x, title, ip, port) in enumerate(
            [(197, "Sender", HOST_A, c.source), (1083, "Receiver", HOST_B, c.dest)]
        ):
            self.dot(x, 275, 62, "#DBECE2" if i == 0 else "#D9EDE5")
            art.endpoint(self.q, x, 274, bool(i))
            self.text(x, 355, title, 19, INK, 1, 0, "c")
            self.text(x, 383, ip + ":" + str(port), 16, MUTED, 0, 215, "c", True)
        title, desc = self.event_copy(e)
        fg, bg = event_color(k)
        self.text(640, 231, title, 26, fg if self.index else INK, 1, 630, "c")
        self.text(640, 272, desc, 17, MUTED, 0, 709, "c")
        self.animate_packet(e)
        self.text(
            640,
            380,
            f"{e['t']} ms    ·    Event {self.index + 1} of {len(self.events)}",
            15,
            MUTED,
            1,
            0,
            "c",
        )
        self.box(78, 416, 1124, 5, "#D4E6DA", 2)
        portion = self.index / (len(self.events) - 1)
        if portion:
            self.box(78, 416, 1124 * portion, 5, TEAL, 2)
        self.dot(78 + 1124 * portion, 418, 7, TEAL)
        self.hit(
            70,
            403,
            1140,
            32,
            "Track",
            lambda: self.seek(round((self.click.x() - 78) / 1124 * (len(self.events) - 1))),
        )
        self.button(79, 450, 103, 46, "Reset", lambda: self.seek(0))
        self.button(
            380, 450, 158, 46, "Previous event", lambda: self.seek(self.index - 1), key="Back"
        )
        self.button(550, 450, 180, 46, self.playback_label(), self.play, True, "Play")
        self.button(742, 450, 89, 46, "Step", lambda: self.seek(self.index + 1))
        self.select(
            977,
            451,
            100,
            str(self.speed) + "×",
            [0.5, 1, 2, 4, 8, 16],
            self.speed,
            lambda v: setattr(self, "speed", v),
        )
        self.button(1091, 450, 111, 46, "Finish", lambda: self.seek(len(self.events) - 1))
        self.box(55, 547, 1170, 225, WHITE, 23)
        for j, (x, w, label) in enumerate(
            [
                (78, 133, "Overview"),
                (216, 135, "Inspector"),
                (356, 140, "Windows"),
                (501, 127, "Payload"),
            ]
        ):
            active = (not self.details and not j) or (self.details and self.panel == j - 1)
            if active or self.hover == label:
                self.box(x, 565, w, 41, "#E6F1E9" if active else BG, 19)
            self.text(x + w / 2, 584, label, 16, INK if active else MUTED, int(active), 0, "c")
            self.hit(x, 565, w, 41, label, lambda j=j: self.change_panel(j))
        self.button(797, 564, 230, 42, "Compare my settings", self.custom_compare)
        self.button(1041, 564, 160, 42, "Full trace  ↗", self.trace_table, key="Full trace")
        if not self.details:
            for j, (label, val) in enumerate(
                [
                    ("Delivered", f"{e['delivered']} / {s.n}"),
                    ("Retries", e["retries"]),
                    ("Data drops", e["lost"]),
                    ("Goodput", f"{8 * e['good'] / max(1, e['t']):.2f} kb/s"),
                ]
            ):
                xx = 94 + j * 278
                if j:
                    self.line(xx - 26, 629, xx - 26, 694)
                self.text(xx, 638, label, 16, MUTED)
                self.text(xx, 679, val, 27, INK, 1, 246)
            if c.message:
                arrived = [t["i"] for t in self.events[: self.index + 1] if t["kind"] == "Deliver"]
                if c.protocol in (UDP, IDEAL):
                    arrived.sort()
                data = b"".join(s.received[i] for i in arrived)
                self.text(
                    94,
                    735,
                    "Inbox    "
                    + (data.decode("utf8", "replace") if data else "Waiting for the first packet"),
                    17,
                    TEAL,
                    1,
                    1098,
                )
            else:
                self.text(94, 735, LABELS[c.protocol], 16, MUTED, 0, 1105)
        elif self.panel == 0:
            self.inspect(e, last)
        elif self.panel == 1:
            self.window_view(e)
        else:
            delivered = [t["i"] for t in self.events[: self.index + 1] if t["kind"] == "Deliver"]
            if s.p in (UDP, IDEAL):
                delivered.sort()
            got = b"".join(s.received[j] for j in delivered)
            for j, (lab, b) in enumerate([("Original", s.data), ("Received", got)]):
                x = 93 + j * 425
                self.text(x, 648, lab + "   ·   " + str(len(b)) + " bytes", 16, MUTED)
                self.text(
                    x,
                    690,
                    b.decode("utf8", "replace") if b else "Waiting for data",
                    18,
                    INK,
                    1,
                    363,
                    "l",
                    True,
                )
            self.button(952, 647, 245, 46, "View complete data", lambda: self.payload(got))
            self.text(
                93,
                736,
                "Exact byte match" if got == s.data else "Bytes differ or delivery is incomplete.",
                16,
                TEAL if got == s.data else GOLD,
                1,
            )

    def change_panel(self, j):
        self.details = bool(j)
        if j:
            self.panel = j - 1

    def inspect(self, e, last):
        s = self.sim
        if e["kind"] == "Timeout":
            old = self.events[self.index - 1]
            retry = self.events[self.index + 1]
            seconds = f"{self.c.timeout} ms"
            packet = e["i"] + 1
            fields = [
                ("Packet", packet),
                ("Timer", seconds),
                ("Expired at", f"{e['t']} ms"),
                ("Next attempt", retry.get("attempt", "—")),
                ("Window base", e["base"] + 1),
                ("cwnd change", f"{old['cwnd']:g} → {e['cwnd']:g}")
                if s.tcp
                else ("Send slots", e["limit"]),
            ]
        elif not last and e["i"] == -1 and "seq" not in e:
            fields = [
                ("Source port", self.c.source),
                ("Destination", self.c.dest),
                ("Payload", str(len(s.data)) + " B"),
                ("Segments", s.n),
                ("Delay", str(self.c.delay) + " ms"),
                ("Link slots", self.c.capacity),
            ]
        elif last:
            fields = [
                ("Exact match", "Yes" if s.stats["exact"] else "No"),
                ("Drop rate", str(s.stats["loss_pct"]) + "%"),
                ("Data attempts", s.tx),
                ("ACK losses", s.lostack),
                ("Corrupt data", s.bad),
                ("Corrupt ACKs", s.ackerrors),
            ]
        elif s.p == UDP:
            packet = next(
                (
                    t
                    for t in reversed(self.events[: self.index + 1])
                    if t["kind"] == "Send" and t["i"] == e["i"]
                ),
                {},
            )
            e = packet | e
            fields = [
                ("Source port", self.c.source),
                ("Destination", self.c.dest),
                ("UDP length", str(len(s.parts[e["i"]]) + 8) + " B" if e["i"] >= 0 else "—"),
                ("Checksum", e.get("check", "—")),
                ("Residual", e.get("residual", "—")),
                ("Attempt", e.get("attempt", "—")),
            ]
        elif e["kind"] in ("Deliver", "Discard", "Buffer", "Duplicate", "Timer"):
            packet = next(
                (
                    t
                    for t in reversed(self.events[: self.index + 1])
                    if t["kind"] in ("Send", "Retry") and t["i"] == e["i"]
                ),
                {},
            )
            packet = packet | e
            fields = [
                ("Packet", e["i"] + 1),
                ("Sequence", packet.get("seq", "—")),
                ("Checksum", packet.get("check", "—")),
                ("Attempt", packet.get("attempt", "—")),
                ("Bytes", packet.get("length", "—")),
                ("Timer (ms)", e.get("timer") or "—")
                if e["kind"] == "Timer"
                else ("Buffered", len(e["buf"])),
            ]
        elif (
            e["kind"] in ("ACK", "NAK", "ACK loss", "NAK in", "ACK error", "Confirm", "Old ACK")
            and not s.tcp
        ):
            fields = [
                ("Packet", e["i"] + 1),
                (
                    "Feedback",
                    e.get("ack", "—") if s.p != NAK else ("NAK" if "NAK" in e["kind"] else "ACK"),
                ),
                ("Window base", e["base"] + 1 if e["base"] < s.n else "Done"),
                ("Send slots", e["limit"]),
                ("Retries", e["retries"]),
                ("Delivered", e["delivered"]),
            ]
        else:
            fields = [
                ("Sequence", e.get("seq", "—")),
                ("ACK", e.get("ack", "—")),
                ("Checksum", e.get("check", "—")),
                ("Flags", e.get("flags", "—")) if s.tcp else ("Attempt", e.get("attempt", "—")),
                ("Window (B)", e.get("win", "—")) if s.tcp else ("Bytes", e.get("length", "—")),
                ("Residual", e["residual"])
                if "residual" in e
                else ("Timer (ms)", e.get("timer") or "—"),
            ]
        for j, (label, val) in enumerate(fields):
            x = 94 + j * 186
            self.text(x, 639, label, 15, MUTED)
            self.text(x, 677, val, 20, INK, 1, 166, "l", True)
        note = e["detail"]
        if e["kind"] == "Timeout":
            note = "The sender did not receive an ACK before the timer expired. " + note
        self.text(94, 733, note, 17, INK, 0, 1090)

    def window_view(self, e):
        p = self.c.protocol
        if p in (UDP, IDEAL):
            self.text(94, 659, "No sliding window", 20, INK, 1)
            self.text(
                94,
                707,
                "This mode sends data without waiting for acknowledgements. Use Payload to check what arrived.",
                17,
                MUTED,
            )
            return
        for row, (name, base) in enumerate([("Send", e["base"]), ("Receive", e["expected"])]):
            yy = 624 + row * 46
            self.text(94, yy + 16, name, 15, MUTED, 1)
            slots = (
                e["limit"] if not row else self.c.rwnd if p == TCP else e["limit"] if p == SR else 1
            )
            first = min(max(0, base - 2), max(0, self.sim.n - 12))
            for j in range(min(12, self.sim.n)):
                i = first + j
                done = i < base or (not row and i in e["acked"])
                active = base <= i < base + slots
                fg, bg = (
                    (TEAL, MINT)
                    if done
                    else (GOLD, SAND)
                    if row and i in e["buf"]
                    else (BLUE, SKY)
                    if active
                    else (MUTED, BG)
                )
                if i == e["i"] and e["kind"] in ("Loss", "Corrupt"):
                    fg, bg = RED, ROSE
                if row and e["kind"] == "Deliver" and i == e["i"]:
                    fg, bg = TEAL, "#ABEACA"
                if row and e["kind"] == "Deliver" and i + 1 == e["i"] and self.index:
                    prev = self.events[self.index - 1]
                    if prev["kind"] == "Deliver" and prev["t"] == e["t"]:
                        fg, bg = TEAL, "#ABEACA"
                xx = 177 + j * 41
                self.box(xx, yy, 36, 34, bg, 9, fg if active else None)
                self.text(xx + 18, yy + 16, i + 1, 16, fg, 1, 0, "c", True)
                if not done and row and i in e["buf"]:
                    self.dot(xx + 29, yy + 6, 3, GOLD)
                elif done or (row and e["kind"] == "Deliver" and i == e["i"]):
                    self.line(xx + 24, yy + 5, xx + 26, yy + 7, TEAL, 1.4)
                    self.line(xx + 26, yy + 7, xx + 31, yy + 3, TEAL, 1.4)
        text = "Buffered   " + (", ".join(str(k + 1) for k in e["buf"]) or "None")
        self.text(94, 736, text, 16, MUTED, 1, 537)
        if p != TCP:
            self.text(726, 647, "Send limit     " + str(e["limit"]) + " slots", 17, INK, 1)
            self.text(
                726,
                688,
                "Next expected     "
                + (str(e["expected"] + 1) if e["expected"] < self.sim.n else "All received"),
                17,
                INK,
                1,
            )
            self.text(
                726, 733, "✓ Received or ACKed    • Buffered    □ In window", 15, MUTED, 0, 464
            )
            return
        points = self.events[: self.index + 1]
        peak = max(max(t["rwnd"], t["cwnd"]) for t in points)
        for tick in [0, peak / 2, peak]:
            yy = 719 - 68 * tick / peak
            self.line(724, yy, 1188, yy, LINE)
            self.text(711, yy, f"{tick:.1f}".removesuffix(".0"), 13, MUTED, 0, 53, "r")
        for j, (key, color) in enumerate([("cwnd", "#6541A6"), ("rwnd", TEAL)]):
            xx = 719 + j * 168
            self.text(xx, 626, key + "   " + str(e[key]), 16, color, 1)
            self.text(1188, 626, "Limit   " + str(e["limit"]), 16, INK, 1, 0, "r")
            self.line(724, 719, 1188, 719)
            path = QPainterPath()
            for idx, t in enumerate(points):
                x = 724 + 464 * t["t"] / max(1, e["t"])
                y = 719 - 68 * t[key] / peak
                if idx:
                    path.lineTo(x, path.currentPosition().y())
                    path.lineTo(x, y)
                else:
                    path.moveTo(x, y)
            self.q.setPen(QPen(QColor(color), 2.4, Qt.DashLine if j else Qt.SolidLine))
            self.q.setBrush(Qt.NoBrush)
            self.q.drawPath(path)
            self.dot(x, y, 3, color)
        self.text(724, 740, "0 ms", 14, MUTED)
        self.text(956, 740, "Window size in slots", 14, MUTED, 0, 0, "c")
        self.text(1188, 740, str(e["t"]) + " ms", 14, MUTED, 0, 0, "r")

    def trace_table(self):
        self.pause()
        d = QDialog(self)
        d.resize(min(1060, self.screen().availableGeometry().width() - 70), 540)
        d.setWindowTitle("Full packet trace")
        grid = QVBoxLayout(d)
        row = QHBoxLayout()
        pick = MenuField()
        pick.addItems(["All events"] + sorted(set((t["kind"] for t in self.events))))
        packet = MenuField()
        packet.addItems(["All packets"] + [str(i) for i in range(1, self.sim.n + 1)])
        row.addWidget(QLabel("Event"))
        row.addWidget(pick)
        row.addWidget(QLabel("Packet"))
        row.addWidget(packet)
        row.addStretch()
        row.addWidget(QLabel("Double-click a row or press Enter to inspect it."))
        grid.addLayout(row)
        table = QTableWidget()
        table.setWordWrap(True)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.verticalHeader().hide()
        table.setColumnCount(7)
        table.setHorizontalHeaderLabels(
            ["Time (ms)", "Packet", "Event", "Seq", "ACK", "Window", "Detail"]
        )
        table.horizontalHeader().setStretchLastSection(True)
        table.setStyleSheet(
            'QTableWidget {background:white;alternate-background-color:#F6F9F7; gridline-color:#E1EAE5;color:#20372C;font:14px "Segoe UI";selection-background-color:#1F4939;selection-color:white;} QHeaderView::section{background:#E5F3EA;border:none;color:#183D32;font: bold 14px "Segoe UI";padding:7px;}'
        )
        table.setAlternatingRowColors(True)
        for j, w in enumerate([90, 78, 110, 70, 70, 86]):
            table.setColumnWidth(j, w)
        grid.addWidget(table)
        visible = []

        def refresh(*_):
            visible.clear()
            visible.extend(
                j
                for j, t in enumerate(self.events)
                if (not pick.currentIndex() or pick.currentText() == t["kind"])
                and (not packet.currentIndex() or packet.currentIndex() == t["i"] + 1)
            )
            table.setRowCount(len(visible))
            for idx, j in enumerate(visible):
                e = self.events[j]
                for col, v in enumerate(
                    [
                        e["t"],
                        e["i"] + 1 if e["i"] >= 0 else "—",
                        e["kind"],
                        e.get("seq", "—"),
                        e.get("ack", "—"),
                        e["limit"] if self.c.protocol not in (UDP, IDEAL) else "—",
                        e["detail"],
                    ]
                ):
                    cell = QTableWidgetItem(str(v))
                    cell.setToolTip(str(v))
                    table.setItem(idx, col, cell)
            if self.index in visible:
                table.selectRow(visible.index(self.index))

        def jump(j, col):
            self.seek(visible[j])
            self.panel = 0
            self.details = True
            d.accept()

        table.cellActivated.connect(jump)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        pick.currentIndexChanged.connect(refresh)
        packet.currentIndexChanged.connect(refresh)
        refresh()
        if "--check" in sys.argv:
            folder = Path(os.environ.get("NETSIM_CHECK", "check"))
            d.grab().save(str(folder / "10-trace.png"))
            pick.setCurrentText("Timeout")
            assert table.rowCount() > 0
            jump(0, 0)
            return
        d.exec()

    def payload(self, got):
        self.pause()
        d = QDialog(self)
        d.setWindowTitle("Application data")
        d.resize(735, 480)
        box = QVBoxLayout(d)
        for title, b in [("Original bytes", self.sim.data), ("Reassembled bytes", got)]:
            box.addWidget(QLabel(title + "   /   " + str(len(b)) + " B"))
            field = QPlainTextEdit(b.decode("utf8", "replace"))
            field.setReadOnly(True)
            box.addWidget(field)
        box.addWidget(
            QLabel("Exact byte match" if got == self.sim.data else "Data incomplete or different")
        )
        d.exec()

    def compare(self):
        rows = self.result_rows()
        c = self.compare_config()
        self.text(57, 122, "Compare protocols", 32, INK, 1)
        self.button(
            728,
            101,
            245,
            45,
            "Compare my settings",
            self.custom_compare,
            self.compare_name == "My settings",
        )
        self.select(
            989,
            101,
            234,
            self.compare_name,
            list(SCENARIOS) + ["My settings"],
            self.compare_name,
            self.select_scenario,
        )
        self.text(
            59,
            171,
            f"{len(c.data()):,} bytes   ·   {rows[0]['segments']} segments   ·   Seed {c.seed}       Select a row to replay the transfer.",
            16,
            MUTED,
        )
        metric_names = {
            "time_ms": "Elapsed time",
            "retries": "Retries",
            "kbps": "Goodput",
            "losses": "Data drops",
            "loss_pct": "Drop rate",
        }

        def change_metric(v):
            self.measure = next(k for k, t in metric_names.items() if t == v)
            self.reset_chart()

        def change_reference(v):
            self.ref_name = v
            self.reset_chart()

        self.box(56, 207, 1168, 393, WHITE, 25)
        self.select(
            83,
            230,
            201,
            metric_names[self.measure],
            metric_names.values(),
            metric_names[self.measure],
            change_metric,
        )
        options = self.baselines()
        if self.ref_rows:
            self.line(303, 240, 303, 264, "#61489C", 3)
        self.text(315, 251, "Baseline", 16, "#61489C", 1)
        self.select(408, 230, 210, self.ref_name, options, self.ref_name, change_reference)
        self.text(735, 252, "Result", 16, MUTED, 1, 0, "r")
        self.text(886, 252, "Change", 16, MUTED, 1, 0, "r")
        self.text(969, 252, "Delivered", 15, MUTED, 1, 0, "c")
        self.text(1098, 252, "Status", 15, MUTED, 1, 0, "c")
        high = max(1, max(r[self.measure] for r in rows + self.ref_rows))
        growth = 1 - (1 - min(1.0, (time.monotonic() - self.graph_at) / 0.33)) ** 3
        if "--check" in sys.argv:
            growth = 1.0
        complete = [r[self.measure] for r in rows if r["status"] == "Complete"]
        best = (max if self.measure == "kbps" else min)(complete) if complete else None
        hint = {"kbps": "Higher is better", "time_ms": "Lower is faster"}.get(
            self.measure, "Lower is better"
        )
        if best is not None:
            self.text(1219, 171, hint + "   ·   Best complete in mint", 15, TEAL, 1, 370, "r")
        for j, r in enumerate(rows):
            yy = 312 + j * 60
            v = r[self.measure]
            good = r["status"] == "Complete"
            key = "test" + str(j)
            if good and v == best:
                self.box(70, yy - 27, 1137, 54, "#D6F1E2" if self.hover == key else "#E5F7EE", 12)
            elif self.hover == key:
                self.box(70, yy - 27, 1137, 54, "#F4F7F4", 12)
            self.text(88, yy, r["protocol"], 17, INK, 1, 178)
            x = 270
            span = 325
            self.box(x, yy - 7, span, 14, "#F0F2EF", 7)
            if v:
                length = span * v / high * growth
                art.area(
                    self.q,
                    x,
                    yy - 7,
                    length,
                    14,
                    art.ramp(
                        x,
                        yy,
                        x + max(1, length),
                        yy,
                        *(["#80CEAC", "#389572"] if good else ["#FFD397", "#F3A64B"]),
                    ),
                    7,
                )
            unit = {"time_ms": " ms", "kbps": " kb/s", "loss_pct": "%"}.get(self.measure, "")
            self.text(735, yy, f"{v}{unit}", 16, INK, 1, 132, "r")
            delta = "—"
            if self.ref_rows:
                ref = self.ref_rows[j][self.measure]
                mark = x + span * ref / high
                self.line(mark, yy - 12, mark, yy + 12, "#61489C", 2.6)
                change = round(v - ref, 2)
                delta = (f"{change:+g}" if change else "0") + (" pp" if unit == "%" else unit)
            self.text(886, yy, delta, 16, "#61489C", 1, 142, "r")
            self.text(969, yy, f"{r['delivered']} / {r['segments']}", 16, INK, 1, 112, "c")
            self.text(
                1098,
                yy,
                r["status"] if good or r["status"] != "Partial" else "Incomplete",
                15,
                TEAL if good else GOLD,
                1,
                121,
                "c",
            )
            self.arrow(1183, yy, MUTED, True)
            self.hit(71, yy - 27, 1137, 54, key, lambda p=r["protocol"]: self.replay_result(p))
        self.box(56, 619, 1168, 145, "#FBEFDF", 23)
        self.text(88, 653, self.compare_name, 21, INK, 1)

        tips = [
            "Go-Back-N and Selective Repeat finish in 240 ms. Stop-and-wait takes 960 ms because the sender waits after each packet.",
            "UDP finishes with a gap. Selective Repeat is fastest among complete transfers at 285 ms. It retries only packet 3. Go-Back-N repeats five packets.",
            "UDP rejects the damaged packet and finishes with only 880 correct bytes. The reliable protocols recover the full file.",
            "The first ACK disappears. Go-Back-N accepts a later cumulative ACK. Selective Repeat still needs confirmation for packet 1.",
            "The first ACK is unreadable. Try the same test with RDT 2.0 and 2.1 to see how a sequence bit prevents duplicate delivery.",
            "The receiver has two slots. TCP respects this limit even as its congestion window grows. The file arrives without a single retry.",
            "The link fits two data packets at once. Go-Back-N repeats 21 packets across several timeouts. TCP reduces its congestion window.",
            "The 210 ms round trip exceeds the 165 ms timeout. A delayed ACK can trigger a retry even when nothing was lost.",
            "Seed 73 repeats the same choices per packet and attempt. Data loss is set to 12%, corruption to 8% and feedback loss to 10%.",
        ]
        self.paragraph(
            88,
            675,
            886,
            80,
            projects.explain(rows)
            if self.compare_name == "My settings"
            else tips[list(SCENARIOS).index(self.compare_name)],
            17,
            INK,
        )
        self.button(1006, 669, 185, 45, "All metrics", self.all_metrics)

    def all_metrics(self):
        d = QDialog(self)
        d.setWindowTitle(self.compare_name + "  /  Protocol results")
        box = QVBoxLayout(d)
        t = QTableWidget(5, 9)
        t.verticalHeader().hide()
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setHorizontalHeaderLabels(
            [
                "Protocol",
                "Delivered",
                "Retries",
                "Drops",
                "Drop %",
                "Time (ms)",
                "kb/s",
                "Exact",
                "Status",
            ]
        )
        rows = self.result_rows()
        for i, r in enumerate(rows):
            for j, k in enumerate(
                [
                    "protocol",
                    "delivered",
                    "retries",
                    "losses",
                    "loss_pct",
                    "time_ms",
                    "kbps",
                    "exact",
                    "status",
                ]
            ):
                t.setItem(i, j, QTableWidgetItem(str(r[k])))
        t.setStyleSheet(
            'QTableWidget{background:white;color:#19372E;gridline-color:#E2E9E3;font:14px "Segoe UI";alternate-background-color:#F6F9F7;selection-background-color:#215844;selection-color:white;} QHeaderView::section{background:#E3F2E8;color:#1C392F;border:none;padding:7px;font:600 14px "Segoe UI";}'
        )
        t.setAlternatingRowColors(True)
        for col, width in enumerate([150, 94, 69, 66, 77, 95, 84, 61, 111]):
            t.setColumnWidth(col, width)
        t.horizontalHeader().setStretchLastSection(True)
        t.verticalHeader().setDefaultSectionSize(37)
        t.setMinimumHeight(228)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        box.addWidget(t)
        label = QLabel(
            "Time includes TCP setup and close. Check the byte match before comparing times. Goodput counts only correct, unique payload bytes. Drop rate counts all data attempts, including retries."
        )
        label.setWordWrap(True)
        box.addWidget(label)
        d.resize(min(917, self.screen().availableGeometry().width() - 45), 321)
        if "--check" in sys.argv:
            d.grab().save(str(Path(os.environ.get("NETSIM_CHECK", "check")) / "11-metrics.png"))
            assert t.item(3, 0).text() == SR
            d.grab()
        else:
            d.exec()

    def sockets(self):
        c = self.c
        s = self.sim
        self.text(57, 124, "Socket routing", 33, INK, 1)
        self.text(58, 172, "Follow each message to its destination app.", 17, MUTED)
        self.button(544, 110, 227, 44, "Try delivery", lambda: Delivery(self, self.c).exec(), True)
        self.select(784, 110, 236, c.protocol, PROTOCOLS, c.protocol, self.change_protocol)
        self.button(1034, 110, 189, 44, "Edit ports", self.settings)
        self.box(55, 210, 1170, 363, WHITE, 25)
        self.text(88, 251, "Sender   /   " + HOST_A, 17, MUTED, 1)
        self.text(1187, 251, "Receiver   /   " + HOST_B, 17, MUTED, 1, 0, "r")
        for j, (app, port, dst, out) in enumerate(
            [
                ("Transfer", c.source, c.dest, "Inbox"),
                ("Chat", s.sock.clients["Chat"], s.sock.other, "Chat"),
            ]
        ):
            yy = 288 + 139 * j
            fg, tint = (TEAL, "#DBF3E5") if not j else ("#5E4897", "#EDE7FD")
            for x, n, v in [(87, app, port), (971, out, dst)]:
                self.box(x, yy, 219, 108, tint, 18)
                self.text(x + 23, yy + 35, n, 22, fg, 1)
                self.text(x + 23, yy + 74, "Port " + str(v), 17, INK)
            self.line(330, yy + 54, 947, yy + 54, fg, 1.5, True)
            self.arrow(941, yy + 54, fg)
            key = f"{HOST_A}:{port}  →  {HOST_B}:{dst}" if s.tcp else f"Destination  {HOST_B}:{dst}"
            self.text(638, yy + 23, key, 18, INK, 1, 594, "c", True)
            self.text(
                638,
                yy + 87,
                ("Final delivery    ·    %d bytes" % len(s.result))
                if not j
                else "Separate 2-byte routing probe",
                16,
                MUTED,
                0,
                0,
                "c",
            )
        if self.probe:
            proto, src, dst, status, app = self.probe
            self.box(56, 601, 1168, 149, MINT if app else SAND, 24)
            self.text(90, 646, f"{proto}    ·    {HOST_A}:{src}   →   {HOST_B}:{dst}", 18, INK, 1)
            self.text(90, 699, status, 21, TEAL if app else GOLD, 1, 921)
            self.button(1045, 650, 143, 45, "Clear", lambda: setattr(self, "probe", None))
            return
        self.text(64, 631, "Multiplexing", 22, INK, 1)
        self.paragraph(
            64,
            666,
            511,
            98,
            "Each sending app has its own source port. The two-byte Chat probe checks the routing table separately and stays out of the transfer results.",
            17,
            MUTED,
        )
        self.line(626, 618, 626, 748)
        self.text(674, 631, "Demultiplexing", 22, INK, 1)
        self.paragraph(
            674,
            666,
            526,
            99,
            (
                "TCP looks up the connection using both IP addresses and both ports. A new source port changes the connection key."
                if s.tcp
                else "The destination IP and port select the receiving socket. Changing only the source port still sends the data to the same app."
            ),
            17,
            MUTED,
        )

    def set_demo(self, n):
        self.demo = n % len(LESSONS)
        self.update()

    def walkthrough(self):
        title, question, explain, n, protocol, k = LESSONS[self.demo]
        self.text(58, 124, "Live demo", 33, INK, 1)
        self.text(58, 172, "Use the arrow keys to change topics.", 17, MUTED)
        if not self.projecting:
            self.button(670, 110, 230, 44, "Projector mode   F11", self.toggle_projection)
        names = [f"{j + 1:02d}    {item[0]}" for j, item in enumerate(LESSONS)]
        self.select(
            924,
            110,
            298,
            names[self.demo],
            names,
            names[self.demo],
            lambda v: self.set_demo(names.index(v)),
        )
        self.box(55, 209, 1170, 451, WHITE, 27)
        self.text(94, 262, f"{self.demo + 1:02d}  /  {len(LESSONS)}      {title}", 18, TEAL, 1)
        self.paragraph(91, 292, 696, 125, question, 37 if self.projecting else 34, INK)
        self.paragraph(94, 411, 686, 195, explain, 26 if self.projecting else 24, INK)
        if self.demo == 0:
            self.box(810, 250, 375, 366, "#E2F5E9", 22)
            for j, label in enumerate(
                [
                    "Sender app",
                    "Split and add headers",
                    "Simulate the link",
                    "Check and reorder",
                    "Deliver to the socket",
                ]
            ):
                y = 294 + 69 * j
                self.text(997, y, label, 21, INK, 1, 350, "c")
                if j < 4:
                    self.text(997, y + 32, "↓", 23, TEAL, 1, 0, "c")
        elif n:
            sim = Simulation(preset(n, protocol)).run()
            good = sim.stats["status"] == "Complete"
            tint = ROSE if not good else "#FFF0D9" if sim.retries else "#E2F5E9"
            self.box(810, 250, 375, 366, tint, 22)
            self.text(844, 299, protocol, 25, INK, 1, 309)
            self.text(845, 345, n, 18, MUTED)
            self.line(843, 380, 1148, 380, "#B9C9BF")
            result = sim.stats["status"]
            for j, (name, v) in enumerate(
                [
                    ("Delivered", f"{len(sim.received)} / {sim.n}"),
                    ("Retries", sim.retries),
                    ("Elapsed", str(sim.t) + " ms"),
                    ("Result", result),
                ]
            ):
                self.text(844, 419 + j * 51, name, 21 if self.projecting else 18, INK)
                fg = (TEAL if good else RED) if j == 3 else INK
                self.text(
                    1152,
                    419 + j * 51,
                    v,
                    26 if j == 3 else 23 if self.projecting else 19,
                    fg,
                    1,
                    183,
                    "r",
                )
        else:
            art.scene(self.q, 808, 248, 374, 193, 0 if self.demo == 1 else 1)
            for j, (name, prompt) in enumerate(team.TEAM):
                self.text(810, 476 + 53 * j, name, 19 if self.projecting else 17, INK, 1)
                self.text(
                    810, 499 + 53 * j, prompt, 19 if self.projecting else 16, MUTED, 0, 0, "l", True
                )
        for i in range(len(LESSONS)):
            self.box(95 + 48 * i, 614, 38, 5, TEAL if i <= self.demo else LINE, 2)
        self.button(56, 696, 142, 50, "Previous", lambda: self.set_demo(self.demo - 1))
        self.button(212, 696, 142, 50, "Next", lambda: self.set_demo(self.demo + 1))
        self.button(
            967,
            696,
            257,
            50,
            "Open experiment"
            if n
            else "Open sockets"
            if self.demo == 1
            else "Open lab"
            if not self.demo
            else "Compare results",
            lambda: (
                self.replay(n, protocol, k)
                if n
                else self.new_run()
                if not self.demo
                else self.switch(2)
                if self.demo == 1
                else self.lesson_compare()
            ),
            True,
        )

    def lesson_compare(self):
        self.measure = "retries" if self.demo == 13 else "time_ms"
        self.ref_name = "Clean link"
        self.select_scenario("Lost packet")
        self.switch(1)

    def init_workspace(self):
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "NetSimPro3"
        if "--check" in sys.argv:
            base = Path(os.environ.get("NETSIM_CHECK", "check")) / "sandbox"
        self.history_file = base / "recent.json"
        self.recent = projects.history(self.history_file) if "--check" not in sys.argv else []
        self.recent_tab = bool(self.recent)
        self.notice = ""
        self.probe = None
        self.projecting = False
        self.edited = False
        self.custom = None
        self.custom_rows = []
        self.ref_name = "Clean link"
        self.ref_rows = []
        self.ref_key = None
        self.graph_at = 0
        self.home_motion = [0.0, 0.0, 0.0]
        self.motion = QTimer(self)
        self.motion.timeout.connect(self.animate)
        self.editor = Composer(self)
        self.editor.hide()
        self.editor.setAccessibleName("Message")
        self.editor.setClearButtonEnabled(True)
        self.editor.textEdited.connect(self.edit_message)
        self.editor.returnPressed.connect(self.commit_message)
        self.editor.setMaxLength(32767)
        self.style_size = None

    def animate(self):
        animated = False
        for i in range(3):
            target = int(self.hover == "card" + str(i))
            v = self.home_motion[i]
            self.home_motion[i] = v + (target - v) * 0.29 if abs(target - v) > 0.02 else target
            animated |= self.home_motion[i] != target
        if time.monotonic() - self.graph_at > 0.36 and not animated:
            self.motion.stop()
        self.update()

    def position_editor(self):
        show = self.page == 0 and not self.projecting
        if show:
            where = self.toPoint(56, 117)
            self.editor.setGeometry(
                where.x(), where.y(), round(470 * self.scale), round(44 * self.scale)
            )
            size = max(13, round(16 * self.scale))
            if size != self.style_size:
                self.style_size = size
                self.editor.setStyleSheet(
                    f'QLineEdit {{background:white;placeholder-text-color:#596D62;border:1px solid #D7DFDA;border-radius:{int(14 * self.scale)}px; min-height:0;padding:0px 12px;font:{size}px "Segoe UI";}} QLineEdit:focus {{border:2px solid #438765;}}'
                )
        if self.editor.isHidden() == show:
            self.editor.setVisible(show)

    def edit_message(self, *args):
        self.pause()
        self.edited = True
        self.update()

    def discard_draft(self):
        self.editor.setText(self.c.message)
        self.edited = False
        self.setFocus()
        self.update()

    def draft(self):
        c = replace(self.c, message=self.editor.text())
        size = len(c.data())
        parts = (size + c.mss - 1) // c.mss
        if parts > 128 and c.message:
            return None, "Too long. Increase segment size in Settings."
        if parts > 128:
            c = replace(c, size=c.mss * 128)
            parts = 128
            size = c.size
        notice = ""
        if c.fault != "None" and c.target > parts:
            notice = f"{size} B   ·   {parts} pkt   ·   Fault now on #{parts}"
            c = replace(c, target=parts)
        try:
            c.validate()
        except ValueError:
            return None, "Use one line of valid text."
        return c, notice

    def fix_draft(self):
        dlg = Settings(self, replace(self.c, message=self.editor.text()))
        if dlg.exec():
            self.load(dlg.result_config)

    def commit_message(self):
        if self.edited:
            c, hint = self.draft()
            if not c:
                self.editor.setFocus()
                self.editor.selectAll()
                return False
            self.load(c)
            self.details = True
            self.panel = 2
        self.setFocus()
        return True

    def remember(self):
        entry = projects.snapshot(self.c, self.index)
        self.recent = [entry] + [r for r in self.recent if r["config"] != entry["config"]][:5]
        self.recent_tab = True
        try:
            projects.write(self.history_file, self.recent)
        except OSError:
            self.notice = "Could not save local history. Use File to save a project."
        self.update()

    def closeEvent(self, event):
        if self.page == 0 and (
            self.index or self.edited or self.playing or self.scenario == "Custom"
        ):
            if self.commit_message():
                self.remember()
        super().closeEvent(event)

    def import_run(self, path):
        data = projects.read(path)
        c, index = projects.unpack(data)
        self.restore_run(c, index)

    def restore_run(self, c, index):
        self.load(c, projects.scenario_name(c))
        self.seek(index)
        self.switch(0)
        self.remember()

    def open_project(self):
        self.pause()
        path, _ = QFileDialog.getOpenFileName(
            self, "Open a saved project or exported run", "", "NetSim project (*.json)"
        )
        if path:
            try:
                self.import_run(path)
            except (ValueError, TypeError, OSError, RecursionError) as err:
                QMessageBox.warning(self, "Cannot open this project", str(err))

    def save_project(self):
        self.pause()
        path, _ = QFileDialog.getSaveFileName(
            self, "Save project", team.suggested("Experiment.json"), "NetSim project (*.json)"
        )
        if path:
            try:
                projects.write(path, projects.snapshot(self.c, self.index))
                self.remember()
            except OSError as err:
                QMessageBox.warning(self, "Cannot save this project", str(err))

    def clear_recent(self):
        if (
            QMessageBox.question(
                self,
                "Clear recent experiments",
                "Remove local history? Your own project files will stay on disk.",
            )
            == QMessageBox.Yes
        ):
            try:
                projects.write(self.history_file, [])
            except OSError as err:
                QMessageBox.warning(self, "Cannot clear recent experiments", str(err))
                return
            self.recent = []
            self.recent_tab = False
            self.update()

    def file_menu(self):
        self.pause()
        m = QMenu(self)
        for name, fn in [
            ("New experiment      Ctrl+N", self.new_run),
            ("Open project           Ctrl+O", self.open_project),
            ("Save project            Ctrl+S", self.save_project),
        ]:
            m.addAction(name).triggered.connect(fn)
        if self.recent:
            m.addSeparator()
            for entry in self.recent:
                cfg, pos = projects.unpack(entry)
                m.addAction(
                    entry["saved"] + "    " + cfg.protocol + "    " + str(len(cfg.data())) + " B"
                ).triggered.connect(lambda checked=False, c=cfg, i=pos: self.restore_run(c, i))
            m.addSeparator()
            m.addAction("Clear recent experiments").triggered.connect(self.clear_recent)
        m.exec(self.mapToGlobal(self.toPoint(893, 64)))

    def new_run(self):
        self.load(preset("Clean link"), "Clean link")
        self.switch(0)
        self.editor.setFocus()

    def custom_compare(self):
        self.custom = replace(self.c)
        self.custom_rows = projects.five(self.custom)
        self.select_scenario("My settings")
        self.switch(1)

    def select_scenario(self, name):
        self.compare_name = name
        if name == "My settings" and self.custom is None:
            self.custom = replace(self.c)
            self.custom_rows = projects.five(self.custom)
        self.reset_chart()

    def reset_chart(self):
        self.graph_at = time.monotonic()
        self.motion.start(16)
        self.update()

    def result_rows(self):
        if self.compare_name == "My settings":
            return self.custom_rows
        return [r for r in self.bench if r["scenario"] == self.compare_name]

    def compare_config(self):
        if self.compare_name == "My settings":
            return self.custom
        return preset(self.compare_name)

    def replay_result(self, p):
        c = replace(self.compare_config(), protocol=p)
        self.load(c, projects.scenario_name(c))
        self.switch(0)

    def baselines(self):
        c = self.compare_config()
        options = ["Off"] + [
            n
            for n in SCENARIOS
            if SCENARIOS[n].get("target", 1) <= (len(c.data()) + c.mss - 1) // c.mss
        ]
        if self.ref_name not in options:
            self.ref_name = "Clean link"
        key = (asdict(c), self.ref_name)
        if key != self.ref_key:
            self.ref_key = key
            if self.ref_name == "Off":
                self.ref_rows = []
            elif self.compare_name == "My settings":
                self.ref_rows = projects.five(projects.reference(c, self.ref_name))
            else:
                self.ref_rows = [r for r in self.bench if r["scenario"] == self.ref_name]
        return options

    def toggle_projection(self):
        if not self.projecting:
            self.was_max = self.isMaximized()
            self.projecting = True
            if self.page == 4:
                self.switch(3)
            self.showFullScreen()
        else:
            self.projecting = False
            self.showMaximized() if self.was_max else self.showNormal()
        self.update()

    def animate_packet(self, e):
        k = e["kind"]
        i = e["i"]
        rev = e["way"] == "back" or k in ("ACK loss", "ACK error", "Old ACK", "Confirm", "NAK in")
        fg, _ = event_color(k)
        if k == "Retry":
            fg = "#7457AE"
        start, end = (966, 314) if rev else (314, 966)
        self.line(309, 332, 971, 332, "#9DBDAC", 1.5, True)
        for v in (6, -6):
            self.line(end, 332, end + (-8 if not rev else 8), 332 + v, "#56826F", 2)
        if not self.index:
            art.plane(self.q, 640, 332, 0.53)
            return
        if self.index == len(self.events) - 1:
            self.dot(640, 332, 21, fg)
            self.text(640, 330, "✓" if k == "Complete" else "!", 23, WHITE, 2, 0, "c")
            return
        nxt = self.events[self.index + 1]
        progress = min(1.0, self.phase * 1.13) if self.playing else 1.0
        progress = progress * progress * (3 - 2 * progress)
        travel = k in ("Send", "Retry", "SYN", "FIN ACK", "SYN ACK", "ACK", "NAK")
        lost = k in ("Loss", "ACK loss")
        damaged = k in ("Corrupt", "ACK error")
        if travel:
            dist = 0.5 if nxt["kind"] in ("Loss", "ACK loss") else 0.90
            fraction = 0.08 + (dist - 0.08) * progress
        elif k == "Buffer":
            fraction = 0.78 + 0.12 * progress
        elif lost:
            fraction = 0.5
        elif k in ("Timer", "Timeout", "Retry limit"):
            fraction = 0.09
        elif k in ("Deliver", "Confirm", "NAK in", "Old ACK", "Discard", "Duplicate") or damaged:
            fraction = 0.90
        else:
            fraction = 0.5
        x = start + (end - start) * fraction
        chip = ("#" + str(i + 1)) if i >= 0 else k
        if rev or k in ("ACK", "NAK"):
            chip = "NAK" if k in ("NAK", "NAK in") else "ACK"
        if k in ("SYN ACK", "FIN ACK"):
            chip = k
        if k == "Buffer":
            # The amber tray sits at the receiving end, even when playback pauses.
            slots = sorted(e["buf"])
            show = slots[:3]
            if i not in show:
                show = [*show[:2], i]
            left = 981 - 55 * len(show)
            self.box(left - 6, 308, 55 * len(show) + 12, 48, "#FCE8C9", 16, "#E1C59F")
            for index, packet in enumerate(show):
                at = left + 27 + 55 * index
                if packet == i:
                    at = left - 80 + (at - left + 80) * progress
                self.box(at - 24, 314, 48, 36, GOLD if packet == i else "#FFF9EE", 11)
                self.text(
                    at, 331, "#" + str(packet + 1), 16, WHITE if packet == i else GOLD, 1, 47, "c"
                )
            self.box(left - 97, 296, 80, 29, "#FFF6E7", 10)
            self.text(left - 57, 310, "Buffer", 16, GOLD, 1, 74, "c")
            return
        if k == "Retry":
            chip = f"↻  #{i + 1}"
        if k == "Timeout":
            chip = "Timer"
        if k == "Deliver":
            if self.index > 0 and i in self.events[self.index - 1]["buf"]:
                chip = f"Release  #{i + 1}"
                x = 840 + 63 * progress
            self.dot(x, 332, 22 + 7 * (1 - progress), "#B3EBD4")
        if lost or damaged:
            if lost:
                for sign in (-1, 1):
                    self.q.save()
                    self.q.setOpacity(1 - progress)
                    self.box(620 + sign * progress * 63, 316 + progress * 24, 40, 29, "#D99287", 9)
                    self.q.restore()
            self.dot(x, 332, 18, fg)
            self.text(x, 330, "×" if lost else "!", 25, WHITE, 1, 0, "c")
        else:
            w = max(68, len(chip) * 11 + 24)
            self.box(x - w / 2, 315, w, 34, fg, 11)
            self.text(x, 331, chip, 16, WHITE, 1, w - 8, "c")
        if e["buf"] and k != "Buffer" and k != "Deliver":
            self.box(996, 305, 46, 25, SAND, 10)
            self.text(1019, 317, "+" + str(len(e["buf"])), 14, GOLD, 1, 43, "c")

    def projector_header(self):
        self.text(57, 44, "NetSim Pro 3", 23, INK, 1)
        self.text(253, 45, "Projector mode", 18, TEAL)
        self.button(680, 23, 159, 46, "Live demo", lambda: self.switch(3))
        self.button(853, 23, 158, 46, "Simulator", lambda: self.switch(0))
        self.button(1026, 23, 196, 46, "Exit projector", self.toggle_projection)

    def big_replay(self):
        e = self.events[self.index]
        title, desc = self.event_copy(e)
        color, _ = event_color(e["kind"])
        self.text(60, 122, self.c.protocol + "    /    " + self.scenario, 24, TEAL, 1, 855)
        self.text(1217, 122, str(e["t"]) + " ms", 24, MUTED, 1, 0, "r")
        self.box(55, 162, 1170, 225, "#E6F3EB", 24)
        for x, server in [(165, False), (1115, True)]:
            art.endpoint(self.q, x, 258, server)
            self.text(x, 332, "Receiver" if server else "Sender", 21, INK, 1, 0, "c")
        if self.sim.tcp and e["kind"] == "Timeout":
            title += f"    ·    cwnd {self.events[self.index - 1]['cwnd']:g} → {e['cwnd']:g}"
        self.text(640, 213, title, 33, color, 1, 824, "c")
        self.text(640, 267, desc, 21, INK, 0, 852, "c")
        self.animate_packet(e)
        self.box(55, 407, 1170, 263, WHITE, 25)
        if self.sim.tcp:
            pts = self.events[: self.index + 1]
            peak = max(max(t["cwnd"], t["rwnd"]) for t in pts)
            self.text(94, 443, "Congestion window   " + str(e["cwnd"]), 22, "#6942A1", 1)
            self.text(506, 443, "Receiver window   " + str(e["rwnd"]), 22, TEAL, 1)
            self.text(1178, 443, "Send limit   " + str(e["limit"]), 22, INK, 1, 0, "r")
            for val in [0, peak / 2, peak]:
                yy = 612 - 136 * val / peak
                self.line(147, yy, 1176, yy, LINE)
                self.text(129, yy, f"{val:g}", 20, INK, 0, 65, "r")
            for key, col in [("cwnd", "#6942A1"), ("rwnd", TEAL)]:
                path = QPainterPath()
                for idx, t in enumerate(pts):
                    x = 147 + 1029 * t["t"] / max(1, e["t"])
                    y = 612 - 136 * t[key] / peak
                    if idx:
                        path.lineTo(x, path.currentPosition().y())
                        path.lineTo(x, y)
                    else:
                        path.moveTo(x, y)
                self.q.setPen(QPen(QColor(col), 4, Qt.DashLine if key == "rwnd" else Qt.SolidLine))
                self.q.setBrush(Qt.NoBrush)
                self.q.drawPath(path)
                self.dot(x, y, 5, col)
            self.text(147, 641, "0 ms", 19, INK)
            self.text(640, 641, "Window size in segments", 18, MUTED, 0, 0, "c")
            self.text(1176, 641, str(e["t"]) + " ms", 19, INK, 0, 0, "r")
        else:
            for j, (label, val) in enumerate(
                [
                    ("Delivered", str(e["delivered"]) + " / " + str(self.sim.n)),
                    ("Retries", e["retries"]),
                    ("Dropped", e["lost"]),
                    ("Buffered", len(e["buf"])),
                ]
            ):
                self.text(103 + j * 279, 463, label, 23, MUTED)
                self.text(103 + j * 279, 526, val, 40, INK, 1)
            self.paragraph(103, 581, 1078, 77, LABELS[self.c.protocol], 22, INK)
        self.button(56, 704, 140, 53, "Reset", lambda: self.seek(0))
        self.button(
            330, 704, 180, 53, "Previous event", lambda: self.seek(self.index - 1), key="Back"
        )
        self.button(525, 704, 230, 53, self.playback_label(), self.play, True, "Play")
        self.button(770, 704, 132, 53, "Step", lambda: self.seek(self.index + 1))
        self.button(1082, 704, 140, 53, "Finish", lambda: self.seek(len(self.events)))


LESSONS = [
    (
        "Problem and design",
        "Can a file arrive intact while another app is chatting?",
        "Two processes share one host. A missing segment leaves a gap. A lost ACK can cause duplicates. We use virtual time so the same fault can be replayed under different protocols.",
        None,
        None,
        None,
    ),
    (
        "Application delivery",
        "How does the receiver know which app should get the bytes?",
        "Split 960 bytes into 12 segments of 80 bytes. Map Transfer and Chat to separate ports. After the run, inspect the reassembled bytes and check that the Chat probe stayed separate.",
        None,
        None,
        None,
    ),
    (
        "UDP checksum",
        "What happens if one bit changes in transit?",
        "Open the corruption event for packet 2. A nonzero checksum residual exposes the error. UDP discards the datagram without retrying it. Finish the run and inspect the shorter payload.",
        "Bit error",
        UDP,
        "Corrupt",
    ),
    (
        "RDT 1.0",
        "What if we trust an unreliable channel?",
        "There is no checksum or feedback. All 12 packets can arrive while the final message is wrong. Compare the received bytes with the original in Payload.",
        "Bit error",
        IDEAL,
        "Damaged",
    ),
    (
        "RDT 2.0",
        "Can an unreadable ACK cause duplicate delivery?",
        "The receiver accepted packet 1, but its ACK was damaged. Repeating the data is risky because the receiver cannot distinguish this retry from a new packet.",
        "Damaged ACK",
        NAK,
        "Retry",
    ),
    (
        "RDT 2.1",
        "How can a single bit prevent duplicates?",
        "The sender alternates sequence numbers 0 and 1. The receiver recognizes the repeated packet, acknowledges it again and delivers the data only once.",
        "Damaged ACK",
        BIT,
        "Duplicate",
    ),
    (
        "RDT 2.2",
        "Can an ACK replace a NAK?",
        "When the next packet fails its checksum, the receiver repeats the ACK for the previous good packet. This signals the sender to retry. Losing feedback entirely still causes a stall.",
        "Bit error",
        ACKONLY,
        "Old ACK",
    ),
    (
        "RDT 3.0",
        "What recovers a lost acknowledgement?",
        "The sender waits 125 ms, then sends the outstanding packet again. The receiver recognizes the duplicate. Move one event at a time to see the replacement ACK.",
        "Lost ACK",
        STOP,
        "Timeout",
    ),
    (
        "Go-Back-N",
        "Why does one loss cause five retries?",
        "The receiver only accepts the next expected packet. When packet 3 is lost, the sender eventually times out and repeats packets 3 through 7.",
        "Lost packet",
        GBN,
        "Timeout",
    ),
    (
        "Selective Repeat",
        "Can the receiver keep later packets?",
        "Packet 4 waits in the buffer. Individual acknowledgements and separate timers let the sender retry packet 3 alone. Filling the gap releases the buffered data in order.",
        "Lost packet",
        SR,
        "Buffer",
    ),
    (
        "TCP flow control",
        "Which window limits a slow receiver?",
        "Start with SYN, SYN ACK and ACK. In Windows, compare the growing congestion window with the two slots offered by the receiver. The sender uses the smaller limit.",
        "Slow receiver",
        TCP,
        "SYN",
    ),
    (
        "TCP congestion",
        "How does a full link change the sending rate?",
        "Two data segments fit in the simulated link. As slow start increases the flight size, excess packets drop. On timeout the congestion window returns to one segment.",
        "Busy link",
        TCP,
        "Timeout",
    ),
    (
        "Performance review",
        "Which result matters most for a file transfer?",
        "First check that the output exactly matches the input. Then compare time, goodput and retransmissions under the same fault. These virtual measurements describe a teaching model with a fixed delay and a bounded link.",
        None,
        None,
        None,
    ),
    (
        "Scope and limitations",
        "What can these results tell us?",
        "On a fixed link, Selective Repeat saved four retries over Go-Back-N after one loss. This local model uses fixed delays and simplified TCP. Real networks need tests with changing delays and multiple flows.",
        None,
        None,
        None,
    ),
]


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("NetSim Pro 3")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    ui = Lab()
    if "--check" in sys.argv:
        folder = Path(os.environ.get("NETSIM_CHECK", "check"))
        folder.mkdir(exist_ok=True)

        def shot(name):
            app.processEvents()
            if not ui.grab().save(str(folder / (name + ".png"))):
                raise RuntimeError(name)

        assert Path(team.suggested("test.json")).is_absolute()
        assert Path(team.suggested("test.json")).parent != HERE
        assert ui.page == 4
        shot("00-home")

        def activate(key):
            ui.grab()
            next(fn for _, k, fn in ui.hits if k == key)()

        activate("card0")
        assert ui.page == 0 and ui.index == 0
        ui.grab()
        assert len({k for r, k, f in ui.hits}) == len(ui.hits)
        ui.replay("Lost packet", SR, "Loss")
        shot("01-simulator")
        ui.replay("Lost packet", SR, "Buffer")
        shot("02-buffer")
        ui.seek(next(j for j, e in enumerate(ui.events) if e["kind"] == "Deliver" and e["i"] == 3))
        shot("23-release")
        ui.replay("Bit error", UDP, "Corrupt")
        shot("03-udp")
        ui.replay("Busy link", TCP, "Timeout")
        shot("04-tcp")
        ui.seek(len(ui.events) - 1)
        shot("05-finish")
        for i, n in enumerate(["compare", "sockets", "demo"], 1):
            ui.switch(i)
            shot("0%d-%s" % (5 + i, n))
        dlg = Settings(ui, ui.c)
        dlg.adjustSize()
        dlg.grab().save(str(folder / "09-settings.png"))
        for j in (1, 2):
            dlg.tabs.setCurrentIndex(j)
            dlg.grab().save(str(folder / ("settings-" + str(j) + ".png")))
        for n in range(len(LESSONS)):
            ui.set_demo(n)
            shot("demo-%02d" % (n + 1))
        ui.replay("Busy link", TCP, "Timeout")

        ui.play()
        ui.clock -= 1.0
        ui.tick()
        assert ui.playing
        ui.pause()
        ui.seek(1)
        assert ui.index == 1

        # Exercise the same clickable controls as a visitor.
        def click(key):
            ui.grab()
            action = next((f for r, k, f in ui.hits if k == key))
            action()

        click("Reset")
        assert ui.index == 0
        click("Play")
        assert ui.playing
        click("Play")
        assert not ui.playing
        from PySide6.QtGui import QKeyEvent

        ui.focus_key = "Play"
        for expected in (True, False):
            ui.grab()
            QApplication.sendEvent(ui, QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
            assert ui.playing == expected and ui.focus_key == "Play"
        ui.focus_key = None
        click("Step")
        assert ui.index == 1
        click("Back")
        assert ui.index == 0
        click("Finish")
        assert ui.index == len(ui.events) - 1
        click("Payload")
        assert ui.panel == 2
        click("Full trace")
        assert ui.events[ui.index]["kind"] == "Timeout"
        click("Compare")
        click("All metrics")
        click("test3")
        assert ui.c.protocol == SR and ui.page == 0
        click("Live demo")
        ui.set_demo(11)
        ui.grab()
        click("Open experiment")
        assert ui.page == 0 and ui.c.protocol == TCP and (ui.events[ui.index]["kind"] == "Timeout")
        dlg.controls["dest"].setValue(8088)
        dlg.controls["message"].setText("abc")
        dlg.controls["fault"].setCurrentText("Drop data")
        dlg.controls["target"].setValue(3)
        dlg.accept()
        assert dlg.tabs.currentIndex() == 2 and dlg.error.text()
        dlg.controls["fault"].setCurrentText("None")
        dlg.accept()
        assert dlg.result_config.dest == 8088
        team.write_pdf(folder / "Lab-notes.pdf", [("", "")] * 3)
        ui.switch(4)
        activate("card1")
        assert ui.page == 1
        activate("Home")
        activate("card2")
        assert ui.page == 3
        for j in range(len(LESSONS)):
            ui.set_demo(j)
            ui.grab()
            activate(
                "Open experiment"
                if 1 < j < 12
                else ("Open lab" if j == 0 else "Open sockets" if j == 1 else "Compare results")
            )
            assert ui.page == (2 if j == 1 else 1 if j >= 12 else 0)
            if j == 13:
                assert ui.compare_name == "Lost packet" and ui.measure == "retries"
            ui.switch(3)
        for j in range(3):
            ui.switch(4)
            ui.recent_tab = False
            activate("try" + str(j))
            assert ui.page == 0 and ui.c.protocol == [SR, UDP, TCP][j]
        assert dlg.result_config.data() == b"abc"
        # Simulate the user's actual editor, key events and button hit regions.
        from PySide6.QtGui import QMouseEvent

        ui.new_run()
        ui.grab()

        def press(key):
            ui.grab()
            rect = next(rect for rect, k, _ in ui.hits if k == key)
            pt = QPointF(ui.toPoint(rect.center().x(), rect.center().y()))
            QApplication.sendEvent(
                ui,
                QMouseEvent(
                    QEvent.MouseButtonPress, pt, pt, pt, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier
                ),
            )

        assert not ui.editor.isHidden()
        ui.load(replace(ui.c, mss=3, size=15))
        ui.measure = "time_ms"
        for ch in "NetSim workshop":
            QApplication.sendEvent(ui.editor, QKeyEvent(QKeyEvent.KeyPress, 0, Qt.NoModifier, ch))
        assert ui.edited and ui.editor.text() == "NetSim workshop"
        shot("12-compose")
        press("Play")
        assert ui.c.message == "NetSim workshop" and ui.playing
        ui.pause()
        ui.load(replace(ui.c, mss=80))
        ui.link_change("Lost packet")
        assert ui.c.target == 1 and ui.c.message == "NetSim workshop"
        ui.load(replace(ui.c, mss=3, target=3, seed=71, source=50001))
        ui.seek(11)
        projects.write(folder / "example-project.json", projects.snapshot(ui.c, ui.index))
        saved_events = ui.events
        ui.new_run()
        ui.import_run(folder / "example-project.json")
        assert ui.index == 11 and ui.events == saved_events
        press("Finish")
        press("Payload")
        assert ui.sim.result == b"NetSim workshop" and ui.panel == 2
        shot("13-reassembled")
        press("Compare my settings")
        assert ui.page == 1 and ui.compare_name == "My settings"
        assert len(ui.result_rows()) == 5 and ui.result_rows()[0]["segments"] == 5
        save_csv(folder / "custom-comparison.csv", ui.result_rows())
        with open(folder / "custom-comparison.csv", encoding="utf-8-sig") as f:
            reading = list(csv.DictReader(f))
            assert len(reading) == 5 and all(
                a == {k: str(v) for k, v in b.items()} for a, b in zip(reading, ui.result_rows())
            )
        shot("14-custom")
        for m in ["kbps", "loss_pct", "losses", "retries", "time_ms"]:
            ui.measure = m
            ui.grab()
        assert ui.ref_rows[0]["segments"] == 5
        ui.ref_name = "Off"
        ui.grab()
        assert not ui.ref_rows
        ui.ref_name = "Clean link"
        press("test2")
        assert ui.c.protocol == GBN and ui.c.seed == 71 and ui.sim.n == 5 and ui.c.source == 50001
        ui.seek(8)
        press("Home")
        shot("15-history")
        assert projects.history(ui.history_file)[0]["position"] == 8
        press("Continue last run  →")
        assert ui.index == 8 and ui.c.protocol == GBN
        ui.replay("Busy link", TCP, "Timeout")
        ui.projecting = True
        shot("16-projector")
        ui.switch(3)
        for k in range(len(LESSONS)):
            ui.set_demo(k)
            shot("stage-%02d" % (k + 1))
        ui.projecting = False
        ui.switch(2)
        delivery = Delivery(ui, ui.c)
        delivery.protocol.setCurrentText(UDP)
        delivery.src.setValue(46000)
        assert delivery.send() == "Chat"
        delivery.adjustSize()
        delivery.grab().save(str(folder / "17-sockets-dialog.png"))
        delivery.protocol.setCurrentText(TCP)
        assert delivery.send() is None and "No matching connection" in delivery.note.text()
        delivery.route(False)
        assert delivery.send() == "Inbox"
        delivery.reject()
        shot("18-delivery")
        settings = Settings(ui, Config(protocol=STOP, delay=500, timeout=10, fault="Drop ACK"))
        settings.tabs.setCurrentIndex(1)
        assert "Early retries" in settings.error.text()
        settings.adjustSize()
        settings.grab().save(str(folder / "19-delay.png"))
        settings.suggest.click()
        assert settings.read().timeout > 1000 and not settings.error.text()
        settings.tabs.setCurrentIndex(2)
        for p in (UDP, IDEAL):
            settings.controls["protocol"].setCurrentText(p)
            assert not settings.controls["ackloss"].isEnabled() and settings.read().fault == "None"
            assert not settings.controls["fault"].model().item(3).isEnabled()
        settings.grab().save(str(folder / "20-disabled.png"))
        settings.controls["protocol"].setCurrentText(TCP)
        assert settings.controls["ackbad"].isEnabled()
        settings.controls["size"].clear()
        settings.controls["message"].setText("hello")
        assert settings.preview.text().startswith("5 B")
        assert not settings.controls["size"].isEnabled()
        ui.replay("Lost packet", SR, "Buffer")
        ui.resize(960, 600)
        shot("21-small")
        ui.switch(1)
        shot("22-small-compare")
        ui.replay("Busy link", TCP, "Timeout")
        ui.resize(1280, 800)
        ui.switch(4)
        ui.recent_tab = False
        ui.recent = []
        ui.motion.stop()

        ui.new_run()
        ui.editor.setText("Draft at event zero")
        ui.edit_message()
        ui.commit_message()
        ui.new_run()
        assert ui.recent[0]["config"]["message"] == "Draft at event zero"
        ui.replay("Damaged ACK", TCP, "ACK error")
        shot("24-ack")
        ui.resize(1000, 618)
        ui.grab()
        for p in PROTOCOLS:
            ui.replay("Mixed faults", p)
            ui.grab()
            ui.seek(len(ui.events))
            ui.grab()
        # Check an actual native Qt event loop and normal window close.
        ui.setAttribute(Qt.WA_DontShowOnScreen, True)
        ui.show()
        app.processEvents()
        assert not ui.editor.isHidden()
        for flag in (True, False):
            QApplication.sendEvent(ui, QKeyEvent(QKeyEvent.KeyPress, Qt.Key_F11, Qt.NoModifier))
            app.processEvents()
            ui.grab()
            assert ui.projecting == flag and ui.editor.isHidden() == flag
        ui.load(Config(protocol=SR))
        ui.seek(0)
        ui.speed = 2
        for protocol, name in [
            (SR, "Lost packet"),
            (UDP, "Bit error"),
            (TCP, "Busy link"),
            (BIT, "Bit error"),
        ]:
            ui.replay(name, protocol)
            ui.playing = True
            ui.phase = 0.52
            painted = set()
            for ix, ev in enumerate(ui.events):
                if ev["kind"] not in painted:
                    ui.index = ix
                    ui.grab()
                    painted.add(ev["kind"])
            ui.pause()
        ui.seek(0)
        ui.speed = 16
        ui.play()
        QTimer.singleShot(310, ui.close)
        QTimer.singleShot(900, app.quit)
        app.exec()
        ui.pause()
        assert ui.index > 0, "Playback timer failed"

        save_csv(folder / "comparison.csv", ui.bench)
        for p, name in [
            (UDP, "Bit error"),
            (IDEAL, "Bit error"),
            (NAK, "Damaged ACK"),
            (BIT, "Damaged ACK"),
            (ACKONLY, "Bit error"),
            (STOP, "Lost ACK"),
            (GBN, "Lost packet"),
            (SR, "Lost packet"),
            (TCP, "Busy link"),
            (TCP, "Slow receiver"),
        ]:
            run = Simulation(preset(name, p)).run()
            filename = (p + "-" + name).replace(" ", "-")
            save_csv(folder / ("log-" + filename + ".csv"), run.events)
            (folder / ("run-" + filename + ".json")).write_text(
                json.dumps(
                    dict(config=asdict(run.c), stats=run.stats, events=run.events), indent=2
                ),
                encoding="utf8",
            )
        import tests

        count = tests.run_checks(folder)
        (folder / "success.txt").write_text(
            "Desktop app check passed. Native Qt event loop, typing, playback, project restore, history, socket probes, validation, custom CSV, PDF, projector and chart checks passed. "
            + str(count)
            + " engine checks passed. "
            + str(len(ui.bench))
            + " comparisons.",
            encoding="utf8",
        )
        return
    screen = app.primaryScreen().availableGeometry()
    if screen.height() < 892 or screen.width() < 1380:
        ui.showMaximized()
    else:
        ui.show()
    sys.exit(app.exec())
