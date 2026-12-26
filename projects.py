"""Versioned project files store inputs and a playhead, never executable data."""

import json
import os
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from engine import GBN, SCENARIOS, SR, STOP, TCP, UDP, Config, Simulation, preset

COMPARE = (UDP, STOP, GBN, SR, TCP)


def snapshot(config, position):
    return dict(
        version=3,
        config=asdict(config),
        position=position,
        saved=datetime.now().strftime("%d %b, %H:%M"),
    )


def unpack(data):
    if not isinstance(data, dict) or data.get("version", 3) != 3:
        raise ValueError("Unsupported project version.")
    values = data.get("config")
    if not isinstance(values, dict) or set(values) != set(vars(Config())):
        raise ValueError("The file does not contain a complete run configuration.")
    c = Config(**values)
    c.validate()
    pos = data.get("position", 0)
    if type(pos) is not int or pos < 0:
        raise ValueError("Invalid playback position.")
    return c, pos


def read(path):
    path = Path(path)
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Choose a project under 32 MB.")
    return json.loads(path.read_text("utf-8-sig"))


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + str(os.getpid()) + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(path)


def history(path):
    try:
        data = read(path)
        if isinstance(data, list):
            for item in data[:6]:
                unpack(item)
                if not isinstance(item.get("saved"), str):
                    return []
            return data[:6]
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return []


def scenario_name(c):
    return next((name for name in SCENARIOS if preset(name, c.protocol) == c), "Custom")


def five(c):
    return [
        Simulation(replace(c, protocol=p)).run().stats
        | {"scenario": "My settings", "bytes": len(c.data()), "mss": c.mss, "seed": c.seed}
        for p in COMPARE
    ]


def reference(c, name):
    # A preset baseline retains the current data and ports, varying only the network.
    ref = replace(
        preset(name), size=c.size, mss=c.mss, message=c.message, source=c.source, dest=c.dest
    )
    ref.validate()
    return ref


def explain(rows):
    exact = [r for r in rows if r["exact"] and r["status"] == "Complete"]
    if not exact:
        return "No confirmed complete transfer. Check the fault settings and timer, then inspect the final payload."
    fast = min(r["time_ms"] for r in exact)
    fastest = [r["protocol"] for r in exact if r["time_ms"] == fast]
    lead = (
        " and ".join(fastest)
        + (" tie at " if len(fastest) > 1 else " finishes first at ")
        + str(fast)
        + " ms. "
    )
    a, b = rows[2:4]
    if a["status"] == b["status"] == "Complete" and a["retries"] > b["retries"]:
        reason = f"Go-Back-N retries {a['retries']} segments in total. Selective Repeat retries {b['retries']}. Check the receive window for buffering."
    elif rows[0]["status"] != "Complete":
        reason = "UDP leaves a gap because it does not retry missing or damaged data."
    elif rows[-1]["losses"]:
        reason = "TCP reduces its sending window after a timeout. Its time also includes setup and close."
    else:
        reason = "UDP skips the handshake and acknowledgments. Reliable transfers spend time waiting for feedback."
    return lead + reason
