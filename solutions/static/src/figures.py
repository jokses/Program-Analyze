import argparse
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
from evaluation import bound_of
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
ORANGE = "#eb6834"
AQUA = "#1baf7a"
RED = "#e34948"
VIOLET = "#6250d6"
LIGHT_GRAY = "#b5b4ad"
VERSION_STYLE = {
    RANGE: (BLUE, "o"),
    INSTRUCTION: (SECONDARY, "s"),
    RANDOM: (LIGHT_GRAY, "^"),
}
MARKER = {"markersize": 4.5, "markeredgecolor": "white", "markeredgewidth": 0.8}
LINE_STYLE = {RANGE: "-", INSTRUCTION: "-", RANDOM: (0, (3, 1.5))}

# The two methods of the coverage curves. divisionLoop has a range only the
# extension reaches. On unsafeLoopOffsetDivisor instruction reaches full instruction
# coverage early, and range goes on to cover the ranges instruction misses.
CURVE_METHODS = (
    "jpamb.cases.Dependent.divisionLoop:(I)V",
    "jpamb.cases.Extended.unsafeLoopOffsetDivisor:(IIII)I",
)
CURVE_SPLIT = "three"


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


def version_legend(figure, versions=VERSIONS, lines=False, extra=(), columns=None):
    handles = []
    for version in versions:
        color, marker = VERSION_STYLE[version]
        style = LINE_STYLE[version] if lines else ""
        handles.append(
            plt.Line2D([], [], color=color, marker=marker, linestyle=style, **MARKER)
        )
    labels = list(versions)
    for handle, label in extra:
        handles.append(handle)
        labels.append(label)
    ncol = columns or len(labels)
    figure.legend(handles, labels, loc="outside upper center", ncol=ncol)


# Runs on a log axis, written as plain numbers: 1, 10, 100, 1,000.
def plain_log_axis(axis):
    axis.set_xscale("log")
    axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))


# Names on an axis are read, so they take the secondary ink, not the muted one.
def readable_labels(labels):
    for label in labels:
        label.set_color(SECONDARY)


# coverage.pdf: covered ranges after each run, per version, against the bound.
# Each line is the median over the seeds and ends where the seeds stop, at the
# marker. The band is their lowest and highest, and a seed that stopped keeps its
# last value. The curves are fuzzed again with the seeds of the evaluation, and a
# seed gives the same runs each time, so they show the runs of runs.jsonl.
def coverage_figure(bc, domain: str, seeds: int, path: Path):
    figure, axes = text_width_figure(2.2, len(CURVE_METHODS))
    for axis, method in zip(axes, CURVE_METHODS):
        methodid = jvm.AbsMethodID.decode(method)
        bound = frozenset(bound_of(bc, methodid, CURVE_SPLIT, domain))
        # range last, on top, as the version the figure is about
        for version in (RANDOM, INSTRUCTION, RANGE):
            curves = [
                coverage_curve(bc, methodid, version, seed, bound)
                for seed in range(seeds)
            ]
            draw_curves(axis, version, curves)
        axis.axhline(len(bound), color=SECONDARY, linewidth=0.6)
        axis.annotate(
            f"bound, {len(bound)} ranges",
            (1, len(bound)),
            xytext=(2, 3),
            textcoords="offset points",
            color=SECONDARY,
            fontsize=7,
        )
        plain_log_axis(axis)
        axis.set_xlim(1, None)
        axis.set_ylim(0, len(bound) * 1.15)
        axis.yaxis.set_major_locator(MaxNLocator(integer=True))
        axis.set_title(f"{short(method)}, split {CURVE_SPLIT}", loc="left")
        axis.set_xlabel("runs (log scale)")
    axes[0].set_ylabel("covered ranges")
    band = plt.Rectangle((0, 0), 1, 1, color=MUTED, alpha=0.3, linewidth=0)
    extra = [(band, "the band spans the seeds, the line is their median")]
    version_legend(figure, lines=True, extra=extra)
    save(figure, path)


def coverage_curve(bc, methodid, version, seed: int, bound) -> list[int]:
    covered = []
    fuzzer.fuzz(
        bc,
        methodid,
        version=version,
        seed=seed,
        split=CURVE_SPLIT,
        bound=bound,
        covered_after=covered,
    )
    return covered


