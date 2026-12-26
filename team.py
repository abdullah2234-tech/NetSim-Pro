"""Export notes for three lab roles without storing student identities."""

from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QStandardPaths, Qt
from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

TEAM = (
    ("Sender", "Track retries"),
    ("Channel", "Inspect losses"),
    ("Receiver", "Verify delivery"),
)


def suggested(name):
    docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
    return str((Path(docs) if docs and Path(docs).is_dir() else Path.home()) / name)


def write_pdf(path, entries):
    pdf = QPdfWriter(str(path))
    pdf.setResolution(96)
    pdf.setPageSize(QPageSize(QPageSize.A4))
    pdf.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
    pdf.setTitle("NetSim Pro | Lab observations")
    p = QPainter(pdf)
    if not p.isActive():
        raise OSError("The PDF could not be created.")

    def draw(x, y, w, h, txt, size, bold=False, color="#1A2C26"):
        f = QFont("Segoe UI")
        f.setPixelSize(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(x, y, w, h), Qt.TextWrapAnywhere | Qt.TextWordWrap, txt)

    draw(
        60,
        57,
        660,
        36,
        "NETSIM PRO     /     LAB NOTES                                      PROJECT APPENDIX",
        15,
        True,
        "#215E48",
    )
    draw(60, 102, 675, 60, "Lab observations", 35, True)
    draw(
        60,
        168,
        667,
        62,
        "Describe the transfer from each point of view. Record what changed after the fault and how to reproduce the result.",
        16,
    )
    for i, (name, prompt) in enumerate(TEAM):
        y = 253 + i * 254
        p.fillRect(QRectF(60, y, 666, 2), QColor("#D7DDEB"))
        draw(60, y + 16, 480, 34, name, 20, True)
        draw(540, y + 19, 195, 30, prompt, 16, True, "#215E48")
        draw(60, y + 62, 668, 23, "Observation", 15, True)
        draw(60, y + 91, 660, 79, entries[i][0], 15)
        draw(60, y + 176, 660, 23, "Live demonstration", 15, True)
        draw(60, y + 203, 660, 48, entries[i][1], 15)
    p.end()


def edit(parent):
    d = QDialog(parent)
    d.setWindowTitle("Lab observations")
    layout = QVBoxLayout(d)
    d.setMinimumWidth(620)
    layout.addWidget(QLabel("Record an observation and a reproducible step for each role."))
    entries = []
    for name, prompt in TEAM:
        layout.addWidget(QLabel(name + "    /    " + prompt))
        job = QPlainTextEdit()
        job.setFixedHeight(67)
        job.setPlaceholderText("Observation, up to 225 characters")
        demo = QLineEdit()
        demo.setMaxLength(110)
        demo.setPlaceholderText("Scenario to demonstrate")
        layout.addWidget(job)
        layout.addWidget(demo)
        entries.append((job, demo))
    ok = QPushButton("Save lab notes as PDF")
    ok.setObjectName("primary")
    layout.addWidget(ok)

    def save():
        rows = [(" ".join(a.toPlainText().split()), b.text().strip()) for a, b in entries]
        if any(not 0 < len(a) <= 225 or not b for a, b in rows):
            QMessageBox.warning(
                d, "Check the form", "Fill all fields. The limit is 225 characters per observation."
            )
            return
        path, _ = QFileDialog.getSaveFileName(
            d, "Save appendix", suggested("Lab-notes.pdf"), "PDF (*.pdf)"
        )
        if path:
            try:
                write_pdf(path, rows)
            except OSError as e:
                QMessageBox.warning(d, "Export failed", str(e))
                return
            d.accept()

    ok.clicked.connect(save)
    d.exec()
