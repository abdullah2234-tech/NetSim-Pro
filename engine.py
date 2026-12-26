"""NetSim Pro | deterministic transport-layer lab. All time values are virtual ms."""

import heapq
import random
import struct
from dataclasses import dataclass, replace

PROTOCOLS = (
    "UDP",
    "RDT 1.0",
    "RDT 2.0",
    "RDT 2.1",
    "RDT 2.2",
    "RDT 3.0",
    "Go-Back-N",
    "Selective Repeat",
    "TCP",
)
UDP, IDEAL, NAK, BIT, ACKONLY, STOP, GBN, SR, TCP = PROTOCOLS
HOST_A = "10.0.0.1"
HOST_B = "10.0.0.2"


@dataclass
class Config:
    protocol: str = SR
    size: int = 960
    mss: int = 80
    message: str = ""
    source: int = 51000
    dest: int = 8080
    window: int = 5
    rwnd: int = 8
    capacity: int = 16
    delay: int = 40
    timeout: int = 125
    loss: int = 0
    corrupt: int = 0
    ackloss: int = 0
    ackbad: int = 0
    fault: str = "Drop data"
    target: int = 3
    seed: int = 42

    def data(self):
        if self.message:
            return self.message.encode("utf-8")
        return bytes((65 + i % 26 for i in range(self.size)))

    def validate(self):
        for name, default in vars(Config()).items():
            if type(getattr(self, name)) is not type(default):
                raise ValueError("Unexpected type for " + name)
        if self.fault not in ("None", "Drop data", "Flip data", "Drop ACK", "Flip ACK"):
            raise ValueError("Unknown fault setting.")
        if len(self.message) > 32767 or any(ch in self.message for ch in ("\r", "\n", "\x00")):
            raise ValueError("Use a single line up to 32767 characters.")
        if self.protocol not in PROTOCOLS:
            raise ValueError("Choose a transport protocol.")
        for name, low, high in [
            ("size", 1, 65535),
            ("mss", 1, 1024),
            ("source", 1, 65535),
            ("dest", 1, 65535),
            ("window", 1, 16),
            ("rwnd", 1, 32),
            ("capacity", 1, 32),
            ("delay", 5, 500),
            ("timeout", 10, 3000),
            ("seed", 0, 99999),
            ("target", 1, 128),
        ] + [(n, 0, 100) for n in ("loss", "corrupt", "ackloss", "ackbad")]:
            if not low <= getattr(self, name) <= high:
                raise ValueError("%s must be between %d and %d." % (name, low, high))
        if len(self.data()) > self.mss * 128:
            raise ValueError("Maximum 128 segments. Increase the payload size per segment.")
        if self.fault != "None" and self.target > (len(self.data()) + self.mss - 1) // self.mss:
            raise ValueError("Choose an existing packet for the one-time fault, or select None.")


SCENARIOS = {
    "Clean link": {},
    "Lost packet": dict(fault="Drop data", target=3),
    "Bit error": dict(fault="Flip data", target=2),
    "Lost ACK": dict(fault="Drop ACK", target=1),
    "Damaged ACK": dict(fault="Flip ACK", target=1),
    "Slow receiver": dict(rwnd=2),
    "Busy link": dict(capacity=2),
    "Long delay": dict(delay=105, timeout=165),
    "Mixed faults": dict(loss=12, corrupt=8, ackloss=10, seed=73),
}


def preset(name, protocol=SR):
    return replace(Config(protocol=protocol, fault="None"), **SCENARIOS[name])


def checksum(data):
    """Internet checksum, including end-around carry and odd-byte padding."""
    if len(data) % 2:
        data += b"\x00"
    total = sum((x[0] for x in struct.iter_unpack("!H", data)))
    while total > 65535:
        total = (total & 65535) + (total >> 16)
    return ~total & 65535