def draw_curves(axis, version, curves: list[list[int]]):
    color, marker = VERSION_STYLE[version]
    longest = max(len(curve) for curve in curves)
    padded = [curve + [curve[-1]] * (longest - len(curve)) for curve in curves]
    by_run = list(zip(*padded))
    runs = range(1, longest + 1)
    lowest = [min(values) for values in by_run]
    highest = [max(values) for values in by_run]
    axis.fill_between(runs, lowest, highest, color=color, alpha=0.18, linewidth=0)
    # Where the seeds stop: their median run of stopping, at their median coverage.
    stop = statistics.median(len(curve) for curve in curves)
    final = statistics.median(curve[-1] for curve in curves)
    medians = [statistics.median(values) for values in by_run]
    shown = [run for run in runs if run <= stop]
    line = {"color": color, "linestyle": LINE_STYLE[version], "linewidth": 1.2}
    axis.plot(shown, medians[: len(shown)], **line)
    axis.plot(stop, final, color=color, marker=marker, **MARKER)


# unreachable.pdf: on each method with unreachable code, the runs of every seed of
# range and instruction, and the median as a short bar. random adds nothing here,
# since it never stops before the stop rule. Right of each panel is how many times
# the runs of instruction those of range are, from the means on a log scale, and
# the title has the same over all the methods, as the text reports it.
def unreachable_figure(groups_by_split, methods_by_split, path: Path):
    figure, axes = text_width_figure(2.6, len(SPLITS), sharey=True, sharex=True)
    offsets = {RANGE: -0.15, INSTRUCTION: 0.15}
    order = sorted(methods_by_split[SPLITS[0]], key=short)
    every_significant = True
    for axis, split in zip(axes, SPLITS):
        # The panels share the method axis, so both splits must have the same methods.
        assert sorted(methods_by_split[split], key=short) == order, split
        groups = groups_by_split[split]
        for row, method in enumerate(order):
            for version, offset in offsets.items():
                runs = estimates.runs_of(groups[(method, version)])
                draw_seeds(axis, version, runs, row + offset)
        # Every version stops after this many runs with nothing new.
        stop_rule = fuzzer.MAX_RUNS_SINCE_NEW
        axis.axvline(stop_rule, color=MUTED, linewidth=0.8, linestyle=":")
        estimate, comparisons = estimates.fewer_runs(groups, order)
        every_significant &= all(comparison.significant for comparison in comparisons)
        interval = f"[{10**estimate.low:.3g}, {10**estimate.high:.3g}]"
        together = f"together {10**estimate.mean:.3g}x"
        axis.set_title(f"split {split}\n{together}, 95% CI {interval}", loc="left")
        label_ratios(axis, groups, comparisons)
        plain_log_axis(axis)
        axis.set_xlabel("runs until the version stops (log scale)")
        axis.grid(axis="y", visible=False)
    axes[0].set_yticks(range(len(order)), [short(method) for method in order])
    readable_labels(axes[0].get_yticklabels())
    axes[0].invert_yaxis()
    stop_line = plt.Line2D([], [], color=MUTED, linewidth=0.8, linestyle=":")
    stop_label = f"stop after {fuzzer.MAX_RUNS_SINCE_NEW:,} runs with nothing new"
    blank = plt.Line2D([], [], linestyle="")
    example = "100x: instruction needs 100 times as many runs as range"
    extra = [(stop_line, stop_label), (blank, example)]
    # The legend explains n.s. only when a label has it.
    if not every_significant:
        extra.append((blank, "n.s.: not significant after Holm"))
    version_legend(figure, versions=(RANGE, INSTRUCTION), extra=extra, columns=2)
    save(figure, path)


# The seeds spread a little in height, so equal runs stay apart. The bar is the
# mean on a log scale, the same as the ratio at the right.
def draw_seeds(axis, version, runs: list[int], height: float):
    color, marker = VERSION_STYLE[version]
    spread = 0.12 / max(len(runs) - 1, 1)
    heights = [height - 0.06 + index * spread for index in range(len(runs))]
    axis.scatter(runs, heights, color=color, marker=marker, s=9, linewidths=0)
    mean = 10 ** estimates.mean_log10(runs)
    axis.plot([mean, mean], [height - 0.12, height + 0.12], color=color, lw=1.6)


