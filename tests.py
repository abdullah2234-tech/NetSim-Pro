"""Reproducible checks. Run python tests.py from the source directory."""

import csv
from dataclasses import asdict, replace
from pathlib import Path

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
    Sockets,
    checksum,
    preset,
    wire,
)


def run_checks(out):
    out = Path(out)
    out.mkdir(exist_ok=True)
    rows = []

    def check(name, test, detail):
        rows.append((name, "PASS" if test else "FAIL", str(detail)))
        if not test:
            raise AssertionError(name + " / " + str(detail))

    def case(name, p=SR, **changes):
        return Simulation(replace(preset(name, p), **changes)).run()

    def trace(sim, k):
        return [e for e in sim.events if e["kind"] == k]

    for p in PROTOCOLS:
        s = case("Clean link", p)
        check("Clean transmission / " + p, s.stats["exact"] and s.retries == 0 and (s.n == 12), s.t)
        t = case("Clean link", p, message="Lab ✓ | computer networks", mss=3)
        check("UTF-8 split / " + p, t.data == t.result and 0 < len(t.parts[-1]) <= 3, len(t.result))

    check(
        "Internet checksum example", checksum(bytes.fromhex("0001f203f4f5f6f7")) == 8717, "0x220D"
    )
    check("Odd byte padding", checksum(b"abc") == 15261, "0x3B9D")
    for p in (UDP, TCP):
        raw, cs = wire(Config(protocol=p), b"odd", 1001, 7001, 24, 640)
        check(p + " pseudo-header", checksum(raw) == 0 and checksum(raw[:-1] + b"e") != 0, cs)
    u = case("Bit error", UDP)
    check(
        "UDP rejects corrupt data",
        len(u.received) == 11 and u.retries == 0 and (not u.stats["exact"]),
        len(u.result),
    )
    check("UDP has no feedback", not trace(u, "ACK") and (not trace(u, "SYN")), "no ACK")
    u = case("Bit error", IDEAL)
    check(
        "RDT 1.0 lacks detection", len(u.received) == 12 and u.result != u.data, u.stats["status"]
    )
    u = case("Bit error", NAK)
    check("RDT 2.0 uses NAK", len(trace(u, "NAK")) == 1 and u.result == u.data, u.retries)
    u = case("Damaged ACK", NAK)
    check("RDT 2.0 ACK ambiguity", u.duplicates == 1 and (not u.stats["exact"]), len(u.result))
    u = case("Damaged ACK", BIT)
    check(
        "RDT 2.1 suppresses duplicates",
        u.result == u.data and len(trace(u, "Duplicate")) == 1,
        u.retries,
    )
    u = case("Bit error", ACKONLY)
    check(
        "RDT 2.2 repeats ACK",
        not trace(u, "NAK") and trace(u, "Old ACK") and u.stats["exact"],
        u.retries,
    )
    u = case("Lost ACK", ACKONLY)
    check("RDT 2.2 no timeout", u.stats["status"] == "Stalled" and u.retries == 0, u.stop_reason)
    u = case("Lost ACK", STOP)
    check(
        "RDT 3.0 timeout",
        u.result == u.data and trace(u, "Timeout")[0]["t"] == 125 and (u.retries == 1),
        u.t,
    )
    g = case("Lost packet", GBN)
    s = case("Lost packet", SR)
    check(
        "GBN entire unconfirmed window",
        [e["i"] + 1 for e in trace(g, "Retry")] == [3, 4, 5, 6, 7] and g.t == 365,
        g.t,
    )
    check(
        "SR buffers and retries one",
        [e["i"] for e in trace(s, "Retry")] == [2]
        and s.t == 285
        and (len(trace(s, "Buffer")) >= 1),
        s.t,
    )
    check(
        "GBN no buffering",
        not trace(g, "Buffer") and len(trace(g, "Discard")) == 4,
        len(trace(g, "Discard")),
    )
    check(
        "Cumulative ACK covers lost ACK",
        case("Lost ACK", GBN).retries == 0 and case("Lost ACK", SR).retries == 1,
        "0 and 1",
    )
    t = case("Clean link", TCP)
    check(
        "TCP handshake",
        [e["flags"] for e in t.events[3:6]] == ["SYN", "SYN ACK", "ACK"],
        t.events[5]["ack"],
    )
    check(
        "TCP close",
        [e["flags"] for e in t.events[-5:-1]] == ["FIN ACK", "ACK", "FIN ACK", "ACK"],
        "four segments",
    )
    check(
        "TCP byte numbering",
        trace(t, "Send")[1]["seq"] == 1081 and trace(t, "Confirm")[0]["ack"] == 1081,
        "1081",
    )
    check("Slow start", max((e["cwnd"] for e in t.events)) > 4, max((e["cwnd"] for e in t.events)))
    t = case("Slow receiver", TCP)
    check("Receiver cap", t.peak == 2 and t.t == 840 and t.stats["exact"], t.peak)
    t = case("Busy link", TCP)
    check(
        "Congestion timeout",
        t.lost > 0 and trace(t, "Timeout")[0]["cwnd"] == 1 and t.stats["exact"],
        t.lost,
    )
    check("Long delay triggers premature timeout", case("Long delay", STOP).retries == 12, 12)
    s = case("Clean link", UDP, dest=65535, source=65535)
    check(
        "Port separation",
        s.sock.mail["Chat"] == [b"hi"] and s.sock.other == 1 and (s.result == s.data),
        s.sock.other,
    )
    check("UDP destination route", s.sock.key(42, 125) == s.sock.key(43, 125), s.sock.key(43, 125))
    check("TCP 4-tuple", t.sock.key(42, 125) != t.sock.key(43, 125), t.sock.key(42, 125))
    check("Unbound port", s.sock.deliver(5000, 8080, b"x") is None, "rejected")
    t = case("Clean link", SR, loss=100)
    check("100% loss terminates", t.stats["status"] == "Stalled" and t.tx < 256, t.tx)
    t = case("Clean link", TCP, size=201, mss=100)
    check(
        "TCP short final segment",
        trace(t, "Confirm")[-1]["ack"] == 1202,
        trace(t, "Confirm")[-1]["ack"],
    )
    t = case("Clean link", SR, size=128, mss=1)
    check("128 packet boundary", t.result == t.data and t.n == 128, t.n)
    for field, value in [
        ("dest", 0),
        ("source", 65536),
        ("size", 0),
        ("loss", 101),
        ("mss", 0),
        ("size", 10241),
    ]:
        try:
            case("Clean link", **{field: value})
        except ValueError as ex:
            check("Reject " + field + " " + str(value), True, str(ex))
        else:
            raise AssertionError(field)
    check(
        "Deterministic replay",
        case("Mixed faults").events == case("Mixed faults").events,
        "same seed",
    )
    for name in SCENARIOS:
        for p in (UDP, STOP, GBN, SR, TCP):
            t = case(name, p)
            ok = all((a["t"] <= b["t"] for a, b in zip(t.events, t.events[1:])))
            check(
                "Benchmark / " + name + " / " + p,
                ok
                and (p == UDP or t.stats["exact"])
                and t.stats["kbps"] == round(t.stats["correct_bytes"] * 8 / max(1, t.t), 2),
                t.stats["status"],
            )
    for p in (BIT, ACKONLY):
        first = case("Bit error", p)
        repeat = case("Damaged ACK", p)
        check(
            "Data corruption recovered / " + p,
            first.result == first.data and first.retries == 1,
            first.retries,
        )
        check(
            "Feedback corruption recovered / " + p,
            repeat.result == repeat.data and repeat.retries == 1,
            repeat.retries,
        )
        seq = [e["seq"] for e in trace(repeat, "Send")]
        check(
            "Alternating bit / " + p,
            seq == [0, 1] * 6 and trace(repeat, "Retry")[0]["seq"] == 0,
            seq,
        )
    tcp = case("Lost packet", TCP)
    windows = [e["rwnd"] for e in trace(tcp, "Old ACK") if e["t"] == 360]
    check("Repeated TCP ACK can update advertised window", windows == [7, 6], windows)
    rdt = case("Damaged ACK", NAK)
    count = sum("duplicate delivered" in e["detail"] for e in trace(rdt, "Deliver"))
    check("Only one duplicate label", count == 1, count)
    import projects

    for p in (STOP, GBN, SR, TCP):
        s = case("Clean link", p, delay=500, timeout=10)
        check(
            "Short timer drains queued traffic / " + p,
            s.stats["exact"] and s.stopped and s.t >= 1000,
            s.stats["time_ms"],
        )
    s = case("Clean link", STOP, delay=500, timeout=10, size=80)
    check("Retry cap allows late ACK", s.t == 1000 and s.tx == 25 and trace(s, "Retry limit"), s.t)
    s = case("Clean link", STOP, loss=100)
    check(
        "No false success after budget",
        s.tx == 25 and s.stats["status"] == "Stalled" and "limit" in s.stop_reason,
        s.stop_reason,
    )
    for p in (UDP, TCP):
        socks = Sockets(Config(protocol=p))
        check(
            p + " delivery by port",
            socks.deliver(51001, 8081, b"lab") == "Chat" and socks.mail["Chat"] == [b"lab"],
            "Chat received lab",
        )
        check(
            p + " changed source port",
            socks.deliver(56000, 8081, b"message") == ("Chat" if p == UDP else None),
            "source 56000",
        )
    cfg = Config(message="University networking lab", mss=4, seed=26, dest=8100)
    s = Simulation(cfg).run()
    saved = projects.snapshot(cfg, 7)
    new, index = projects.unpack(saved)
    check("Restore simulation", Simulation(new).run().events == s.events and index == 7, "event 8")
    for key, bad in [
        ("protocol", "Unknown"),
        ("fault", "bad"),
        ("mss", 0),
        ("message", 3),
        ("size", 12.3),
        ("loss", 101),
        ("source", False),
    ]:
        try:
            projects.unpack(dict(config=asdict(cfg) | {key: bad}))
        except ValueError:
            check("Invalid project " + key, True, "Rejected")
        else:
            raise AssertionError(key)
    compared = projects.five(cfg)
    for row, p in zip(compared, projects.COMPARE):
        r = Simulation(replace(cfg, protocol=p)).run()
        check(
            "My settings / " + p,
            row["segments"] == 7
            and row["seed"] == 26
            and all(row[k] == v for k, v in r.stats.items()),
            row["time_ms"],
        )
    ref = projects.reference(cfg, "Clean link")
    check(
        "Baseline uses identical bytes and ports",
        ref.data() == cfg.data() and ref.mss == 4 and ref.dest == 8100 and ref.fault == "None",
        len(ref.data()),
    )
    check(
        "Incomplete transfer is not a winner",
        "No confirmed" in projects.explain(projects.five(replace(cfg, loss=100))),
        "no confirmed transfer",
    )
    for p in PROTOCOLS:
        s = case("Mixed faults", p, size=240, mss=20)
        check(
            "Valid replay positions / " + p,
            all(e["i"] < s.n and e["i"] >= -1 and e["delivered"] <= s.n for e in s.events),
            len(s.events),
        )

    for p in (SR, GBN, STOP, TCP):
        t = case("Lost packet", p)
        check(
            "Delivery advances expected / " + p,
            all(e["expected"] == e["i"] + 1 for e in trace(t, "Deliver")),
            "receiver ready for next packet",
        )
    t = case("Bit error", STOP)
    check(
        "Wrong ACK waits for RDT 3.0 timer",
        trace(t, "Retry")[0]["t"] == 205 and trace(t, "Timeout")[0]["t"] == 205,
        205,
    )
    t = case("Bit error", TCP)
    idx = next(j for j, e in enumerate(t.events) if e["kind"] == "Corrupt")
    check(
        "TCP rejects damaged segment without ACK",
        t.events[idx + 1]["kind"] == "Discard"
        and not any(
            e["kind"] == "ACK" and e["i"] == 1 and e["t"] == t.events[idx]["t"] for e in t.events
        ),
        "silent discard",
    )
    t = case("Damaged ACK", TCP)
    check(
        "TCP detects corrupted ACK bytes",
        trace(t, "ACK error")[0]["residual"] != "0x0000",
        trace(t, "ACK error")[0]["residual"],
    )
    check(
        "Valid feedback checksum",
        all(e["residual"] == "0x0000" for e in trace(t, "Confirm")),
        "verified on receipt",
    )
    t = case("Clean link", SR, size=1, delay=40, timeout=25)
    check(
        "Arriving attempt remains identifiable",
        trace(t, "Deliver")[0]["attempt"] == 1 and trace(t, "Deliver")[0]["t"] == 40,
        40,
    )
    t = case("Lost packet", SR, delay=40, timeout=25)
    release = next(e for e in trace(t, "Deliver") if e["i"] == 3)
    check(
        "First buffered attempt survives release",
        release["attempt"] == 1 and release["t"] == 65,
        release["t"],
    )
    check(
        "Comparison avoids inferred buffering",
        "keeps later" not in projects.explain(projects.five(Config(rwnd=1))),
        "window one",
    )
    with open(out / "test-results.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(("Test", "Result", "Observation"))
        w.writerows(rows)
    assert len(rows) > 130 and all(r[1] == "PASS" for r in rows)
    return len(rows)


if __name__ == "__main__":
    print(run_checks("checks"), "passed")
