# Static

This package holds the interval analysis and the commands of the evaluation. The [root README](../../README.md) explains the idea, the evaluation and the terms used here.

## Running

The root README's [Running the evaluation](../../README.md#running-the-evaluation) runs a whole evaluation with `fuzzer-evaluate`. Each step is also a command of its own, which can run on a single method. Every JSON line a command writes records its split and domain, and `fuzzer-results`, `fuzzer-jvm-check` and `fuzzer-figures` refuse input that mixes splits or domains.

### The files of an evaluation

An evaluation's folder has `figures/`, which `fuzzer-figures` writes, and a folder for each split and domain, like `three-ranges/sets/`. That one holds:

- `runs.jsonl` from `fuzzer-with-upper-bound`
- `extension.jsonl` from `fuzzer-extension`
- `summary.txt` from `fuzzer-results`
- `jvm.txt` from `fuzzer-jvm-check`
- `times.txt` with the minutes each step took
- a log for each step, like `fuzzer-results.log`, with what it printed besides its file

The JSON lines and the logs are large, so git leaves them out. The summaries, the checks on the JVM, the times and the figures are committed. A commit that changes how they are written also writes them again from the JSON lines, so in `results/2026-11-28-2ae1482` the fuzzing ran on commit `2ae1482`, and git's history of the folder shows which commit wrote each summary, check and figure.

### Reading the summary

`fuzzer-results` prints its lines in this order:

1. How many methods and lines it uses, and how many methods it leaves out because their runs crashed.
2. For each method with unreachable code, the median runs of `instruction` and `range`, the median of their ratio over these methods, and the sign tests of the proposal.
3. For the methods with full instruction coverage, on how many `range` reaches ranges the other versions never reach, on how many it is the other way round, and the sign test of the proposal.
4. For each version, why its seeds stopped, how many seeds missed an outcome that JPAMB lists, how many of those hit the [step limit](../fuzzer/README.md#notes), and its CPU seconds.
5. For the upper bound, whether a `range` seed that stopped on it missed an outcome, how much of it `range` covers, the share of the CPU time the analysis takes, and the covered ranges outside it.
6. The comparisons method by method, on lines that start with "per method". First unreachable code, with each method's chance that `range` stops earlier. Then full instruction coverage, again with only the methods where every seed of `instruction` reaches it, and then the cost in runs. Then the two counts that should be zero, each with its upper confidence limit, and last every test of the claims with its p before and after Holm's correction.
7. Given the file of `fuzzer-extension` as well, for each way how many of the uncovered ranges it reached and its median runs, first counted over all ranges and then as the average share over the methods. Then three comparisons between ways, method by method with a Wilcoxon signed-rank test, which we chose after seeing the counts, so they only explore. Last the same for the uncovered ranges of `divisionLoop`.

## Files

- `unbounded.py` is the interval analysis over a method and the methods it calls, widening at loop heads with the method's constants. `RangeCoverageOracle.build` gives the upper bound: for each operand of each comparison, division and array access, the ranges the analysis allows.
- `tools.py` holds what every domain implements, and `absIntervals.py` is the interval domain. `absIntervalSets.py`, `absOutliers.py` and `absSigns.py` are the domains `sets`, `outliers` and `signs`.
- `evaluation.py` is `fuzzer-with-upper-bound`. Each line it writes also has the analysis time, the size of the upper bound, how many of its ranges were not covered, and the covered ranges outside it.
- `extension.py` is `fuzzer-extension`. It writes one JSON line for each uncovered range and seed, with the runs each of the [four ways](../../README.md#when-ranges-stay-uncovered) needed, or null.
- `results.py` is `fuzzer-results`, which prints the summary of one split and domain described under [Reading the summary](#reading-the-summary).
- `estimates.py` computes the comparisons from the root README's [How we evaluate](../../README.md#how-we-evaluate).
- `jvm_check.py` is `fuzzer-jvm-check`, the check from the root README's [Checking on the JVM](../../README.md#checking-on-the-jvm).
- `evaluate.py` is `fuzzer-evaluate`. It also names the files of an evaluation, and `figures.py` reads them by those names.
- `figures.py` is `fuzzer-figures`. For the coverage curves it fuzzes `divisionLoop` again, with `--seeds` seeds. `tables.py` writes the tables from the same numbers: `claims.tex` with the claims, `tests.tex` with every test and `own_methods.tex` with the methods we added.
- `static.py` is the sign analysis from the course exercises, as `static-analysis` and `static-interpreter` for JPAMB. It is separate from the `signs` domain, and the evaluation does not use it.

## Notes

- Going backwards tests at most 20 values for each kept input and int parameter, and the binary search at most 20 for each int parameter. `fuzzer-extension` only tries methods with int parameters.
- The binary search calls the analysis on every interval it tries. These calls are not counted as runs.

## Tests

The tests run in the root README's [Quick check](../../README.md#quick-check). JPAMB also checks the sign analysis:

```bash
jpamb interpret static-interpreter
jpamb analyse static-analysis
```