# The ratio of each method on a second axis at the right, so the layout leaves room
# for it: 10 to the power of the mean log10 runs of instruction minus those of range.
# n.s. marks a method where Mann-Whitney with Holm's correction finds no difference.
def label_ratios(axis, groups, comparisons):
    ratios = []
    for comparison in comparisons:
        instruction = estimates.runs_of(groups[(comparison.method, INSTRUCTION)])
        range_runs = estimates.runs_of(groups[(comparison.method, RANGE)])
        log_ratio = estimates.mean_log10(instruction) - estimates.mean_log10(range_runs)
        mark = "" if comparison.significant else ", n.s."
        ratios.append(f"{10**log_ratio:.3g}x{mark}")
    right = axis.secondary_yaxis("right")
    right.set_yticks(range(len(comparisons)), ratios)
    right.tick_params(length=0)
    readable_labels(right.get_yticklabels())


# full_coverage.pdf: on each method where instruction reaches full instruction
# coverage, how many more ranges a seed of range covers than a seed of instruction,
# on average, in rank order. A filled point is a method where the Mann-Whitney test
# with Holm's correction finds a difference, a hollow one a method where it does
# not. The line and band are the mean over the methods and its 95% t-interval.
def full_coverage_figure(groups_by_split, methods_by_split, path: Path):
    figure, axes = text_width_figure(2.3, len(SPLITS), sharey=True)
    for axis, split in zip(axes, SPLITS):
        groups = groups_by_split[split]
        estimate, comparisons = estimates.more_ranges(groups, methods_by_split[split])
        points = sorted(
            (
                statistics.fmean(comparison.second)
                - statistics.fmean(comparison.first),
                comparison.significant,
            )
            for comparison in comparisons
        )
        differences = [difference for difference, _ in points]
        colors = [difference_color(difference) for difference in differences]
        faces = [
            color if significant else "white"
            for color, (_, significant) in zip(colors, points)
        ]
        positions = range(1, len(differences) + 1)
        axis.scatter(
            positions, differences, facecolors=faces, edgecolors=colors, s=12,
            linewidths=0.7, zorder=3,
        )
        axis.axhline(0, color=AXIS, linewidth=0.6)
        axis.axhspan(estimate.low, estimate.high, color=BLUE, alpha=0.1, linewidth=0)
        axis.axhline(estimate.mean, color=BLUE, linewidth=0.8)
        label_estimate(axis, estimate, points)
        axis.set_title(f"split {split}, {len(differences)} methods", loc="left")
        axis.set_xlabel("methods, in rank order")
        axis.set_xticks([])
        axis.grid(axis="x", visible=False)
    axes[0].set_ylabel("more ranges covered per seed\n(range − instruction)")
    def dot(color, face):
        return plt.Line2D(
            [], [], color=color, marker="o", markerfacecolor=face, linestyle=""
        )

    mean = plt.Line2D([], [], color=BLUE, linewidth=0.8)
    entries = [
        (dot(BLUE, BLUE), "range covers more"),
        (dot(SECONDARY, SECONDARY), "significant after Holm"),
        (dot(LIGHT_GRAY, LIGHT_GRAY), "as many"),
        (dot(SECONDARY, "white"), "not significant"),
        (dot(RED, RED), "range covers fewer"),
        (mean, "mean over the methods, 95% CI"),
    ]
    figure.legend(
        [handle for handle, _ in entries],
        [label for _, label in entries],
        loc="outside upper center",
        ncol=3,
    )
    save(figure, path)


# More is blue, fewer is red and the same is gray: the palette's diverging pair.
def difference_color(difference: float) -> str:
    if difference > 0:
        return BLUE
    if difference < 0:
        return RED
    return LIGHT_GRAY


def label_estimate(axis, estimate: estimates.Estimate, points):
    interval = f"[{estimate.low:.1f}, {estimate.high:.1f}]"
    median = statistics.median(difference for difference, _ in points)
    more = [significant for difference, significant in points if difference > 0]
    fewer = sum(difference < 0 for difference, _ in points)
    same = len(points) - len(more) - fewer
    axis.annotate(
        f"mean {estimate.mean:.1f}, 95% CI {interval}, median {median:.1f}\n"
        f"more {len(more)} ({sum(more)} significant), as many {same}, fewer {fewer}",
        (0.02, 0.95),
        xycoords="axes fraction",
        va="top",
        color=SECONDARY,
        fontsize=7,
    )


