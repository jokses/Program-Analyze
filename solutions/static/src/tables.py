import re
import statistics
from dataclasses import dataclass
from pathlib import Path

import estimates
import extension
import fuzzer
import results
from evaluate import SPLITS

# The paper's tables, as LaTeX for \input. Every cell comes from the same estimates
# as the summaries and the figures, so no number is typed by hand.

VERSIONS = (fuzzer.Version.RANGE, fuzzer.Version.INSTRUCTION, fuzzer.Version.RANDOM)
ROW_END = r" \\"

# The methods we added that have a failing input.
OWN_METHODS = (
    "Loops.decrementLoop",
    "Loops.multiplicationLoop",
    "Loops.nestedLoop",
    "Arrays.arrayIndexValue",
    "Arrays.arrayLoop",
    "Arrays.arraySumIsLargeInt",
    "MagicConstants.loopAndEquality",
    "MagicConstants.narrowEquality",
    "MagicConstants.rangeCondition",
)


def ratio_cell(estimate: estimates.Estimate) -> str:
    mean, low, high = 10**estimate.mean, 10**estimate.low, 10**estimate.high
    return f"{mean:.3g}x [{low:.3g}, {high:.3g}]"


def difference_cell(estimate: estimates.Estimate) -> str:
    return f"{estimate.mean:.1f} [{estimate.low:.1f}, {estimate.high:.1f}]"


# A zero count gets the highest rate still consistent with it.
def count_cell(count: int, total: int) -> str:
    if count:
        return f"{count:,} of {total:,}"
    limit = 100 * estimates.zero_upper_limit(total)
    return rf"0 of {total:,} ($\le$ {limit:.1f}\%)"


# The numbers of a fuzzer-jvm-check summary.
@dataclass(frozen=True)
class JvmNumbers:
    same: int
    different: int
    # The ranges the agent saw, once per method, and those outside the upper bound.
    seen: int
    outside: int
    # The ranges range covered, once per seed, at the instructions the agent
    # records, and those its kept inputs reach on the JVM.
    covered: int
    reached: int


def jvm_numbers(path: Path) -> JvmNumbers:
    text = path.read_text()
    outcomes = re.search(r"same outcome (\d+) .* different (\d+)", text)
    ranges = re.search(
        r"ranges seen on the JVM (\d+) \| outside the upper bound (\d+)", text
    )
    covered = re.search(
        rf"^{fuzzer.Version.RANGE} covered ranges the agent sees, once per seed, (\d+)"
        r" \| reached on the JVM by the kept inputs (\d+)",
        text,
        re.MULTILINE,
    )
    numbers = [*outcomes.groups(), *ranges.groups(), *covered.groups()]
    return JvmNumbers(*map(int, numbers))


# How many of the ranges the range version leaves uncovered on divisionLoop going
# backwards reached.
def division_loop_backwards(targets) -> tuple[int, int]:
    uncovered = results.division_loop_targets(targets)
    reached = extension.reached_runs(uncovered, "backwards")
    return len(reached), len(uncovered)


def more_same_fewer(comparisons) -> str:
    differences = [
        statistics.fmean(comparison.second) - statistics.fmean(comparison.first)
        for comparison in comparisons
    ]
    more = sum(difference > 0 for difference in differences)
    same = sum(difference == 0 for difference in differences)
    return f"{more} / {same} / {len(differences) - more - same}"


