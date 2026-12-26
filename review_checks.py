"""Extra headless checks. Run after installing the dependencies in requirements.txt."""

import csv
import io
import os
import sys
import tempfile
from dataclasses import replace

import projects
from engine import (
    ACKONLY,
    BIT,
    GBN,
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
    preset,
)


def cross_check():
    count = 0
    # Five workloads, five final-segment fault choices and two socket layouts.
    for p in PROTOCOLS:
        for data, mss in [("", 1024), ("A", 1), ("café", 2), ("z" * 128, 1), ("a" * 255, 5)]:
            for port in [51000, 65535]:
                for fault in ["None", "Drop data", "Flip data", "Drop ACK", "Flip ACK"]:
                    cfg = Config(
                        protocol=p,
                        size=65535,
                        message=data,
                        source=port,
                        dest=port,
                        mss=mss,
                        fault=fault,
                        target=((len(data.encode()) if data else 65535) + mss - 1) // mss,
                    )
                    t = Simulation(cfg).run()
                    assert (
                        t.sock.mail["Chat"] == [b"hi"]
                        and b"".join(t.sock.mail["Inbox"]) == t.result
                    )
                    assert t.stats["exact"] == (t.result == cfg.data())
                    status = "Complete"
                    if fault == "Drop data" and p in (UDP, IDEAL):
                        status = "Partial"
                    if fault == "Drop data" and p in (NAK, BIT, ACKONLY):
                        status = "Stalled"
                    if fault == "Flip data" and p in (UDP, IDEAL):
                        status = "Partial" if p == UDP else "Damaged"
                    if fault == "Drop ACK" and p in (NAK, BIT, ACKONLY):
                        status = "Stalled"
                    if fault == "Flip ACK" and p == NAK:
                        status = "Duplicate"
                    assert status == t.stats["status"], (p, fault, status, t.stats)
                    count += 1
    return count


def tables():
    count = 0
    for name in SCENARIOS:
        for j in range(8):
            c = replace(
                preset(name),
                message="Network Δ test " + str(j),
                mss=2 + j % 3,
                seed=101 + j,
                capacity=2 + j * 2,
                window=j + 1,
                rwnd=j + 1,
            )
            rows = projects.five(c)
            stream = io.StringIO()
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
            values = list(csv.DictReader(io.StringIO(stream.getvalue())))
            assert len(values) == 5
            for row, p in zip(values, projects.COMPARE):
                actual = Simulation(replace(c, protocol=p)).run().stats
                assert all(str(v) == row[key] for key, v in actual.items())
                count += 1
    return count


def desktop():
    from gui import LESSONS, STYLE, Delivery, Lab, QApplication, Qt, Settings

    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    sys.argv.append("--check")
    with tempfile.TemporaryDirectory() as td:
        os.environ["NETSIM_CHECK"] = td
        lab = Lab()
        lab.setAttribute(Qt.WA_DontShowOnScreen, True)
        lab.show()
        # Hidden windows cannot be activated through the platform window manager.
        app.setActiveWindow(lab)
        app.processEvents()
        lab.new_run()
        lab.grab()
        lab.setFocus()
        lab.focus_key = "Profile"
        lab.focusNextPrevChild(True)
        assert lab.editor.hasFocus()
        lab.focusNextPrevChild(True)
        assert lab.focus_key == lab.c.protocol
        lab.focusNextPrevChild(False)
        assert lab.editor.hasFocus()
        lab.focusNextPrevChild(False)
        assert lab.focus_key == "Profile"
        lab.editor.setText("z" * 20000)
        lab.edit_message()
        lab.editor.setFocus()
        lab.focusNextPrevChild(True)
        assert lab.edited and lab.editor.hasFocus()
        lab.discard_draft()
        for p in PROTOCOLS:
            d = Settings(lab, preset("Clean link", p))
            assert d.controls["ackloss"].isEnabled() == (p not in (UDP, IDEAL))
            assert d.controls["rwnd"].isEnabled() == (p in (SR, TCP))
            assert d.controls["window"].isEnabled() == (p in (GBN, SR))
            assert d.controls["timeout"].isEnabled() == (p in (STOP, GBN, SR, TCP))
            d.reject()
        for p in (UDP, TCP):
            d = Delivery(lab, preset("Clean link", p))
            for s in (51000, 51001, 2222, 65535):
                for dst in (8080, 8081):
                    d.src.setValue(s)
                    d.dst.setValue(dst)
                    appname = "Inbox" if dst == 8080 else "Chat"
                    assert d.send() == (appname if p == UDP or s - 51000 == dst - 8080 else None)
            d.reject()
        for w, h in [(900, 570), (1280, 800)]:
            lab.resize(w, h)
            for page in range(5):
                lab.switch(page)
                assert not lab.grab().isNull()
            for j, (_, _, _, scenario, proto, event) in enumerate(LESSONS):
                lab.switch(3)
                lab.set_demo(j)
                lab.grab()
                lab.hits[-1][-1]()
                if scenario:
                    assert lab.c.protocol == proto and lab.events[lab.index]["kind"] == event
                else:
                    assert lab.page == (0 if j == 0 else 2 if j == 1 else 1)
        lab.close()
    print(
        "Desktop checks passed. Forward and reverse focus, draft validation, 9 modes, 16 socket probes, 5 pages and 14 topics at two sizes."
    )


if __name__ == "__main__":
    print(cross_check(), "end-to-end cases passed")
    print(tables(), "custom CSV rows matched individual traces")
    desktop()