# The uncovered ranges the extension tried, by which way reached them. Going
# backwards and the binary search are counted together where both reached a range,
# so the bar shows how far each one adds to the other. Blue stays the color of the
# range version, so the ways take other hues.
OVERLAP_PARTS = (
    ("going backwards, not the binary search", AQUA),
    ("both", VIOLET),
    ("the binary search, not going backwards", ORANGE),
    ("only fuzzing for longer", MUTED),
    ("none of the four ways", GRID),
)
# A share label fits inside its part from this share of the bar on.
LABEL_FITS = 0.03


def overlap_part(row) -> str:
    backwards = row["backwards"] is not None
    binary = row["binary_search"] is not None
    if backwards and binary:
        return "both"
    if backwards:
        return "going backwards, not the binary search"
    if binary:
        return "the binary search, not going backwards"
    if row["longer"] is not None:
        return "only fuzzing for longer"
    # The combined way reaches no range that neither of its two parts reaches.
    return "none of the four ways"


# extension.pdf: one bar per split, its parts the shares of the uncovered ranges.
# A range counts once for each seed that left it uncovered. The black tick is how
# far the combined way reaches, which goes backwards first and then searches.
def extension_figure(extension_rows_by_split, path: Path):
    figure, axis = text_width_figure(1.7)
    for height, split in enumerate(SPLITS):
        draw_overlap_bar(axis, extension_rows_by_split[split], height)
    names = [
        f"split {split}\n{len(extension_rows_by_split[split]):,} uncovered"
        for split in SPLITS
    ]
    axis.set_yticks(range(len(SPLITS)), names)
    readable_labels(axis.get_yticklabels())
    axis.invert_yaxis()
    axis.set_xlim(0, 1)
    axis.set_xticks([0, 0.25, 0.5, 0.75, 1], ["0%", "25%", "50%", "75%", "100%"])
    axis.set_xlabel("share of the uncovered ranges, once per seed")
    axis.grid(False)
    handles = [plt.Rectangle((0, 0), 1, 1, color=color) for _, color in OVERLAP_PARTS]
    labels = [name for name, _ in OVERLAP_PARTS]
    handles.append(plt.Line2D([], [], color=INK, linewidth=1.5))
    labels.append("the combined way, in total")
    # The legend fills its columns first, so this order reads row by row in the order
    # of the bar.
    order = [0, 3, 1, 4, 2, 5]
    figure.legend(
        [handles[index] for index in order],
        [labels[index] for index in order],
        loc="outside upper center",
        ncol=3,
        handlelength=1,
    )
    save(figure, path)


def draw_overlap_bar(axis, targets, height: int):
    counts = {name: 0 for name, _ in OVERLAP_PARTS}
    for row in targets:
        counts[overlap_part(row)] += 1
    start = 0.0
    for name, color in OVERLAP_PARTS:
        share = counts[name] / len(targets)
        axis.barh(
            height,
            share,
            left=start,
            height=0.55,
            color=color,
            edgecolor="white",
            linewidth=1,
        )
        if share > LABEL_FITS:
            # Black on the light parts and white on the dark ones, as the palette says.
            ink = INK if color in (GRID, MUTED, AQUA) else "white"
            middle = start + share / 2
            label = f"{100 * share:.0f}%"
            axis.text(middle, height, label, ha="center", va="center", color=ink)
        start += share
    combined = sum(row["combined"] is not None for row in targets) / len(targets)
    axis.plot([combined, combined], [height - 0.36, height + 0.36], color=INK, lw=1.5)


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
    return {
        "domain": domain,
        "groups": groups,
        "methods": methods,
        "unreachable": results.unreachable_methods(bc, methods, domain),
        "full": [
            method
            for method in methods
            if results.reaches_full_coverage(groups, method)
        ],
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

    def by_split(key: str) -> dict:
        return {split: run[split][key] for split in SPLITS}

    curve_domain = run[CURVE_SPLIT]["domain"]
    coverage_figure(bc, curve_domain, args.seeds, out / "coverage.pdf")
    groups = by_split("groups")
    unreachable_figure(groups, by_split("unreachable"), out / "unreachable.pdf")
    full_coverage_figure(groups, by_split("full"), out / "full_coverage.pdf")
    extension_figure(by_split("extension"), out / "extension.pdf")
    expected = checks.expected_outcomes()
    tables.claims_table(run, expected, out / "claims.tex")
    tables.own_methods_table(run, out / "own_methods.tex")
