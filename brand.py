from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter

import art

a = QGuiApplication([])
im = QImage(256, 256, QImage.Format_ARGB32)
im.fill(Qt.transparent)
p = QPainter(im)
p.setRenderHint(QPainter.Antialiasing)
art.area(p, 5, 5, 246, 246, "#EFF7EF", 59)
art.mark(p, 128, 128, 5.6)
p.end()
assert im.save("NetSim.ico")
