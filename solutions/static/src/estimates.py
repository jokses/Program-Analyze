import math
import statistics
from dataclasses import dataclass, replace

import fuzzer
from scipy import stats

# The unit of these estimates is the method. The seeds of a method are repeats of one
# experiment. fuzz seeds its random inputs with the version too, so seed 3 of one
# version has nothing to do with seed 3 of another, and seeds are never paired.


INSTRUCTION = fuzzer.Version.INSTRUCTION
RANGE = fuzzer.Version.RANGE
SIGNIFICANCE = 0.05


# The highest rate that still fits, with 95% confidence, seeing something in none of
# count items. This is the exact Clopper-Pearson limit, 1 - 0.05^(1/count).
def zero_upper_limit(count: int) -> float:
    return 1 - 0.05 ** (1 / count)


# The chance that a value of first is below a value of second, a tie counting half.
# This is Vargha and Delaney's A12, and 0.5 means no difference.
# Source: https://homes.cs.washington.edu/~rjust/courses/CSE503/2021_02_26-reading.pdf
def chance_below(first: list[float], second: list[float]) -> float:
    below = 0.0
    for left in first:
        for right in second:
            if left < right:
                below += 1
            elif left == right:
                below += 0.5
    return below / (len(first) * len(second))


# Holm's correction of p-values. The k-th smallest p is multiplied by the number of
# tests from it on, and an adjusted p is never below the one before it. That keeps
# the chance of even one false finding at most 5% without assuming the tests are
# independent, and it never finds fewer than Bonferroni's correction.
# Source: https://pmc.ncbi.nlm.nih.gov/articles/instance/1380484/pdf/amjph00516-0120.pdf
# Results can be seen on page 727.
def holm(p_values: list[float]) -> list[float]:
    order = sorted(range(len(p_values)), key=lambda index: p_values[index])
    adjusted = [0.0] * len(p_values)
    largest = 0.0
    for rank, index in enumerate(order):
        largest = max(largest, (len(p_values) - rank) * p_values[index])
        adjusted[index] = min(1.0, largest)
    return adjusted


# The mean difference over the methods, with its 95% t-interval and the p of the
# t-test of no difference.
@dataclass(frozen=True)
class Estimate:
    mean: float
    low: float
    high: float
    p_value: float
    methods: int
    # The p of the Shapiro-Wilk test of whether the differences look normally
    # distributed, as the t-interval assumes. A small p says they do not.
    normality_p: float


def estimate(differences: list[float]) -> Estimate:
    test = stats.ttest_1samp(differences, 0.0)
    interval = test.confidence_interval(0.95)
    normality = stats.shapiro(differences).pvalue
    return Estimate(
        statistics.fmean(differences),
        interval.low,
        interval.high,
        test.pvalue,
        len(differences),
        normality,
    )


# One method's values under two versions: the chance that a value of the first is
# below one of the second, and the p of the two-sided Mann-Whitney test, which
# assumes nothing about how the values are spread. holm_p is filled in over the
# methods of one claim.
# Source: https://arxiv.org/html/1808.09700v2
# Section 4 recommends the Mann-Whitney test for comparing fuzzers.
@dataclass(frozen=True)
class MethodComparison:
    method: str
    first: list[float]
    second: list[float]
    chance_below: float
    p_value: float
    holm_p: float = math.nan

    @property
    def significant(self) -> bool:
        return self.holm_p < SIGNIFICANCE


# The p of the two-sided Wilcoxon signed-rank test of values paired by method. As
# scipy does by default, it leaves out the methods where both values are equal.
def signed_rank_p(first: list[float], second: list[float]) -> float:
    return stats.wilcoxon(first, second).pvalue


# When every value of both versions is the same, Mann-Whitney gives no p (nan). The
# data then shows no difference at all, so p is 1, which Holm's correction can sort.
def compare(method: str, first: list[float], second: list[float]) -> MethodComparison:
    test = stats.mannwhitneyu(first, second, alternative="two-sided")
    p_value = 1.0 if math.isnan(test.pvalue) else test.pvalue
    return MethodComparison(method, first, second, chance_below(first, second), p_value)


# A test of a claim over all its methods, with its p before and after Holm's
# correction over the tests of every claim.
@dataclass(frozen=True)
class Test:
    name: str
    p_value: float
    holm_p: float = math.nan

    @property
    def significant(self) -> bool:
        return self.holm_p < SIGNIFICANCE


# The tests with holm_p filled in over all of them, for a MethodComparison or a Test.
def with_holm(tests: list) -> list:
    adjusted = holm([test.p_value for test in tests])
    return [replace(test, holm_p=holm_p) for test, holm_p in zip(tests, adjusted)]


def runs_of(rows) -> list[int]:
    return [row["runs"] for row in rows]


def covered_of(rows) -> list[int]:
    return [len(row["ranges"]) for row in rows]


def mean_log10(values: list[float]) -> float:
    return statistics.fmean(math.log10(value) for value in values)


# On one method, the mean log10 of first minus that of second, with its 95% Welch
# t-interval, which does not assume the two have the same spread, as (difference,
# low, high). When neither has any spread, the interval is the difference itself.
def log10_difference(first: list[float], second: list[float]) -> tuple[float, ...]:
    first_logs = [math.log10(value) for value in first]
    second_logs = [math.log10(value) for value in second]
    difference = statistics.fmean(first_logs) - statistics.fmean(second_logs)
    if len(set(first_logs)) == 1 and len(set(second_logs)) == 1:
        return difference, difference, difference
    test = stats.ttest_ind(first_logs, second_logs, equal_var=False)
    interval = test.confidence_interval(0.95)
    return difference, interval.low, interval.high


# Whether range stops earlier on the methods with unreachable code, from the runs
# until each version stops. The estimate is the log10 of how many times the runs of
# instruction those of range are. Runs are compared as ratios, because a few seeds
# need very many runs and would otherwise decide the mean. 10 ** mean gives the ratio.
def fewer_runs(groups, methods) -> tuple[Estimate, list[MethodComparison]]:
    differences = []
    comparisons = []
    for method in methods:
        instruction_runs = runs_of(groups[(method, INSTRUCTION)])
        range_runs = runs_of(groups[(method, RANGE)])
        differences.append(mean_log10(instruction_runs) - mean_log10(range_runs))
        comparisons.append(compare(method, range_runs, instruction_runs))
    return estimate(differences), with_holm(comparisons)


# Whether range covers more ranges where instruction coverage is full, from the
# covered ranges of each version. The estimate is how many more ranges a run of range
# covers than a run of instruction, on average over the methods.
def more_ranges(groups, methods) -> tuple[Estimate, list[MethodComparison]]:
    differences = []
    comparisons = []
    for method in methods:
        instruction_ranges = covered_of(groups[(method, INSTRUCTION)])
        range_ranges = covered_of(groups[(method, RANGE)])
        differences.append(
            statistics.fmean(range_ranges) - statistics.fmean(instruction_ranges)
        )
        comparisons.append(compare(method, instruction_ranges, range_ranges))
    return estimate(differences), with_holm(comparisons)


# The cost on every method: the log10 of how many times the runs of range those of
# instruction are. Runs measure the cost because every version runs in the same
# interpreter, so a run costs the same in each. CPU seconds are stored to the
# millisecond, which is 0 for a third of the methods.
def more_runs(groups, methods) -> Estimate:
    differences = []
    for method in methods:
        instruction_runs = runs_of(groups[(method, INSTRUCTION)])
        range_runs = runs_of(groups[(method, RANGE)])
        differences.append(mean_log10(range_runs) - mean_log10(instruction_runs))
    return estimate(differences)
