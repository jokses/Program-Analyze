import argparse
import math
import statistics
from pathlib import Path

import checks
import estimates
import extension
import fuzzer
import matplotlib.pyplot as plt
import results
import tables
from evaluate import EXTENSION, JVM, RUNS, SPLITS, split_folder
from evaluation import upper_bound_of
from matplotlib.ticker import FuncFormatter, MaxNLocator
from unbounded import DEFAULT_DOMAIN

import jpamb
import jvm

RANDOM = fuzzer.Version.RANDOM
INSTRUCTION = fuzzer.Version.INSTRUCTION
RANGE = fuzzer.Version.RANGE
VERSIONS = (RANGE, INSTRUCTION, RANDOM)
# The width of the text in the ACM acmsmall format, in inches.
TEXT_WIDTH = 5.4

# The inks and colors of the data-viz reference palette, light mode. A figure draws
# the version it is about in blue and the others in gray, each with its own marker,
# so the versions also tell apart in grayscale print.
INK = "#0b0b0b"
SECONDARY = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"
BLUE = "#2a78d6"
AQUA = "#1baf7a"
LIGHT_GRAY = "#b5b4ad"
VERSION_STYLE = {
    RANGE: (BLUE, "o"),
    INSTRUCTION: (SECONDARY, "s"),
    RANDOM: (MUTED, "^"),
}
MARKER = {"markersize": 4.5, "markeredgecolor": "white", "markeredgewidth": 0.8}
LINE_STYLE = {RANGE: "-", INSTRUCTION: "-", RANDOM: (0, (3, 1.5))}

# The method of the coverage curves. On divisionLoop range covers more of the upper
# bound than the other versions, and its last range is one only the extension
# reaches.
CURVE_METHOD = "jpamb.cases.Dependent.divisionLoop:(I)V"
CURVE_SPLIT = "three-ranges"


def use_paper_style():
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Linux Libertine O", "Linux Libertine", "DejaVu Serif"],
            "font.size": 8,
            "axes.titlesize": 8,
            "axes.labelsize": 8,
            "xtick.labelsize": 7,
            "ytick.labelsize": 7,
            "legend.fontsize": 7.5,
            "text.color": INK,
            "axes.labelcolor": SECONDARY,
            "axes.edgecolor": AXIS,
            "axes.linewidth": 0.6,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "axes.axisbelow": True,
            "grid.color": GRID,
            "grid.linewidth": 0.5,
            "xtick.color": SECONDARY,
            "ytick.color": SECONDARY,
            "legend.frameon": False,
            "pdf.fonttype": 42,
        }
    )


# Every figure is saved at its own size, the width of the text, so all print with
# the same font size. No creation date in the PDF, so running the command twice
# gives the same file.
def save(figure, path: Path):
    figure.savefig(path, metadata={"CreationDate": None})
    plt.close(figure)


def text_width_figure(height: float, columns: int = 1, **options):
    return plt.subplots(
        1, columns, figsize=(TEXT_WIDTH, height), layout="constrained", **options
    )


def short(method: str) -> str:
    return method.split(":")[0].rsplit(".", 1)[1]


def version_legend(figure, lines=False):
    handles = []
    for version in VERSIONS:
        color, marker = VERSION_STYLE[version]
        style = LINE_STYLE[version] if lines else ""
        handles.append(
            plt.Line2D([], [], color=color, marker=marker, linestyle=style, **MARKER)
        )
    labels = list(VERSIONS)
    figure.legend(handles, labels, loc="outside upper center", ncol=len(labels))


# Runs on a log axis, written as plain numbers: 1, 10, 100, 1,000.
def plain_log_axis(axis):
    axis.set_xscale("log")
    axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))


# Names on an axis are read, so they take the secondary ink, not the muted one.
def readable_labels(labels):
    for label in labels:
        label.set_color(SECONDARY)


