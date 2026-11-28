# Fuzzer

This package holds the fuzzer, its interpreter and the code that runs one input on the JVM. The [root README](../../README.md) explains the idea and the terms used here.

## Running

`fuzzer` runs the three versions without the analysis, so the `range` version has no upper bound and stops only after 1,000 runs with nothing new or 100,000 runs in total. That makes it quick for trying a change to the fuzzer. `fuzzer-with-upper-bound` in [`solutions/static`](../static/README.md) runs the versions with the upper bound.

Fuzz one method with all three versions and 10 seeds, and print a summary:

```bash
fuzzer 'jpamb.cases.Arrays.arraySumIsLarge:([I)V' --out arraySumIsLarge.jsonl
fuzzer-checks arraySumIsLarge.jsonl
```

Fuzz every method in `target/stats/cases.txt` with one seed. This took about 2.5 minutes on our machine:

```bash
fuzzer --all --seeds 1 --out all.jsonl
fuzzer-checks all.jsonl
```

`--split boundary-ranges` picks the other split, `--versions range` runs only the `range` version, and `fuzzer --help` lists all the options.

`fuzzer` writes one JSON line for each method, version and seed: the number of runs, the CPU time, why the version stopped, the outcomes, the instructions and ranges it covered, and the inputs it kept.

`fuzzer-checks` prints one line for each method, split, domain and version, over all its seeds. `fuzzer` uses no domain, which is shown as `-`. A line has:

- the number of seeds, the median number of runs and the median CPU seconds. Under `fuzzer-with-upper-bound` the seconds of the `range` version include the analysis.
- how many seeds stopped for each reason.
- the outcomes JPAMB lists for the method that at least one seed missed, and how many seeds missed each. "(with *)" means that such a seed also hit the [step limit](#notes), so it might have found the outcome with more steps.
- with an upper bound, the median number of covered ranges out of the upper bound, and how many covered ranges lie outside the upper bound.

Before these lines it lists the methods a run crashes on, with the error. The root README's [How we evaluate](../../README.md#how-we-evaluate) says which cases these are.

## Building the agent

The agent is `solutions/bytecode/InstrumentationAgent.java`. It uses `java.lang.classfile`, so it needs JDK 24 or newer. Build it into `build/jvm/`:

```bash
mkdir -p build/jvm/classes
javac -d build/jvm/classes $(find cases solutions/bytecode -name '*.java')
printf 'Premain-Class: solutions.bytecode.InstrumentationAgent\n' > build/jvm/manifest.txt
(cd build/jvm/classes && jar cfm ../agent.jar ../manifest.txt solutions/bytecode/InstrumentationAgent*.class)
```

## Files

- `fuzzer.py` is `fuzzer`. It runs the three versions on a method and decides when each stops.
- `dynamic.py` is the interpreter, which also records the ranges. JPAMB runs it as `fuzzer-interpreter` and `fuzzer-analysis`. Its inputs follow the course notes on [selecting input](https://courses.compute.dtu.dk/02242/topics/dynamic-analysis.html#sec:selecting-inputs). `fuzz_input` draws a random value for each parameter (section 4.1), and half the time a constant of the method from its `Dictionary` instead (section 4.2). `Corpus` keeps the inputs that give new coverage and mutates them by changing, removing or appending a byte (section 4.3). As in [AFL's dictionaries](https://github.com/google/AFL/blob/master/dictionaries/README.dictionaries), it can also write a constant of the method into an input. `Draw` and `fuzz_type` are from JPAMB's [extra-fuzzer commit](https://github.com/kalhauge/jpamb/commit/7a7a36af695aae8638be4983e291d456d4eff277).
- `checks.py` is `fuzzer-checks`. `fuzzer-results`, `fuzzer-jvm-check` and `fuzzer-figures` read the JSON lines with its `read_rows`.
- `jvm_agent.py` runs one input on the JVM with the agent, and reads the values the agent writes to a file when the JVM exits. `fuzzer-jvm-check` in [`solutions/static`](../static/README.md) uses it.

## Notes

- A method without parameters gets one run, because every run would be the same.
- Arrays and strings get at most 8 elements.
- A run stops after 1,000 steps with the outcome `*`. We call this the step limit.
- A negative array size gives `negative array size`, and an array of more than 1,000,000 elements gives `out of memory`. JPAMB lists neither outcome.

## Tests

The tests run in the root README's [Quick check](../../README.md#quick-check). JPAMB also checks the interpreter and the analysis:

```bash
jpamb interpret fuzzer-interpreter
jpamb analyse fuzzer-analysis
```