# The rows of the claims table for one split, as (what, cell). split_run holds one
# split's groups, methods, claims, the extension's uncovered ranges and the JVM
# numbers.
def claims_rows(split_run: dict, expected) -> list[tuple[str, str]]:
    groups = split_run["groups"]
    methods = split_run["methods"]
    outside = {
        method
        for (method, _), rows in groups.items()
        if any(row["outside_upper_bound"] for row in rows)
    }
    range_rows = results.rows_of(groups, fuzzer.Version.RANGE)
    on_upper_bound = [
        row for row in range_rows if row["stop_reason"] == fuzzer.Stop.UPPER_BOUND
    ]
    missed = [row for row in on_upper_bound if results.misses_an_outcome(row, expected)]
    stopped_methods = {row["method"] for row in on_upper_bound}
    missed_methods = {row["method"] for row in missed}
    claims = split_run["claims"]
    full, full_comparisons = claims.full, claims.full_per_method
    full_methods = [item.method for item in full_comparisons]
    only_range, only_others = results.ranges_only_one_side(groups, full_methods)
    every = results.every_seed_full_methods(groups, full_methods)
    every_only_range, _ = results.ranges_only_one_side(groups, every)
    runs, runs_comparisons = claims.unreachable, claims.unreachable_per_method
    earlier, later = results.holm_counts(runs_comparisons)
    analysis = sum(row["analysis_seconds"] for row in range_rows)
    total = sum(row["analysis_seconds"] + row["cpu_seconds"] for row in range_rows)
    backwards, uncovered = division_loop_backwards(split_run["extension"])
    jvm = split_run["jvm"]
    cost = claims.cost
    return [
        (
            "Methods with a covered range outside the upper bound",
            count_cell(len(outside), len(methods)),
        ),
        (
            "Methods with a stop on the upper bound that missed an outcome",
            count_cell(len(missed_methods), len(stopped_methods)),
        ),
        (r"\quad the same, in seeds", count_cell(len(missed), len(on_upper_bound))),
        (
            "Full coverage: more ranges per seed, range $-$ instruction",
            difference_cell(full),
        ),
        (
            r"\quad methods with more / as many / fewer",
            more_same_fewer(full_comparisons),
        ),
        (
            r"\quad methods where range reaches ranges the others never reach",
            f"{only_range} of {len(full_methods)}",
        ),
        (
            r"\quad the same, with every instruction seed at full coverage",
            f"{every_only_range} of {len(every)}",
        ),
        (
            r"\quad methods where the others reach ranges range never reaches",
            f"{only_others} of {len(full_methods)}",
        ),
        (
            r"\texttt{divisionLoop}: uncovered ranges reached by going backwards",
            f"{backwards} of {uncovered}",
        ),
        (
            "Share of the range version's CPU time in the analysis",
            rf"{100 * analysis / total:.1f}\%",
        ),
        ("Unreachable code: runs of instruction / runs of range", ratio_cell(runs)),
        (
            r"\quad methods where range is earlier / later (Holm)",
            f"{earlier} / {later} of {len(runs_comparisons)}",
        ),
        ("Cost: runs of range / runs of instruction, all methods", ratio_cell(cost)),
        (
            "JVM: kept inputs with another outcome",
            count_cell(jvm.different, jvm.same + jvm.different),
        ),
        ("JVM: ranges outside the upper bound", count_cell(jvm.outside, jvm.seen)),
        (
            "JVM: ranges range covered that its kept inputs reach",
            f"{jvm.reached:,} of {jvm.covered:,}",
        ),
    ]


def claims_table(run: dict, expected, path: Path):
    rows_by_split = {split: claims_rows(run[split], expected) for split in SPLITS}
    # The first column wraps, so the table keeps to the width of the text.
    lines = [
        r"\begin{tabular}{@{}p{0.46\linewidth}ll@{}}",
        r"\toprule",
        "Claim & " + " & ".join(rf"\texttt{{{split}}}" for split in SPLITS) + ROW_END,
        r"\midrule",
    ]
    first, second = (rows_by_split[split] for split in SPLITS)
    for (what, cell), (_, other) in zip(first, second):
        lines.append(f"{what} & {cell} & {other}" + ROW_END)
    lines += [r"\bottomrule", r"\end{tabular}"]
    path.write_text("\n".join(lines) + "\n")


