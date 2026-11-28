import argparse
import json
import statistics
from collections import defaultdict

import fuzzer

import jpamb


def read_rows(path: str) -> list[dict]:
    with open(path) as lines:
        return [json.loads(line) for line in lines]


# fuzzer-results pairs the seeds and fuzzer-jvm-check builds the upper bound of one
# split and one domain, so a file that mixes them would give wrong numbers.
def split_and_domain(rows) -> tuple[str, str]:
    kinds = {(row["split"], row["domain"]) for row in rows}
    if len(kinds) != 1:
        raise ValueError(f"Expected one split and domain, got {sorted(kinds)}")
    return kinds.pop()


# The median, or "-" when there are no values.
def median(values):
    values = list(values)
    return statistics.median(values) if values else "-"


def expected_outcomes() -> dict[str, set[str]]:
    suite, eff = jpamb.setup()
    expected = defaultdict(set)
    for case in suite.cases(eff=eff):
        expected[case.methodid.encode()].add(case.result)
    return expected


# Only range uses the upper bound, so only its seconds include the analysis.
def cpu_seconds(rows, version) -> list[float]:
    if version == fuzzer.Version.RANGE:
        return [row["cpu_seconds"] + row["analysis_seconds"] for row in rows]
    return [row["cpu_seconds"] for row in rows]


def main():
    parser = argparse.ArgumentParser(
        description="Summarize the JSON lines of fuzzer or fuzzer-with-upper-bound for"
        " each method, split, domain and version."
    )
    parser.add_argument(
        "rows",
        nargs="+",
        help="the JSON lines files of fuzzer or fuzzer-with-upper-bound",
    )
    args = parser.parse_args()
    rows = []
    for path in args.rows:
        rows += read_rows(path)
    expected = expected_outcomes()

    groups = defaultdict(list)
    crashes = defaultdict(int)
    for row in rows:
        if row["stop_reason"] == fuzzer.Stop.CRASH:
            crashes[(row["method"], row["error"])] += 1
        else:
            # fuzzer writes an empty domain and no upper bound, so its rows stay apart
            # from the rows of fuzzer-with-upper-bound.
            domain = row["domain"] or "-"
            key = (row["method"], row["split"], domain, row["version"])
            groups[key].append(row)
    for (method, error), count in sorted(crashes.items()):
        print(fuzzer.Stop.CRASH, method, count, "rows", error)

    print(
        "method split domain version seeds runs seconds stops missed upper_bound"
        " outside"
    )
    for (method, split, domain, version), seed_rows in sorted(groups.items()):
        stops = defaultdict(int)
        missed = defaultdict(int)
        for row in seed_rows:
            stops[row["stop_reason"]] += 1
            # A run that hit the step limit may have reached the outcome later.
            hit_step_limit = "*" in row["outcomes"]
            for outcome in expected[method] - set(row["outcomes"]):
                label = f"{outcome} (with *)" if hit_step_limit else outcome
                missed[label] += 1
        seconds = cpu_seconds(seed_rows, version)
        upper_bound = "-"
        upper_bound_size = seed_rows[0]["upper_bound_size"]
        if upper_bound_size is not None:
            covered = [
                row["upper_bound_size"] - row["upper_bound_not_covered"]
                for row in seed_rows
            ]
            upper_bound = f"{median(covered)}/{upper_bound_size}"
        outside = sum(len(row["outside_upper_bound"]) for row in seed_rows)
        print(
            method,
            split,
            domain,
            version,
            len(seed_rows),
            median(row["runs"] for row in seed_rows),
            round(median(seconds), 3),
            dict(stops),
            dict(missed),
            upper_bound,
            outside,
        )
