"""Independent seeded simulation sweep. Run python stress.py to repeat it."""

import csv
import random
import sys
from pathlib import Path

from engine import PROTOCOLS, Config, Simulation


def run(output):
    rng = random.Random(872)
    rows = []
    for j in range(360):
        c = Config(
            protocol=PROTOCOLS[j % 9],
            size=rng.randint(1, 320),
            mss=rng.randint(4, 48),
            delay=rng.randint(5, 500),
            window=rng.randint(1, 16),
            rwnd=rng.randint(1, 32),
            capacity=rng.randint(1, 32),
            timeout=rng.randint(10, 1400),
            seed=j,
            loss=rng.randint(0, 25),
            corrupt=rng.randint(0, 15),
            ackloss=rng.randint(0, 30),
            ackbad=rng.randint(0, 10),
            fault="None",
        )
        sim = Simulation(c).run()
        assert 0 <= sim.stats["delivered"] <= sim.n
        assert all(a["t"] <= b["t"] for a, b in zip(sim.events, sim.events[1:]))
        if sim.stats["status"] == "Complete":
            assert sim.result == sim.data
        if sim.tcp:
            assert all(1 <= e["limit"] <= e["rwnd"] for e in sim.events)
        rows.append(vars(c) | sim.stats | dict(invariants="PASS"))
    with Path(output).open("w", newline="", encoding="utf-8-sig") as out:
        log = csv.DictWriter(out, fieldnames=list(rows[0]))
        log.writeheader()
        log.writerows(rows)
    print(len(rows), "stress runs passed")


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "stress.csv")