# For each method we added with a failing input: in how many seeds each version finds
# the failing input, per split.
def own_methods_table(run: dict, path: Path):
    body = []
    seed_counts = set()
    for name in OWN_METHODS:
        cells = []
        for split in SPLITS:
            groups = run[split]["groups"]
            method = next(
                key for key, _ in groups if key.startswith(f"jpamb.cases.{name}:")
            )
            for version in VERSIONS:
                rows = groups[(method, version)]
                seed_counts.add(len(rows))
                found = sum("assertion error" in row["outcomes"] for row in rows)
                cells.append(str(found))
        method_name = name.split(".")[1]
        body.append(rf"\texttt{{{method_name}}} & " + " & ".join(cells) + ROW_END)
    # One seed count for every cell, so the header can say it once.
    [seeds] = seed_counts
    header = " & ".join(rf"\texttt{{{version}}}" for version in VERSIONS)
    columns = "@{}l" + "r" * len(SPLITS) * len(VERSIONS) + "@{}"
    width = len(VERSIONS)
    splits = " & ".join(
        rf"\multicolumn{{{width}}}{{c}}{{\texttt{{{split}}}, of {seeds} seeds}}"
        for split in SPLITS
    )
    lines = [
        rf"\begin{{tabular}}{{{columns}}}",
        r"\toprule",
        f" & {splits}" + ROW_END,
        f"Method & {header} & {header}" + ROW_END,
        r"\midrule",
        *body,
        r"\bottomrule",
        r"\end{tabular}",
    ]
    path.write_text("\n".join(lines) + "\n")


# Every test of the evaluation with its p before and after Holm's correction, the
# two splits side by side, in the groups that results.Claims corrects together. A
# split where a method is not part of the claim has no test for it. The table is
# long, so it goes in the appendix.
def tests_table(run: dict, path: Path):
    claims = {split: run[split]["claims"] for split in SPLITS}
    splits = " & ".join(
        rf"\multicolumn{{2}}{{c}}{{\texttt{{{split}}}}}" for split in SPLITS
    )
    lines = [
        r"\begin{tabular}{@{}p{0.55\linewidth}llll@{}}",
        r"\toprule",
        f" & {splits}" + ROW_END,
        r"Test & $p$ & Holm $p$ & $p$ & Holm $p$" + ROW_END,
    ]
    sections = [
        (
            "The claims over all their methods, Holm over these tests",
            {split: claims[split].tests for split in SPLITS},
            lambda test: test.name,
        ),
        (
            "Unreachable code, Mann--Whitney per method, Holm over the methods",
            {split: claims[split].unreachable_per_method for split in SPLITS},
            lambda comparison: rf"\texttt{{{short_method(comparison.method)}}}",
        ),
        (
            (
                "Full instruction coverage, Mann--Whitney per method, Holm over the"
                " methods"
            ),
            {split: claims[split].full_per_method for split in SPLITS},
            lambda comparison: rf"\texttt{{{short_method(comparison.method)}}}",
        ),
    ]
    for title, tests_by_split, name_of in sections:
        lines += [r"\midrule", rf"\multicolumn{{5}}{{@{{}}l}}{{\emph{{{title}}}}}"]
        lines[-1] += ROW_END
        lines += test_rows(tests_by_split, name_of)
    lines += [r"\bottomrule", r"\end{tabular}"]
    path.write_text("\n".join(lines) + "\n")


# One row per name, in the order of the first split and then the names only the
# second has. A split without the test gets a dash.
def test_rows(tests_by_split: dict, name_of) -> list[str]:
    by_name = {
        split: {name_of(test): test for test in tests}
        for split, tests in tests_by_split.items()
    }
    names = list(by_name[SPLITS[0]])
    names += [name for name in by_name[SPLITS[1]] if name not in names]
    rows = []
    for name in names:
        cells = []
        for split in SPLITS:
            test = by_name[split].get(name)
            cells += ["--", "--"] if test is None else p_cells(test)
        rows.append(f"{name} & " + " & ".join(cells) + ROW_END)
    return rows


def p_cells(test) -> list[str]:
    return [f"{test.p_value:.2g}", f"{test.holm_p:.2g}"]


# jpamb.cases.Simple.divideByN:(I)I is written Simple.divideByN, without the
# parentheses and colon of its descriptor.
def short_method(method: str) -> str:
    return method.removeprefix("jpamb.cases.").split(":")[0]