# coverage.pdf: on divisionLoop, the covered ranges after each run, per version,
# against the upper bound. Each line is the median over the seeds and ends at the
# marker, the median run where the seeds stop. A seed that stopped keeps its last
# value. The curves are fuzzed again with the seeds of the evaluation, and a seed
# gives the same runs each time, so they show the runs of runs.jsonl.
def coverage_figure(bc, domain: str, seeds: int, path: Path):
    figure, axis = text_width_figure(2.2)
    methodid = jvm.AbsMethodID.decode(CURVE_METHOD)
    upper_bound = frozenset(upper_bound_of(bc, methodid, CURVE_SPLIT, domain))
    # range last, on top, as the version the figure is about
    for version in (RANDOM, INSTRUCTION, RANGE):
        curves = [
            coverage_curve(bc, methodid, version, seed, upper_bound)
            for seed in range(seeds)
        ]
        draw_median_curve(axis, version, curves)
    # Dotted and black, so the upper bound does not read as the gray curve of
    # instruction.
    axis.axhline(len(upper_bound), color=INK, linewidth=0.7, linestyle=":")
    axis.annotate(
        f"upper bound ({len(upper_bound)})",
        (1, len(upper_bound)),
        xytext=(2, 3),
        textcoords="offset points",
        color=SECONDARY,
        fontsize=7,
    )
    plain_log_axis(axis)
    axis.set_xlim(1, None)
    axis.set_ylim(0, len(upper_bound) * 1.15)
    axis.yaxis.set_major_locator(MaxNLocator(integer=True))
    axis.set_title(short(CURVE_METHOD), loc="left")
    axis.set_xlabel("runs")
    axis.set_ylabel("covered ranges")
    version_legend(figure, lines=True)
    save(figure, path)


def coverage_curve(bc, methodid, version, seed: int, upper_bound) -> list[int]:
    covered = []
    fuzzer.fuzz(
        bc,
        methodid,
        version=version,
        seed=seed,
        split=CURVE_SPLIT,
        upper_bound=upper_bound,
        covered_after=covered,
    )
    return covered


def draw_median_curve(axis, version, curves: list[list[int]]):
    color, marker = VERSION_STYLE[version]
    longest = max(len(curve) for curve in curves)
    padded = [curve + [curve[-1]] * (longest - len(curve)) for curve in curves]
    medians = [statistics.median(values) for values in zip(*padded)]
    stop = statistics.median(len(curve) for curve in curves)
    final = statistics.median(curve[-1] for curve in curves)
    shown = [run for run in range(1, longest + 1) if run <= stop]
    line = {"color": color, "linestyle": LINE_STYLE[version], "linewidth": 1.2}
    axis.plot(shown, medians[: len(shown)], **line)
    axis.plot(stop, final, color=color, marker=marker, **MARKER)


