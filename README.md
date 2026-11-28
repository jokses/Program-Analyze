# Knowing When to Stop Fuzz Testing using Interval Coverage

DTU 02242 Program Analysis

This project uses [Java Program Analysis Micro Benchmarks (JPAMB)](https://github.com/kalhauge/jpamb). 

JPAMB is a suite of small Java methods, in this project described as *cases*. For each case it lists inputs and the outcome each input gives: `ok`, `divide by zero`, `assertion error`, `out of bounds`, `null pointer`, or `*` when the method does not terminate.

A fuzzer tests a method by running it on many inputs and keeping the inputs that do something new. We want our fuzzer to stop when nothing new can be found. An interval analysis of the method tells it which ranges of values are possible, and the fuzzer stops when it has seen all of them.

## Install

Run these, and every other command in this README and the package READMEs, from the root of the repository. They need [uv](https://docs.astral.sh/uv/) which takes Python 3.13 from `.python-version`. On Windows the second line would be `.jpamb-eval\Scripts\Activate.ps1`. JPAMB's [setup guide](docs/setup.md) describes what Windows and WSL need.

```bash
uv venv --no-project --clear --prompt jpamb-eval .jpamb-eval
source .jpamb-eval/bin/activate
uv pip install --editable . --editable solutions/fuzzer --editable solutions/static
uv pip install --group solutions/fuzzer/pyproject.toml:dev --group solutions/static/pyproject.toml:dev
```

## The idea

### Ranges

A usual fuzzer counts which instructions it has run. Ours also records which *range* a value falls in at each comparison, division and array access. The ranges are cut at the *split points*: 0 and the constants the method compares with. The option `--split` decides how the split points cut the values, and we call its two settings, `three` and `boundary`, the *splits*. With `three`, the default, `n != 32` gives three ranges: below 32, exactly 32 and above 32. With `boundary`, the values next to each split point, here 31 and 33, also get their own range. An input that reaches a new range is kept, even when it runs no new instruction.

### The bound

Before fuzzing, an interval analysis works out which ranges each value can have. The analysis over-approximates. A range it rules out cannot happen, but a range it allows may still never happen. The ranges it allows are the *bound*. When the fuzzer has covered every range in the bound, it stops. A covered range outside the bound would show that the analysis is wrong, and every run checks for that.

The analysis combines the intervals with one more abstract domain, picked with `--domain`. The default, `sets`, keeps a value as several intervals, so after `n != 0` it knows that n is not 0, which a single interval cannot express. `outliers` keeps values far from the rest as single points, and `signs` keeps the sign of each value.

### Three versions

All three run in the same interpreter, so one run is the same work in each.
- `random` tries random inputs.
- `instruction` keeps the inputs that run a new instruction and mutates them. It stops at *full instruction coverage*, when it has run every instruction of the method and of every case method it calls.
- `range` keeps the inputs that run a new instruction or reach a new range. It stops when it has covered the bound.

Each version first tries the empty input, the method's constants and its split points. Each also stops after 1,000 runs with nothing new, or after 100,000 runs in total.

### When ranges stay uncovered

Some ranges in the bound stay uncovered, because few inputs reach them. `fuzzer-extension` tries four ways to reach each of them:
- Going backwards (`backwards`) follows the run of a kept input from the range back to the input values that lead there.
- The binary search (`binary_search`) from "Fuzz Smarter, Not Harder" (PPPA'24) halves the interval of one int parameter as long as the analysis still says the range is reachable.
- The combined way (`combined`) goes backwards first and then uses the binary search.
- Fuzzing longer (`longer`) allows ten times as many runs without anything new.

### Checking on the JVM

`fuzzer-jvm-check` runs every input the fuzzer kept again on the JVM, with *the agent*: an instrumentation agent in [`solutions/bytecode`](solutions/bytecode) that records the int values at each comparison and division. The check compares the JVM's outcome with our interpreter's, and every divisor the JVM sees with the bound.

## Quick check

```bash
python -m pytest solutions/fuzzer/tests solutions/static/tests
fuzzer-with-bound 'jpamb.cases.Dependent.divisionLoop:(I)V' --seeds 1 --out divisionLoop.jsonl
fuzzer-checks divisionLoop.jsonl
fuzzer-extension 'jpamb.cases.Dependent.divisionLoop:(I)V' --seeds 1
```

All four commands take a few seconds. `fuzzer-with-bound` fuzzes `divisionLoop` with the three versions and the bound, and `fuzzer-checks` prints one line for each version, with how much of the bound it covered. The `range` version covers more of the bound than the other two, but no version finds the assertion error in `divisionLoop`. The error needs n == 32 at the assertion, and few inputs give that. `fuzzer-extension` reaches it by going backwards from the assertion.

## How we evaluate

Each version fuzzes each method 10 times, each time with another random seed, in both splits. Before the first run, our project proposal fixed three hypotheses. We expected the `range` version to stop earlier than `instruction` on methods with unreachable code, and to reach ranges that `instruction` misses on methods where `instruction` reaches full instruction coverage. We also expected the bound to hold, so that no version covers a range outside it.

We compare the versions method by method. The 10 seeds on one method are repetitions, and seed 3 of one version has nothing to do with seed 3 of another, since each version draws its own inputs. On each method we take the mean of the runs on a log scale, because the number of runs is right-skewed. We then average the differences between two versions over the methods and give a 95% t-interval, for example for how many times fewer runs `range` needs. A Mann–Whitney test on each method, with Holm's correction for testing many methods, checks the same without assuming a normal distribution. When we see something zero times, such as a covered range outside the bound, we give a 95% upper bound on its rate.

The proposal also fixed one-sided sign tests that pair the seeds of two versions by number. `fuzzer-results` still prints them, but since those seeds are not related, the comparison method by method is the one we rely on.

Runs crash on some cases, and the evaluation leaves those methods out. The cases in `Randomness` take a `Smith`, a JPAMB interface that draws random bits, and our interpreter cannot give one as input. The cases in `Strings`, `CWE470` and `CWE502` use string methods like `startsWith`, the instruction `invokedynamic` or arrays of objects, which our interpreter does not support.

## Running the evaluation

`fuzzer-evaluate` runs a whole evaluation of both splits at once, and `fuzzer-figures` then draws the paper's figures as PDF and writes its tables as LaTeX:

```bash
fuzzer-evaluate
fuzzer-figures results/2026-11-28-2ae1482
```

`fuzzer-evaluate` writes into a folder named after the day it started and the commit it ran on, here 28 Nov 2026 and commit `2ae1482`. Since the name says which code the results come from, it refuses to start while a tracked file outside `results/` has changes that are not committed. It needs the agent, built as described in the [fuzzer README](solutions/fuzzer/README.md#building-the-agent). Run it again with `--domain outliers` or `--domain signs` to evaluate another domain. `fuzzer-figures` draws the default domain, `sets`. On the same day and commit, it writes into the same folder. The [static README](solutions/static/README.md#the-files-of-an-evaluation) describes the files in the folder and what the summary says.

On one machine, `fuzzer-with-bound` took 27 minutes per split, `fuzzer-extension` 64 to 66 minutes and `fuzzer-jvm-check` 13 to 22 minutes.

## Structure

The course's [project page](https://courses.compute.dtu.dk/02242/project.html) gives each technique a code. The below table shows where we implement each one:

| Code | Technique | Where |
|---|---|---|
| ISY | Syntactic analysis | [`solutions/syntactic`](solutions/syntactic), which writes each method's constants and split points to `constants.json` |
| ICF | Coverage-based fuzzing | [`fuzzer.py`](solutions/fuzzer/src/fuzzer.py) and the interpreter [`dynamic.py`](solutions/fuzzer/src/dynamic.py) |
| IBA | Unbounded static analysis | [`unbounded.py`](solutions/static/src/unbounded.py) |
| NAB | Integrate abstractions | `absIntervals.py`, `absIntervalSets.py`, `absOutliers.py` and `absSigns.py` in [`solutions/static/src`](solutions/static/src) |
| NAN | Integrate analyses | [`evaluation.py`](solutions/static/src/evaluation.py) and [`extension.py`](solutions/static/src/extension.py) |
| NIN | Bytecode instrumentation | [`InstrumentationAgent.java`](solutions/bytecode/InstrumentationAgent.java), run by [`jvm_agent.py`](solutions/fuzzer/src/jvm_agent.py) and [`jvm_check.py`](solutions/static/src/jvm_check.py) |
| EST | Statistical analysis | `results.py`, `estimates.py`, `figures.py` and `tables.py` in [`solutions/static/src`](solutions/static/src) |
| EXB | Extend the benchmark suite | `Loops.java`, `MagicConstants.java`, and `arraySumIsLargeInt`, `arrayIndexValue` and `arrayLoop` in `Arrays.java`, in [`cases/jpamb/cases`](cases/jpamb/cases) |

`solutions/solutions-*` and `solutions/basic` hold the course exercises and are not part of the project.

## Continuous integration

GitHub Actions runs two workflows on every push and pull request. [`fuzzer.yml`](.github/workflows/fuzzer.yml) runs `ruff check` on our two packages, and their tests on Ubuntu and Windows. [`test.yml`](.github/workflows/test.yml) comes from JPAMB and runs JPAMB's health check and tests on both systems. On Ubuntu it also compiles the cases with `jpamb build` and fails if that changes any committed file.

## Changing the cases

After a change to the cases, rebuild `target/` with `jpamb build`, which needs Docker, and commit it with the change. Then write `solutions/syntactic/constants.json` again with `python solutions/syntactic/src/syntactic_constants.py --all --out solutions/syntactic/constants.json`.

## Documentation

- The [fuzzer README](solutions/fuzzer/README.md)
- The [static README](solutions/static/README.md)
- JPAMB's [setup guide](docs/setup.md), [benchmark rules](docs/rules.md) and [guide to extending the benchmark](docs/extending-jpamb.md)

# JPAMB: Java Program Analysis Micro Benchmarks

JPAMB is a collection of small Java programs with various behaviors (crashes, infinite loops, and normal completion).
Your task is to build a program analysis tool that can predict what will happen when these programs run.
This benchmark is centered around Java methods with @Case annotations.
Your analyzer is given a method, but no input or annotations. The `@Case` annotations specify every possible outcome your analyzer is tested against.
Consider the following method:

```java
@Case("(false) -> assertion error")
@Case("(true) -> ok")
public static void assertBoolean(boolean shouldFail) {
    assert shouldFail;
}
```

`assertBoolean` has two known outcomes.
If given `false`, it throws an `assertion error`.
If given `true`, it finishes normally (`ok`).
The goal of the analysis is to predict which behaviors can happen in the method (e.g., `ok` and `assertion error`) without predicting behaviors that cannot happen (e.g., `divide by zero`).

## Getting Started

To get started with this repository, follow the following guides:

- First read and follow the [Setup](docs/setup.md) section.
- Then, consult the [Rules](docs/rules.md) section.
- To get inspired you can take a look at the [Partial Solutions](solutions/). They
  are written in Python so to run them check out the [Python](docs/python.md) section.
- To test a (concrete or abstract) interpreter, take a look at the [Interpret](docs/interpret.md) section.
- To figure out how to extend the benchmark suite consult the [Extending The Benchmark Suite](docs/extending-jpamb.md) section.

## Supported Languages

You can write your analysis in any language you like, however, we have bindings
for Python, which makes it easier to work with the bytecode.

The downside is that running Python applications is a little bit harder.
To effectively do that please consult the [Python](docs/python.md) section.

## Quick Links

- **[uv documentation](https://docs.astral.sh/uv/)** - Python package manager we use
- **[Tree-sitter Java](https://tree-sitter.github.io/tree-sitter/using-parsers)** - For parsing Java source code
- **[JVM2JSON codec](https://github.com/kalhauge/jvm2json/blob/main/CODEC.txt)** - Understanding bytecode format
- **[Visual Studio Build Tools](https://visualstudio.microsoft.com/downloads/#build-tools-for-visual-studio-2022)** - Windows C++ compiler
- **[JPAMB GitHub Issues](https://github.com/kalhauge/jpamb/issues)** - Get help if stuck
