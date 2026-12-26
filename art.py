"""Small vector scenes shared by the home cards and transport view."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainterPath, QPen, QPolygonF


def ramp(x, y, u, v, *colors):
    g = QLinearGradient(x, y, u, v)
    for i, c in enumerate(colors):
        g.setColorAt(i / (len(colors) - 1), QColor(c))
    return QBrush(g)


def area(p, x, y, w, h, brush, r=0):
    p.setPen(Qt.NoPen)
    p.setBrush(brush if isinstance(brush, QBrush) else QColor(brush))
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def poly(p, color, *points):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color) if isinstance(color, str) else color)
    p.drawPolygon(QPolygonF([QPointF(*pt) for pt in points]))


def curve(p, brush, x, y, *nodes, width=0, dash=False):
    path = QPainterPath(QPointF(x, y))
    for pt in nodes:
        if len(pt) == 2:
            path.lineTo(*pt)
        else:
            path.cubicTo(*pt)
    if isinstance(brush, str):
        brush = QBrush(QColor(brush))
    if width:
        pen = QPen(brush, width, Qt.DashLine if dash else Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(brush)
    p.drawPath(path)


def mark(p, x, y, scale=1):
    p.save()
    p.translate(x, y)
    p.scale(scale, scale)
    p.rotate(35)
    for j in range(4):
        area(p, 1, 1, 12, 12, "#193D30" if j != 1 else "#63B382", 5)
        p.rotate(90)
    p.restore()


def plane(p, x, y, k=1):
    p.save()
    p.translate(x, y)
    p.scale(k, k)
    poly(p, "#41786B", (-6, 6), (2, 30), (19, 12))
    poly(p, ramp(-30, 0, 53, -35, "#94D3C8", "#46977F"), (-13, 1), (2, 30), (55, -37))
    poly(p, ramp(0, 0, 50, -20, "#FFFFFF", "#E7FFFA"), (-59, -8), (55, -37), (-13, 3))
    poly(p, ramp(0, -18, 8, 28, "#F8FFFA", "#BEEDDC"), (-2, 10), (55, -37), (28, 38))
    p.restore()


def star(p, x, y, k=1, col="#FFFFFF"):
    p.save()
    p.translate(x, y)
    p.scale(k, k)
    curve(
        p,
        col,
        0,
        -9,
        (1, -2, 2, -1, 8, 0),
        (2, 1, 1, 2, 0, 9),
        (-1, 2, -2, 1, -8, 0),
        (-2, -1, -1, -2, 0, -9),
    )
    p.restore()


def cloud(p, x, y, k=1):
    p.save()
    p.translate(x, y)
    p.scale(k, k)
    curve(
        p,
        "#CAFFFFFF",
        0,
        0,
        (1, -6, 12, -8, 18, -7),
        (26, -21, 44, -15, 45, -9),
        (56, -9, 61, -5, 63, 0),
    )
    p.restore()


def scene(p, x, y, w, h, i, over=False):
    p.save()
    r = QRectF(x, y, w, h)
    path = QPainterPath()
    path.addRoundedRect(r, 24, 24)
    p.setClipPath(path)
    p.translate(x, y)
    palette = [
        ("#DDF6E8", "#B3EAD6", "#94D8C5"),
        ("#FFECD6", "#FFE2BD", "#FFD29E"),
        ("#F0ECFF", "#E2DBFF", "#CFC6F9"),
    ]
    area(p, 0, 0, w, h, ramp(0, 0, w, h, *palette[i]))
    p.translate(w, h)
    p.scale(w / 380, h / 222)
    p.translate(-380, -222)
    if i == 0:
        area(p, 270, 52, 86, 86, ramp(0, 52, 0, 138, "#FFFBD8", "#FFE6A0"), 43)
        cloud(p, 302, 113, 0.95)
        cloud(p, 205, 89, 0.6)
        curve(
            p,
            "#87CFB3",
            -4,
            223,
            (66, 200, 120, 228, 178, 182),
            (244, 123, 270, 177, 316, 149),
            (352, 130, 369, 122, 392, 119),
            (400, 230),
            (-4, 230),
        )
        curve(
            p,
            ramp(250, 110, 300, 235, "#45AD90", "#31957E"),
            126,
            235,
            (212, 215, 238, 149, 295, 170),
            (339, 178, 354, 154, 392, 145),
            (395, 235),
        )
        curve(
            p,
            "#247666",
            208,
            234,
            (247, 185, 295, 226, 333, 187),
            (350, 172, 379, 170, 390, 178),
            (389, 240),
        )
        curve(
            p,
            "#367A6C",
            139,
            188,
            (205, 176, 202, 119, 170, 132),
            (142, 150, 200, 178, 264, 110),
            width=1.75,
            dash=True,
        )
        plane(p, 290, 95 - (4 if over else 0), 0.96)
        star(p, 357, 47, 0.8)
        star(p, 237, 116, 0.7)
    elif i == 1:
        area(p, 250, 74, 124, 124, ramp(235, 65, 265, 193, "#FFF7E5", "#FFCA82"), 62)
        curve(
            p,
            "#FFCF99",
            -4,
            228,
            (99, 192, 161, 234, 235, 185),
            (276, 160, 353, 205, 390, 154),
            (390, 229),
        )
        curve(
            p,
            "#F6AE73",
            120,
            226,
            (200, 191, 256, 192, 320, 212),
            (353, 218, 369, 198, 390, 184),
            (390, 230),
        )
        for j, (xx, top, colors) in enumerate(
            [
                (198, 167, ("#FFFAEC", "#FFE5B2", "#E6A061")),
                (247, 136, ("#FFF6D9", "#FFC766", "#E78941")),
                (296, 95, ("#FFCC8D", "#FA914B", "#D26333")),
            ]
        ):
            a, b, c = colors
            top -= 4 if over else 0
            poly(
                p,
                ramp(0, top, 0, 210, b, a),
                (xx, top),
                (xx + 34, top + 12),
                (xx + 34, 227),
                (xx, 227),
            )
            poly(p, c, (xx + 34, top + 12), (xx + 50, top + 3), (xx + 50, 229), (xx + 34, 229))
            poly(p, a, (xx, top), (xx + 16, top - 9), (xx + 50, top + 3), (xx + 34, top + 12))
        curve(
            p,
            "#A75A38",
            183,
            145,
            (209, 142, 223, 96, 251, 97),
            (278, 97, 285, 64, 310, 49),
            width=2.6,
        )
        curve(p, "#A75A38", 294, 49, (310, 49), (309, 65), width=2.6)
        star(p, 352, 74, 0.9)
        star(p, 225, 91, 0.55)
    else:
        area(p, 209, 75, 185, 185, ramp(240, 75, 330, 223, "#F9F5FF", "#BAADE9"), 90)
        curve(
            p,
            "#B1A2E7",
            100,
            230,
            (191, 192, 243, 228, 300, 188),
            (358, 150, 366, 176, 399, 146),
            (400, 234),
        )
        for tx in [235, 337]:
            curve(p, "#614E98", 284, 137, (tx, 226), width=6)
        p.save()
        p.translate(284, 112)
        p.rotate(-8 if not over else -5)
        area(p, -65, -45, 130, 105, "#8E76CC", 10)
        area(p, -65, -51, 130, 105, "#FFFEFF", 10)
        area(p, -56, -41, 112, 82, ramp(-55, -36, 40, 37, "#D5C8FF", "#AE99F7"), 6)
        area(p, -73, -57, 146, 13, "#7257B6", 6)
        area(p, -25, -24, 50, 50, "#FFFFFF", 25)
        poly(p, "#7253BA", (-5, -9), (-5, 12), (11, 1))
        p.restore()
        star(p, 349, 34, 1.2)
        star(p, 201, 95, 0.9)
        star(p, 367, 98, 0.5)
    p.restore()


def endpoint(p, x, y, server=False):
    p.save()
    p.translate(x, y)
    if not server:
        area(p, -50, -36, 100, 67, "#42685D", 8)
        area(p, -45, -31, 90, 57, ramp(0, -31, 0, 26, "#91D9C1", "#CEEBDD"), 4)
        area(p, -61, 30, 122, 7, "#6F9589", 3)
        area(p, -14, 30, 28, 3, "#E4F7EC", 2)
        plane(p, 0, -2, 0.44)
    else:
        for yy in (-35, -9, 17):
            area(p, -43, yy, 86, 24, "#53756B", 5)
            area(p, -43, yy, 86, 20, "#8CC3B0", 5)
            area(p, -34, yy + 7, 6, 6, "#FFFFFF", 3)
            area(p, -23, yy + 7, 6, 6, "#406A5C", 3)
            area(p, 9, yy + 9, 23, 3, "#426F61", 1.5)
    p.restore()
