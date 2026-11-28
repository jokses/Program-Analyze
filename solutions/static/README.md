# Static

This package holds the interval analysis and the commands of the evaluation. The [root README](../../README.md) explains the idea, the evaluation and the terms used here.

## Running

The root README's [Running the evaluation](../../README.md#running-the-evaluation) runs a whole evaluation with `fuzzer-evaluate`. Each step is also a command of its own, which can run on a single method. Every JSON line a command writes records its split and domain, and `fuzzer-results`, `fuzzer-jvm-check` and `fuzzer-figures` refuse input that mixes splits or domains.

### The files of an evaluation

An evaluation's folder has `figures/`, which `fuzzer-figures` writes, and a folder for each split and domain, like `three/sets/`. That one holds:

- `runs.jsonl` from `fuzzer-with-bound`
- `extension.jsonl` from `fuzzer-extension`
- `summary.txt` from `fuzzer-results`
- `jvm.txt` from `fuzzer-jvm-check`
- `times.txt` with the minutes each step took
- a log for each step, like `fuzzer-results.log`, with what it printed besides its file

The JSON lines and the logs are large, so git leaves them out. The summaries, the checks on the JVM, the times and the figures are committed. The saved evaluation `results/2026-11-28-1415542` ran before `fuzzer-evaluate` existed, so its `outliers` and `signs` folders hold only `runs.jsonl` and `summary.txt`, and its `times.txt` has no line for `fuzzer-results`.

### Reading the summary

`fuzzer-results` prints its lines in this order:

1. How many methods and lines it uses, after leaving out the lines of runs that crashed, and how many methods that leaves out.
2. Each method with parameters and unreachable code, with the median runs of `instruction` and `range` and the lowest and highest over the seeds. Then how many of these methods there are, the median over them of the runs of `instruction` divided by the runs of `range`, and the sign tests from [How we evaluate](../../README.md#how-we-evaluate).
3. How many methods reach full instruction coverage in at least one seed of `instruction`, and on how many of them `range` reaches ranges that the other two versions never reach. Then the sign test over the seeds where `range` reaches more ranges that `instruction` misses than the other way round.
4. For each version, why its seeds stopped, the median runs after the last new coverage, how many seeds missed a listed outcome and how many of those hit the [step limit](../fuzzer/README.md#notes), and its CPU seconds.
5. The checks of the bound: the `range` seeds that stopped on the bound but missed a listed outcome, the median share of the bound that `range` covers, the share of its CPU time the analysis takes, and the covered ranges outside the bound.
6. The comparisons from the root README's [How we evaluate](../../README.md#how-we-evaluate), on lines that start with "per method". Under the one on unreachable code, each method has a line of its own with its Mann–Whitney test. Last come two counts that should be zero, on lines that start with "methods with": the methods with a covered range outside the bound, and the methods where a `range` seed stopped on the bound but missed a listed outcome. Each has its 95% upper bound for when it is zero.
7. With the file of `fuzzer-extension` as well, how many uncovered ranges there are, how many of them each way reached and its median runs, and then the same for the uncovered ranges of `divisionLoop`.

## Files

- `unbounded.py` is the interval analysis over a method and the methods it calls, widening at loop heads with the method's constants. `RangeCoverageOracle.build` gives the bound: for each operand of each comparison, division and array access, the ranges the analysis allows.
- `tools.py` holds what every domain implements, and `absIntervals.py` is the interval domain. `absIntervalSets.py`, `absOutliers.py` and `absSigns.py` are the domains `sets`, `outliers` and `signs`.
- `evaluation.py` is `fuzzer-with-bound`. Each line it writes also has the analysis time, the size of the bound, how many of its ranges were not covered, and the covered ranges outside it.
- `extension.py` is `fuzzer-extension`. It writes one JSON line for each uncovered range and seed, with the runs each of the [four ways](../../README.md#when-ranges-stay-uncovered) needed, or null.
- `results.py` is `fuzzer-results`, which prints the summary of one split and domain described under [Reading the summary](#reading-the-summary).
- `estimates.py` computes the comparisons from the root README's [How we evaluate](../../README.md#how-we-evaluate).
- `jvm_check.py` is `fuzzer-jvm-check`, the check from the root README's [Checking on the JVM](../../README.md#checking-on-the-jvm).
- `evaluate.py` is `fuzzer-evaluate`. It also names the files of an evaluation, and `figures.py` reads them by those names.
- `figures.py` is `fuzzer-figures`. For the coverage curves it fuzzes two methods again, with `--seeds` seeds. `tables.py` writes the tables from the same numbers.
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
