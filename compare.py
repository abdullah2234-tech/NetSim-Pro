"""Compare five protocols in a terminal, with no Qt or display dependency."""

import argparse
import json
from pathlib import Path

import projects
from engine import SCENARIOS, preset


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--scenario", choices=SCENARIOS, default="Lost packet")
    group.add_argument("--project", type=Path, help="Use settings from a saved NetSim project")
    parser.add_argument("--json", action="store_true", help="Write machine-readable results")
    args = parser.parse_args()
    try:
        if args.project:
            config, _ = projects.unpack(projects.read(args.project))
        else:
            config = preset(args.scenario)
        rows = projects.five(config)
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        parser.error(str(exc))

    for row in rows:
        row["scenario"] = "Saved project" if args.project else args.scenario
    if args.json:
        print(json.dumps(rows, indent=2))
        return
    print(f"{rows[0]['scenario']} | {len(config.data())} bytes | seed {config.seed}")
    print(f"{'Protocol':<18} {'Status':<11} {'Received':>9} {'Retries':>9} {'Time (ms)':>11}")
    for row in rows:
        received = f"{row['delivered']}/{row['segments']}"
        print(
            f"{row['protocol']:<18} {row['status']:<11} {received:>9} "
            f"{row['retries']:>9} {row['time_ms']:>11}"
        )


if __name__ == "__main__":
    main()