# unreachable.pdf: a forest plot of how many times the runs of instruction those of
# range are, on each method with unreachable code, from the means on a log scale,
# with its 95% Welch interval. The last row is the same over all the methods, with
# the t-interval of the claim. A filled dot is significant after Holm, a hollow one
# is not. A blue dot is a method where range stops earlier, a gray square one where it
# stops later, so the two also differ in grayscale print.
# The methods are in the order of their ratio in the first split, the largest on top.
# random is left out, since it never stops before the stop rule.
def unreachable_figure(run_by_split, path: Path):
    first_split = run_by_split[SPLITS[0]]
    first = first_split["claims"].unreachable_per_method
    ratios = {
        comparison.method: run_ratio(first_split["groups"], comparison.method)[0]
        for comparison in first
    }
    order = sorted(ratios, key=ratios.get, reverse=True)
    rows = len(order) + 1
    figure, axes = text_width_figure(
        0.22 * rows + 1.0, len(SPLITS), sharex=True, sharey=True
    )
    for axis, split in zip(axes, SPLITS):
        split_run = run_by_split[split]
        claims = split_run["claims"]
        by_method = {item.method: item for item in claims.unreachable_per_method}
        # The panels share the method axis, so both splits must have the same methods.
        assert sorted(by_method) == sorted(order), split
        groups = split_run["groups"]
        for row, method in enumerate(order):
            comparison = by_method[method]
            # chance_below is the chance that range needs fewer runs.
            earlier = comparison.chance_below > 0.5
            interval = run_ratio(groups, method)
            marker = "o" if earlier else "s"
            draw_interval(axis, row, interval, marker, comparison.significant, earlier)
        estimate = claims.unreachable
        together = (estimate.mean, estimate.low, estimate.high)
        tests = {test.name: test for test in claims.tests}
        significant = tests[results.UNREACHABLE_T_TEST].significant
        earlier = estimate.mean > 0
        draw_interval(axis, len(order), together, "D", significant, earlier)
        axis.axhline(len(order) - 0.5, color=AXIS, linewidth=0.6)
        axis.axvline(1, color=SECONDARY, linewidth=0.6, linestyle=":")
        plain_log_axis(axis)
        axis.set_title(split, loc="left")
        axis.grid(axis="y", visible=False)
        axis.annotate(
            "range earlier →",
            (1, -0.95),
            xytext=(4, 0),
            textcoords="offset points",
            va="center",
            color=MUTED,
            fontsize=7,
        )
    # The panels share the axis. Room on the right for the methods where range stops
    # after one or two runs.
    axes[0].set_xlim(0.7, axes[0].get_xlim()[1] * 2)
    figure.supxlabel("runs of instruction / runs of range", fontsize=8, color=SECONDARY)
    labels = [short(method) for method in order] + [f"all {len(order)} methods"]
    axes[0].set_yticks(range(rows), labels)
    readable_labels(axes[0].get_yticklabels())
    axes[0].set_ylim(rows - 0.5, -1.4)
    save(figure, path)


# The log10 of how many times the runs of instruction those of range are on one
# method, with its interval.
def run_ratio(groups, method: str) -> tuple[float, ...]:
    instruction = estimates.runs_of(groups[(method, INSTRUCTION)])
    range_runs = estimates.runs_of(groups[(method, RANGE)])
    return estimates.log10_difference(instruction, range_runs)


# A point and its interval, given as log10 values. A significant point is filled, and
# a point where range stops earlier is blue.
def draw_interval(
    axis, row: int, interval, marker: str, significant: bool, earlier: bool
):
    middle, low, high = (10**value for value in interval)
    color = BLUE if earlier else SECONDARY
    axis.plot([low, high], [row, row], color=color, linewidth=1.2)
    face = color if significant else "white"
    axis.plot(
        middle,
        row,
        marker=marker,
        color=color,
        markerfacecolor=face,
        markeredgewidth=1,
        markersize=5,
        linestyle="",
    )


