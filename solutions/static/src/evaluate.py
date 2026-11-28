import argparse
import contextlib
import datetime
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from unbounded import DEFAULT_DOMAIN, DOMAINS

SPLITS = ("three-ranges", "boundary-ranges")
RUNS = "runs.jsonl"
EXTENSION = "extension.jsonl"
SUMMARY = "summary.txt"
JVM = "jvm.txt"
TIMES = "times.txt"


# An evaluation's folder is named after the day it started and the commit it ran on,
# as results/2026-11-28-2ae1482.
def evaluation_folder(day: datetime.date, commit: str) -> Path:
    return Path("results") / f"{day:%Y-%m-%d}-{commit}"


def split_folder(folder: Path, split: str, domain: str) -> Path:
    return folder / split / domain


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=True
    ).stdout.strip()


# The commands are run from the same environment as this one, also when it is not
# activated.
def command(name: str) -> str:
    path = shutil.which(name, path=str(Path(sys.executable).parent))
    if path is None:
        raise SystemExit(f"{name} is not installed next to {sys.executable}")
    return path


# The steps of one split, in order. A step writes its file itself or prints it, and
# everything else it prints goes to its log. The minutes of each step go to the
# times file.
def evaluate_split(folder: Path, split: str, domain: str, seeds: int):
    out = split_folder(folder, split, domain)
    options = ["--all", "--seeds", str(seeds), "--split", split, "--domain", domain]
    steps = [
        ("fuzzer-with-upper-bound", [*options, "--out", out / RUNS], None),
        ("fuzzer-extension", [*options, "--out", out / EXTENSION], None),
        ("fuzzer-results", [out / RUNS, out / EXTENSION], out / SUMMARY),
        ("fuzzer-jvm-check", [out / RUNS], out / JVM),
    ]
    for name, args, printed in steps:
        start = time.monotonic()
        with (
            open(out / f"{name}.log", "w") as log,
            open(printed, "w") if printed else contextlib.nullcontext(log) as output,
        ):
            subprocess.run(
                [command(name), *map(str, args)], stdout=output, stderr=log, check=True
            )
        with open(out / TIMES, "a") as times:
            print(name, round((time.monotonic() - start) / 60), "min", file=times)


def main():
    parser = argparse.ArgumentParser(
        description="Run fuzzer-with-upper-bound, fuzzer-extension, fuzzer-results and"
        " fuzzer-jvm-check on both splits, and write their files to"
        " results/<date>-<commit>. It needs the agent, and refuses to start while a"
        " tracked file outside results/ has changes that are not committed."
    )
    parser.add_argument(
        "--domain",
        choices=tuple(DOMAINS),
        default=DEFAULT_DOMAIN,
        help="the abstract domain the analysis combines with the intervals",
    )
    parser.add_argument(
        "--seeds", type=int, default=10, help="how many seeds each version runs"
    )
    args = parser.parse_args()

    # The folder is named after the commit, so we can see in the Git history which code
    # the results came from. A tracked file with uncommitted changes would break that.
    if git("status", "--porcelain", "--untracked-files=no", "--", ".", ":!results"):
        raise SystemExit("commit or remove the changes first")
    commit = git("rev-parse", "--short", "HEAD")
    today = datetime.datetime.now().astimezone().date()
    folder = evaluation_folder(today, commit)
    # An earlier evaluation of the same split and domain is never overwritten.
    outs = [split_folder(folder, split, args.domain) for split in SPLITS]
    for out in outs:
        if out.exists():
            raise SystemExit(f"{out} exists already")
    for out in outs:
        out.mkdir(parents=True)

    # Both splits run at once. result() raises the error of a step that failed.
    with ThreadPoolExecutor(len(SPLITS)) as pool:
        splits = [
            pool.submit(evaluate_split, folder, split, args.domain, args.seeds)
            for split in SPLITS
        ]
        for split in splits:
            split.result()
    print(folder)