def wire(c, data, seq=0, ack=0, flags=0, win=0, reverse=False):
    """Return the IPv4 pseudo-header + UDP or TCP header + body for inspection."""
    a, b = (2, 1) if reverse else (1, 2)
    src, dst = (c.dest, c.source) if reverse else (c.source, c.dest)
    if c.protocol == TCP:
        h = struct.pack("!HHIIBBHHH", src, dst, seq, ack, 80, flags, win, 0, 0)
        code, offset = (6, 16)
    else:
        h = struct.pack("!HHHH", src, dst, len(data) + 8, 0)
        code, offset = (17, 6)
    pseudo = struct.pack("!8BBBH", 10, 0, 0, a, 10, 0, 0, b, 0, code, len(h) + len(data))
    check = checksum(pseudo + h + data)
    if code == 17 and not check:
        check = 65535
    h = h[:offset] + struct.pack("!H", check) + h[offset + 2 :]
    return (pseudo + h + data, "0x%04X" % check)


class Sockets:
    """Two logical sender processes and two receiving sockets on the same hosts."""

    def __init__(self, c):
        self.tcp = c.protocol == TCP
        self.src, self.dst = (c.source, c.dest)
        self.other = c.dest % 65535 + 1
        self.clients = {"Transfer": self.src, "Chat": self.src % 65535 + 1}
        self.routes = {
            self.key(self.src, self.dst): "Inbox",
            self.key(self.clients["Chat"], self.other): "Chat",
        }
        self.mail = {"Inbox": [], "Chat": []}

    def key(self, s, d):
        return (HOST_A, s, HOST_B, d) if self.tcp else (HOST_B, d)

    def deliver(self, src, dst, payload):
        app = self.routes.get(self.key(src, dst))
        if app:
            self.mail[app].append(payload)
        return app