# full_coverage.pdf: on the methods where instruction reaches full instruction
# coverage, how many more ranges a seed of range covers than a seed of instruction,
# on average, in bins of one range. The blue part of a bar is the methods where the
# Mann-Whitney test is significant after Holm. The line and band are the mean over
# the methods and its 95% t-interval, the estimate of the claim.
def full_coverage_figure(run_by_split, path: Path):
    figure, axes = text_width_figure(2.2, len(SPLITS), sharex=True, sharey=True)
    # For each split, each method's difference and whether it is significant.
    differences = {
        split: [
            (extra_ranges(item), item.significant)
            for item in run_by_split[split]["claims"].full_per_method
        ]
        for split in SPLITS
    }
    # The panels share the bins, so a bar has the same width in both.
    every = [value for split in SPLITS for value, _ in differences[split]]
    edges = range(math.floor(min(every)), math.ceil(max(every)) + 2)
    bins = [value - 0.5 for value in edges]
    axes[0].set_xlim(bins[0], bins[-1])
    for axis, split in zip(axes, SPLITS):
        by_significance = {True: [], False: []}
        for difference, significant in differences[split]:
            by_significance[significant].append(difference)
        axis.hist(
            [by_significance[True], by_significance[False]],
            bins=bins,
            stacked=True,
            color=[BLUE, LIGHT_GRAY],
            rwidth=0.85,
        )
        estimate = run_by_split[split]["claims"].full
        axis.axvspan(estimate.low, estimate.high, **BAND)
        axis.axvline(estimate.mean, **MEAN_LINE)
        methods = len(differences[split])
        axis.set_title(f"{split} ({methods} methods)", loc="left")
        axis.yaxis.set_major_locator(MaxNLocator(integer=True))
        axis.grid(axis="x", visible=False)
    axes[0].set_ylabel("methods")
    figure.supxlabel(
        "extra covered ranges per seed, range − instruction",
        fontsize=8,
        color=SECONDARY,
    )
    entries = [
        (plt.Rectangle((0, 0), 1, 1, color=BLUE), "significant after Holm"),
        (plt.Rectangle((0, 0), 1, 1, color=LIGHT_GRAY), "not significant"),
        (mean_handle(), "mean over the methods, 95% CI"),
    ]
    figure.legend(
        [handle for handle, _ in entries],
        [label for _, label in entries],
        loc="outside upper center",
        ncol=len(entries),
    )
    save(figure, path)


# How many more ranges a seed of range covers than a seed of instruction, on average.
def extra_ranges(comparison) -> float:
    return statistics.fmean(comparison.second) - statistics.fmean(comparison.first)


# A mean is a dashed line on the band of its interval. The band is dark enough to
# show in grayscale print.
BAND = {"color": BLUE, "alpha": 0.25, "linewidth": 0}
MEAN_LINE = {"color": INK, "linewidth": 0.8, "linestyle": "--"}


def mean_handle():
    return (plt.Rectangle((0, 0), 1, 1, **BAND), plt.Line2D([], [], **MEAN_LINE))


# The names the README gives the four ways of fuzzer-extension, without the article.
WAY_NAMES = {
    "backwards": "going backwards",
    "binary_search": "binary search",
    "combined": "combined way",
    "longer": "fuzzing longer",
}


# The pooled share is a hollow dot.
POOLED_MARKER = {
    "marker": "o",
    "color": AQUA,
    "markerfacecolor": "white",
    "markeredgewidth": 1,
    "markersize": 4.5,
}


# extension.pdf: for each way of fuzzer-extension, the share of the ranges in the
# upper bound that range left uncovered which the way reached. A range counts once
# for each seed that left it uncovered. The filled dot is the mean of the shares of
# the methods, with its 95% t-interval, as the method is the unit everywhere else.
# The hollow dot is the share pooled over all ranges, in which a method with many
# uncovered ranges weighs more. At the right of each row is the median runs the way
# needed for a range it reached.
def extension_figure(extension_rows_by_split, path: Path):
    figure, axes = text_width_figure(1.9, len(SPLITS), sharex=True, sharey=True)
    highest = 0.0
    for axis, split in zip(axes, SPLITS):
        targets = extension_rows_by_split[split]
        methods = len(extension.rows_by_method(targets))
        for row, way in enumerate(extension.WAYS):
            runs = extension.reached_runs(targets, way)
            pooled = len(runs) / len(targets)
            per_method = estimates.estimate(extension.method_shares(targets, way))
            highest = max(highest, per_method.high, pooled)
            axis.plot(
                [per_method.low, per_method.high], [row, row], color=AQUA, linewidth=1.2
            )
            axis.plot(per_method.mean, row, marker="o", color=AQUA, markersize=4.5)
            axis.plot(pooled, row, **POOLED_MARKER)
            median = statistics.median(runs)
            axis.annotate(
                f"{median:,.0f} run" if median == 1 else f"{median:,.0f} runs",
                (1, row),
                xycoords=("axes fraction", "data"),
                xytext=(-2, 0),
                textcoords="offset points",
                ha="right",
                va="center",
                color=SECONDARY,
                fontsize=7,
            )
        title = f"{split} ({len(targets):,} ranges, {methods} methods)"
        axis.set_title(title, loc="left")
        axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0%}"))
        axis.set_xlabel("ranges reached")
        axis.grid(axis="y", visible=False)
    # The next 10% above the highest interval, and room on the right for the runs.
    axes[0].set_xlim(0, math.ceil(highest * 10) / 10 + 0.2)
    names = [WAY_NAMES[way] for way in extension.WAYS]
    axes[0].set_yticks(range(len(extension.WAYS)), names)
    readable_labels(axes[0].get_yticklabels())
    # A row of room above the first way for the header of the runs.
    axes[0].set_ylim(len(extension.WAYS) - 0.5, -1.2)
    for axis in axes:
        axis.annotate(
            "median runs",
            (1, -0.85),
            xycoords=("axes fraction", "data"),
            xytext=(-2, 0),
            textcoords="offset points",
            ha="right",
            va="center",
            color=MUTED,
            fontsize=7,
        )
    mean = plt.Line2D([], [], color=AQUA, marker="o", markersize=4.5)
    pooled = plt.Line2D([], [], linestyle="", **POOLED_MARKER)
    figure.legend(
        [mean, pooled],
        ["mean over the methods, 95% CI", "pooled over all ranges"],
        loc="outside upper center",
        ncol=2,
    )
    save(figure, path)


# Everything the figures and tables need from one split of an evaluation, in the
# default domain.
def load_split(bc, folder: Path, split: str) -> dict:
    out = split_folder(folder, split, DEFAULT_DOMAIN)
    rows = checks.read_rows(out / RUNS)
    extension_rows = checks.read_rows(out / EXTENSION)
    # The extension rows must have the split and domain of the runs.
    _, domain = checks.split_and_domain(rows + extension_rows)
    groups = results.group_runs(rows)
    methods = sorted({method for method, _ in groups})
    unreachable = results.unreachable_methods(bc, methods, domain)
    full = results.full_methods(groups, methods)
    return {
        "domain": domain,
        "groups": groups,
        "methods": methods,
        "claims": results.evaluation_claims(groups, methods, unreachable, full),
        "extension": extension.target_rows(extension_rows),
        "jvm": tables.jvm_numbers(out / JVM),
    }


def main():
    parser = argparse.ArgumentParser(
        description="Draw the paper's figures as PDF and write its tables as LaTeX"
        " from a folder of fuzzer-evaluate."
    )
    parser.add_argument(
        "folder",
        help="the folder fuzzer-evaluate wrote, like results/2026-11-28-2ae1482",
    )
    parser.add_argument(
        "--out",
        help="the folder for the figures and tables, by default <folder>/figures",
    )
    parser.add_argument(
        "--seeds",
        type=int,
        default=10,
        help="how many seeds the coverage figure fuzzes each version with",
    )
    args = parser.parse_args()
    folder = Path(args.folder)
    out = Path(args.out) if args.out else folder / "figures"
    out.mkdir(parents=True, exist_ok=True)
    suite, eff = jpamb.setup()
    bc = jpamb.Bytecode(suite, eff, {})
    use_paper_style()
    run = {split: load_split(bc, folder, split) for split in SPLITS}
    curve_domain = run[CURVE_SPLIT]["domain"]
    coverage_figure(bc, curve_domain, args.seeds, out / "coverage.pdf")
    unreachable_figure(run, out / "unreachable.pdf")
    full_coverage_figure(run, out / "full_coverage.pdf")
    extension_rows = {split: run[split]["extension"] for split in SPLITS}
    extension_figure(extension_rows, out / "extension.pdf")
    expected = checks.expected_outcomes()
    tables.claims_table(run, expected, out / "claims.tex")
    tables.tests_table(run, out / "tests.tex")
    tables.own_methods_table(run, out / "own_methods.tex")