class Simulation:
    """A fresh simulation owns its event queue, timers and receiver state."""

    def __init__(self, c):
        c.validate()
        self.c = replace(c)
        self.p = c.protocol
        self.tcp = self.p == TCP
        self.pipelined = self.p in (GBN, SR, TCP)
        self.timed = self.p in (STOP, GBN, SR, TCP)
        self.data = c.data()
        self.parts = [self.data[i : i + c.mss] for i in range(0, len(self.data), c.mss)]
        self.n = len(self.parts)
        self.sock = Sockets(c)
        self.events, self.queue = ([], [])
        self.t = self.order = self.base = self.next = self.expected = 0
        self.tx = self.retries = self.lost = self.bad = self.lostack = self.ackerrors = 0
        self.inflight = self.ticket = self.duplicates = 0
        self.acknowledged = set()
        self.buffer, self.received = ({}, {})
        self.attempts = [0] * self.n
        self.cwnd, self.threshold = (1.0, 16)
        self.advertised = c.rwnd
        self.stop_reason = ""
        self.fault_used = False
        self.peak = 0
        self.stopped = False

    def limit(self):
        if self.tcp:
            return min(int(self.cwnd), self.advertised)
        if self.p == SR:
            return min(self.c.window, self.c.rwnd)
        return self.c.window if self.p == GBN else 1

    def log(self, kind, detail, i=-1, way="", **fields):
        self.events.append(
            dict(
                t=self.t,
                kind=kind,
                detail=detail,
                i=i,
                way=way,
                base=self.base,
                next=self.next,
                expected=self.expected,
                buf=sorted(self.buffer),
                acked=sorted(k for k in self.acknowledged if k >= self.base),
                limit=self.limit(),
                rwnd=self.advertised,
                cwnd=round(self.cwnd, 2),
                delivered=len(self.received),
                tx=self.tx,
                retries=self.retries,
                lost=self.lost,
                good=sum(len(x) for j, x in self.received.items() if x == self.parts[j]),
                **fields,
            )
        )

    def schedule(self, delay, fn, *args):
        self.order += 1
        heapq.heappush(self.queue, (self.t + delay, self.order, fn, args))

    def fault(self, what, i):
        if not self.fault_used and i + 1 == self.c.target and what == self.c.fault:
            self.fault_used = True
            return True
        return False

    def chance(self, rate, i, attempt, stream):
        # Same first-attempt sample per packet in each protocol comparison.
        if not rate:
            return False
        return (
            random.Random(self.c.seed * 10000000 + i * 10000 + attempt * 10 + stream).randrange(100)
            < rate
        )

    def seq(self, i):
        if self.tcp:
            return 1001 + min(i * self.c.mss, len(self.data))
        if self.p in (BIT, ACKONLY, STOP):
            return i % 2
        if self.p in (NAK, UDP, IDEAL):
            return "-"
        return i

    def start_timer(self, i):
        if self.p == SR:
            token = self.attempts[i]
        else:
            self.ticket += 1
            token = self.ticket
        self.schedule(self.c.timeout, self.expire, i, token)

    def fill(self):
        while self.next < self.n and self.next < self.base + self.limit():
            i = self.next
            self.next += 1
            self.send(i)
            if self.p == UDP:
                if self.next < self.n:
                    self.schedule(3, self.udp_next)
                else:
                    self.base = self.next
                return
            if self.p == IDEAL:
                if self.next < self.n:
                    self.schedule(3, self.udp_next)
                else:
                    self.base = self.next
                return

    def udp_next(self):
        self.base = self.next
        self.fill()

    def send(self, i):
        c = self.c
        # A short timer must not cancel arrivals already scheduled on the channel.
        if self.attempts[i] >= 25:
            if self.attempts[i] == 25:
                self.attempts[i] += 1
                self.log("Retry limit", "Waiting for packets already on the link.", i)
            return
        self.tx += 1
        self.attempts[i] += 1
        a = self.attempts[i]
        if a > 1:
            self.retries += 1
        self.peak = max(self.peak, self.next - self.base)
        payload = self.parts[i]
        seq = self.seq(i)
        if self.tcp or self.p == UDP:
            raw, check = wire(
                c, payload, seq if self.tcp else 0, 7001 if self.tcp else 0, 24, 32768
            )
        else:
            raw = (bytes([seq]) if type(seq) is int else b"") + payload
            check = "-" if self.p == IDEAL else "0x%04X" % checksum(raw)
        timer = self.timed and (self.p == SR or i == self.base)
        info = dict(
            seq=seq,
            check=check,
            length=len(payload),
            attempt=a,
            timer=self.t + c.timeout if timer else None,
        )
        if self.tcp:
            info.update(flags="PSH ACK", ack=7001, win=32768)
        self.log(
            "Retry" if a > 1 else "Send",
            "%d B from port %d to %d%s"
            % (
                len(payload),
                c.source,
                c.dest,
                "  /  timer to %d ms" % (self.t + c.timeout) if timer else "",
            ),
            i,
            "out",
            **info,
        )
        if timer:
            self.start_timer(i)
        busy = self.inflight >= c.capacity
        if busy or self.fault("Drop data", i) or self.chance(c.loss, i, a, 1):
            self.lost += 1
            self.log(
                "Loss",
                "Link full. Segment dropped." if busy else "Data lost in transit.",
                i,
                "drop",
                **info,
            )
            return
        self.inflight += 1
        damage = self.fault("Flip data", i) or self.chance(c.corrupt, i, a, 2)
        self.schedule(c.delay, self.arrive, i, a, raw, check, damage)

    def arrive(self, i, a, raw, check, damage):
        self.inflight -= 1
        if damage:
            raw = raw[:-1] + bytes([raw[-1] ^ 1])
        payload = raw[-len(self.parts[i]) :]
        detected = (
            checksum(raw) != 0
            if self.tcp or self.p == UDP
            else self.p != IDEAL and "0x%04X" % checksum(raw) != check
        )
        if damage:
            self.bad += 1
            self.log(
                "Corrupt",
                "Last payload bit flipped. "
                + ("Checksum failed." if detected else "No check in RDT 1.0."),
                i,
                "drop",
                attempt=a,
                length=len(payload),
                seq=self.seq(i),
                check=check,
                residual="0x%04X" % checksum(raw),
            )
        if self.p in (UDP, IDEAL):
            if not detected:
                self.expected = i + 1
                self.give(i, payload, a, check)
            return
        if detected:
            if self.p in (BIT, NAK):
                self.feedback(i, a, i, True)
            elif self.p in (ACKONLY, STOP, GBN):
                self.feedback(i, a, self.expected - 1)
            elif self.tcp:
                self.log(
                    "Discard",
                    "TCP checksum failed. Discard without feedback.",
                    i,
                    attempt=a,
                    check=check,
                )
            else:
                self.log("Discard", "No ACK for a damaged SR segment.", i, attempt=a, check=check)
            return
        if self.p == NAK:
            self.expected = i + 1
            self.give(i, payload, a, check)
            self.feedback(i, a, i)
            return
        if i < self.expected or i in self.buffer:
            self.log(
                "Duplicate",
                "Already accepted. Suppress repeated delivery.",
                i,
                attempt=a,
                check=check,
            )
        elif i == self.expected:
            self.expected += 1
            self.give(i, payload, a, check)
            while self.expected in self.buffer:
                ready = self.expected
                self.expected += 1
                self.give(ready, *self.buffer.pop(ready))
        elif self.p in (SR, TCP) and i < self.expected + (
            self.c.rwnd if self.tcp else self.limit()
        ):
            self.buffer[i] = (payload, a, check)
            self.log(
                "Buffer",
                "Out of order. Hold until packet %d arrives." % (self.expected + 1),
                i,
                seq=self.seq(i),
                length=len(payload),
                attempt=a,
                check=check,
            )
        else:
            self.log(
                "Discard",
                "Expected packet %d. No room for this sequence." % (self.expected + 1),
                i,
                attempt=a,
                check=check,
            )
            if self.p == SR:
                return
        self.feedback(i, a, i if self.p == SR else self.expected - 1)

    def give(self, i, payload, attempt, check):
        duplicate = i in self.received
        if duplicate:
            self.duplicates += 1
        self.received[i] = payload
        app = self.sock.deliver(self.c.source, self.c.dest, payload)
        self.log(
            "Deliver",
            "%s accepted %d B%s"
            % (app, len(payload), " (duplicate delivered)" if self.p == NAK and duplicate else ""),
            i,
            "in",
            seq=self.seq(i),
            length=len(payload),
            attempt=attempt,
            check=check,
        )

    def feedback(self, i, a, k, nak=False):
        c = self.c
        ack = self.seq(k + 1) if self.tcp else self.seq(k)
        room = c.rwnd - len(self.buffer)
        raw = None
        fields = dict(ack=ack)
        if self.tcp:
            raw, check = wire(c, b"", 7001, ack, 16, room * c.mss, True)
            fields.update(seq=7001, flags="ACK", win=room * c.mss, check=check)
        label = "NAK" if nak else "ACK"
        value = label + (" " + str(ack) if ack != "-" else "")
        self.log(label, value + " sent to source port " + str(c.source), i, "back", **fields)
        if self.fault("Drop ACK", i) or self.chance(c.ackloss, i, a, 3):
            self.lostack += 1
            self.log("ACK loss", value + " lost in transit.", i, "drop", **fields)
            return
        bad = self.fault("Flip ACK", i) or self.chance(c.ackbad, i, a, 4)
        if raw and bad:
            raw = raw[:-1] + bytes([raw[-1] ^ 1])
        self.schedule(c.delay, self.on_feedback, i, k, nak, bad, room, fields, raw)

    def on_feedback(self, i, k, nak, bad, room, fields, raw):
        if raw:
            residual = checksum(raw)
            fields = fields | {"residual": "0x%04X" % residual}
            bad = residual != 0
        if bad:
            self.ackerrors += 1
            self.log("ACK error", "Feedback checksum failed.", i, "drop", **fields)
            if not self.timed and i == self.base:
                self.send(i)
            return
        if nak:
            self.log("NAK in", "Receiver requested a retry.", i)
            if i == self.base:
                self.send(i)
            return
        if k < self.base or k in self.acknowledged:
            if self.tcp and k == self.base - 1:
                self.advertised = room
            self.log("Old ACK", "Repeated ACK. The window base stays in place.", i, **fields)
            if self.p == ACKONLY and i == self.base:
                self.send(i)
            return
        if self.p == SR:
            self.acknowledged.add(k)
            while self.base in self.acknowledged:
                self.base += 1
        else:
            self.base = k + 1
            self.ticket += 1
            if self.tcp:
                self.advertised = room
                self.cwnd = min(
                    32, self.cwnd + (1 if self.cwnd < self.threshold else 1 / self.cwnd)
                )
        self.log(
            "Confirm",
            "Sender confirmed " + ("through " if self.p != SR else "") + "packet %d." % (k + 1),
            i,
            **fields,
        )
        if self.base >= self.n:
            self.stopped = True
            return
        if self.timed and self.p != SR and self.base < self.next:
            self.start_timer(self.base)
            self.log(
                "Timer",
                "Oldest outstanding packet. Timer to %d ms." % (self.t + self.c.timeout),
                self.base,
                timer=self.t + self.c.timeout,
            )
        self.fill()

    def expire(self, i, token):
        if self.p == SR:
            if i in self.acknowledged or token != self.attempts[i]:
                return
        elif i != self.base or token != self.ticket:
            return
        if self.tcp:
            self.threshold = max(2, (self.next - self.base) // 2)
            self.cwnd = 1.0
        self.log(
            "Timeout",
            "Resend outstanding window."
            if self.p == GBN
            else ("Reset cwnd to 1. Retry oldest." if self.tcp else "Retry this packet."),
            i,
        )
        for j in range(i, self.next if self.p == GBN else i + 1):
            self.send(j)

    def control(self, flags, seq, ack, reverse, detail):
        bits = sum(({"SYN": 2, "FIN": 1, "ACK": 16}[f] for f in flags.split()))
        win = self.c.rwnd * self.c.mss if reverse else 32768
        check = wire(self.c, b"", seq, ack, bits, win, reverse)[1]
        self.log(
            flags,
            detail,
            way="back" if reverse else "out",
            seq=seq,
            ack=ack,
            flags=flags,
            win=win,
            check=check,
            length=0,
        )
        self.t += self.c.delay

    def run(self):
        c = self.c
        self.log("Segment", "%d bytes split into %d segments." % (len(self.data), self.n))
        self.log("Mux", "Transfer uses %d. Chat uses %d." % (c.source, self.sock.clients["Chat"]))
        self.sock.deliver(self.sock.clients["Chat"], self.sock.other, b"hi")
        self.log(
            "Demux",
            "Separate Chat probe reached port %d. Transfer uses %d." % (self.sock.other, c.dest),
        )
        if self.tcp:
            self.control("SYN", 1000, 0, False, "Request a connection.")
            self.control("SYN ACK", 7000, 1001, True, "Peer accepts the connection.")
            self.control("ACK", 1001, 7001, False, "Handshake complete on arrival.")
        self.fill()
        while self.queue and not self.stopped:
            if len(self.events) > 20000:
                self.stop_reason = "Event limit reached."
                break
            self.t, _, fn, args = heapq.heappop(self.queue)
            fn(*args)
        if self.tcp and self.stopped:
            end = self.seq(self.n)
            self.control("FIN ACK", end, 7001, False, "Sender closes its stream.")
            self.control("ACK", 7001, end + 1, True, "Peer confirms FIN.")
            self.control("FIN ACK", 7001, end + 1, True, "Peer closes its stream.")
            self.control("ACK", end + 1, 7002, False, "Final acknowledgement.")
        if self.p in (UDP, IDEAL):
            self.result = b"".join((self.received[j] for j in sorted(self.received)))
        else:
            self.result = b"".join(self.sock.mail["Inbox"])
        if not self.stopped and self.p not in (UDP, IDEAL) and not self.stop_reason:
            self.stop_reason = (
                "Retry limit reached without confirmation."
                if max(self.attempts) > 25
                else "No feedback and no timer. Sender stalled."
            )
        status = (
            "Stalled"
            if self.stop_reason
            else "Complete"
            if self.result == self.data
            else "Duplicate"
            if self.duplicates
            else "Damaged"
            if len(self.received) == self.n
            else "Partial"
        )
        self.log(
            status,
            self.stop_reason
            or (
                "Reassembled bytes match the input."
                if self.result == self.data
                else "Received bytes differ from the input."
            ),
        )
        good = self.events[-1]["good"]
        self.stats = dict(
            protocol=self.p,
            status=status,
            segments=self.n,
            delivered=len(self.received),
            correct_bytes=good,
            data_attempts=self.tx,
            retries=self.retries,
            losses=self.lost,
            loss_pct=round(100 * self.lost / max(1, self.tx), 2),
            damaged=self.bad,
            ack_lost=self.lostack,
            ack_damaged=self.ackerrors,
            time_ms=self.t,
            kbps=round(8 * good / max(1, self.t), 2),
            peak_window=self.peak,
            exact=self.result == self.data,
        )
        return self


def comparison():
    return [
        Simulation(preset(name, p)).run().stats | {"scenario": name}
        for name in SCENARIOS
        for p in (UDP, STOP, GBN, SR, TCP)
    ]
