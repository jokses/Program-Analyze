import argparse
import contextlib
import json
import random
import sys
import time
from dataclasses import asdict, dataclass, replace
from enum import StrEnum

import dynamic

import jpamb
import jvm


class Version(StrEnum):
    RANDOM = "random"
    INSTRUCTION = "instruction"
    RANGE = "range"


# Why a version stopped, or crash when the analysis or the interpreter failed.
class Stop(StrEnum):
    FULL_INSTRUCTION_COVERAGE = "full instruction coverage"
    UPPER_BOUND = "ranges meet the upper bound"
    TARGETS = "targets reached"
    NO_PARAMETERS = "no parameters"
    NO_NEW_COVERAGE = "no new coverage"
    MAX_RUNS = "max runs"
    CRASH = "crash"


MAX_RUNS = 100_000
MAX_RUNS_SINCE_NEW = 1_000
# A run with more steps than this has the outcome "*".
MAX_STEPS = 1_000


INVOKES = (jvm.InvokeStatic, jvm.InvokeVirtual, jvm.InvokeSpecial, jvm.InvokeInterface)


# The fuzzed method and the case methods it calls, also through other calls.
def methods_reached(
    bc: jpamb.Bytecode, methodid: jvm.AbsMethodID
) -> set[jvm.AbsMethodID]:
    methods = {methodid}
    todo = [methodid]
    while todo:
        for opcode in bc.getmethod(todo.pop()).opcodes:
            if isinstance(opcode, INVOKES):
                callee = opcode.method
                in_cases = callee.classname.dotted().startswith("jpamb.cases")
                if in_cases and callee not in methods:
                    methods.add(callee)
                    todo.append(callee)
    return methods


# A range of Trace.ranges with pc.encode() in place of the pc, as in the JSON rows.
type EncodedRange = tuple[str, int, int, int]


@dataclass(frozen=True)
class Result:
    method: str
    version: str
    seed: int
    split: str = ""
    # Only with an upper bound from the interval analysis.
    domain: str = ""
    runs: int = 0
    cpu_seconds: float = 0.0
    stop_reason: str = ""
    # The run that last gave new coverage.
    last_new_run: int = 0
    outcomes: tuple[str, ...] = ()
    instructions: tuple[str, ...] = ()
    ranges: tuple[EncodedRange, ...] = ()
    kept_inputs: tuple[str, ...] = ()
    # Only with an upper bound from the interval analysis.
    analysis_seconds: float = 0.0
    upper_bound_size: int | None = None
    upper_bound_not_covered: int | None = None
    # Ranges the fuzzer reached that the upper bound rules out. Any of them means the
    # upper bound is wrong.
    outside_upper_bound: tuple[EncodedRange, ...] = ()
    # The run that first reached each target, for the targets that were reached.
    target_runs: tuple[tuple[EncodedRange, int], ...] = ()
    error: str | None = None


def fuzz(
    bc: jpamb.Bytecode,
    methodid: jvm.AbsMethodID,
    *,
    version: Version,
    seed: int,
    split: str,
    upper_bound: frozenset | None = None,
    max_runs_since_new: int = MAX_RUNS_SINCE_NEW,
    targets: frozenset = frozenset(),
    covered_after: list[int] | None = None,
) -> Result:
    # covered_after, when given, gets the number of covered ranges after each run,
    # for the coverage curves of fuzzer-figures.
    # The same method, version and seed give the same inputs.
    rand = random.Random(f"{methodid.encode()}|{version}|{seed}")
    method = bc.getmethod(methodid)
    params = list(methodid.extension.params)
    # The split points are where the ranges change so they are tried first too, like
    # c - 1 and c + 1 next to c with --split boundary-ranges.
    # Source: Andersen et al., "Fuzz Smarter, Not Harder", PPPA'24 volume 1, section 2.
    points = dynamic.split_points(dynamic.comparisons_in_method(methodid), split)
    ints = sorted(dynamic.ints_in_method(method) | set(points))
    ints = [value for value in ints if dynamic.INT_MIN <= value <= dynamic.INT_MAX]
    strings = dynamic.strings_in_method(method)
    first_codes = [b""] + [
        dynamic.constant_code(params, constant) for constant in [*ints, *strings]
    ]
    dictionary = dynamic.Dictionary(tuple(ints), tuple(strings))
    corpus = dynamic.Corpus(params, rand, tokens=dictionary.tokens())
    reached = methods_reached(bc, methodid)
    all_instructions = sum(len(bc.getmethod(callee).opcodes) for callee in reached)

    instructions = set()
    ranges = set()
    seen = set()
    outcomes = set()
    runs = 0
    last_new_run = 0
    target_runs = {}
    start = time.process_time()
    while True:
        if first_codes:
            code = first_codes.pop(0)
        elif version == Version.RANDOM:
            code = None
        else:
            code = corpus.next()
        if code is None:
            input = dynamic.fuzz_input(rand, methodid, dictionary)
        else:
            input = corpus.fuzz_input(code)

        trace = dynamic.run(bc, methodid, input, max_steps=MAX_STEPS, split=split)
        runs += 1
        outcomes.add(trace.outcome)
        instructions |= trace.instructions
        ranges |= trace.ranges
        if covered_after is not None:
            covered_after.append(len(ranges))
        for target in targets & trace.ranges:
            target_runs.setdefault(target, runs)
        if version == Version.INSTRUCTION:
            coverage = trace.instructions
        else:
            coverage = trace.instructions | trace.ranges
        if not coverage <= seen:
            last_new_run = runs
            seen |= coverage
        if version != Version.RANDOM and code is not None:
            corpus.add(code, coverage)

        covered = {pc for pc in instructions if pc.method in reached}
        upper_bound_covered = upper_bound is not None and upper_bound <= ranges
        if version == Version.INSTRUCTION and len(covered) == all_instructions:
            reason = Stop.FULL_INSTRUCTION_COVERAGE
        elif version == Version.RANGE and upper_bound_covered:
            reason = Stop.UPPER_BOUND
        elif targets and len(target_runs) == len(targets):
            reason = Stop.TARGETS
        elif not params:
            # Without parameters every run is the same.
            reason = Stop.NO_PARAMETERS
        elif runs - last_new_run >= max_runs_since_new:
            reason = Stop.NO_NEW_COVERAGE
        elif runs >= MAX_RUNS:
            reason = Stop.MAX_RUNS
        else:
            continue

        reached_targets = sorted(
            (encode_range(target), run) for target, run in target_runs.items()
        )
        return Result(
            method=methodid.encode(),
            version=version,
            seed=seed,
            split=split,
            runs=runs,
            cpu_seconds=round(time.process_time() - start, 3),
            stop_reason=reason,
            last_new_run=last_new_run,
            outcomes=tuple(sorted(outcomes)),
            instructions=tuple(sorted(pc.encode() for pc in instructions)),
            ranges=encode_ranges(ranges),
            kept_inputs=tuple(
                corpus.fuzz_input(code).encode() for code in corpus.interesting
            ),
            upper_bound_size=None if upper_bound is None else len(upper_bound),
            upper_bound_not_covered=None
            if upper_bound is None
            else len(upper_bound - ranges),
            outside_upper_bound=()
            if upper_bound is None
            else encode_ranges(ranges - upper_bound),
            target_runs=tuple(reached_targets),
        )


def encode_range(range_) -> EncodedRange:
    pc, *rest = range_
    return (pc.encode(), *rest)


def encode_ranges(ranges: set) -> tuple[EncodedRange, ...]:
    return tuple(sorted(encode_range(range_) for range_ in ranges))


def all_methods(suite: jpamb.Suite, *, eff: jpamb.Effect) -> list[jvm.AbsMethodID]:
    methods = {case.methodid.encode(): case.methodid for case in suite.cases(eff=eff)}
    return [methods[name] for name in sorted(methods)]


# The options fuzzer and fuzzer-extension share, and the methods they choose.
# domains are the names of the interval analysis' domains and the first is the default.
def parse_methods(parser: argparse.ArgumentParser, domains: tuple[str, ...] = ()):
    parser.add_argument(
        "methods",
        nargs="*",
        help="the methods, like 'jpamb.cases.Simple.assertFalse:()V'",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="fuzz every method in target/stats/cases.txt",
    )
    parser.add_argument(
        "--seeds", type=int, default=10, help="how many seeds each version runs"
    )
    parser.add_argument(
        "--split",
        choices=["three-ranges", "boundary-ranges"],
        default="three-ranges",
        help="how the split points cut the values into ranges",
    )
    if domains:
        parser.add_argument(
            "--domain",
            choices=domains,
            default=domains[0],
            help="the abstract domain the analysis combines with the intervals",
        )
    parser.add_argument(
        "--out",
        help="write the JSON lines to this file instead of stdout",
    )
    args = parser.parse_args()
    suite, eff = jpamb.setup()
    if args.all:
        methods = all_methods(suite, eff=eff)
    else:
        methods = [jvm.AbsMethodID.decode(name) for name in args.methods]
    return args, jpamb.Bytecode(suite, eff, {}), methods


# upper_bound_of(bc, methodid, split, domain) gives the ranges the interval analysis can
# reach, in the format of Trace.ranges. The analysis passes it in because it depends
# on the fuzzer.
def main(upper_bound_of=None, domains: tuple[str, ...] = ()):
    stop = (
        "The range version stops when it has covered the upper bound."
        if upper_bound_of
        else "Without an upper bound, the range version stops only after"
        f" {MAX_RUNS_SINCE_NEW:,} runs with nothing new or {MAX_RUNS:,} runs in total."
    )
    parser = argparse.ArgumentParser(
        description="Fuzz methods with the versions and write one JSON line for"
        f" each method, version and seed. {stop}"
    )
    parser.add_argument(
        "--versions",
        default=",".join(Version),
        help="the versions to run, separated by commas",
    )
    args, bc, methods = parse_methods(parser, domains)
    try:
        versions = [Version(name) for name in args.versions.split(",")]
    except ValueError:
        parser.error(f"--versions takes {','.join(Version)}, got {args.versions}")
    domain = args.domain if domains else ""

    # Absolute menace of a loop composition as this would never ever be acceptable
    # theoretically but it works practically.
    with open(args.out, "w") if args.out else contextlib.nullcontext(sys.stdout) as out:
        for methodid in methods:
            upper_bound = None
            analysis_seconds = 0.0
            analysis_error = None
            if upper_bound_of is not None:
                start = time.process_time()
                try:
                    upper_bound = frozenset(
                        upper_bound_of(bc, methodid, args.split, domain)
                    )
                except Exception as error:
                    analysis_error = error
                analysis_seconds = round(time.process_time() - start, 3)
            for version in versions:
                for seed in range(args.seeds):
                    # When the analysis fails every version crashes, so all versions
                    # are compared on the same methods.
                    error = analysis_error
                    if error is None:
                        try:
                            result = fuzz(
                                bc,
                                methodid,
                                version=version,
                                seed=seed,
                                split=args.split,
                                upper_bound=upper_bound,
                            )
                            result = replace(
                                result, domain=domain, analysis_seconds=analysis_seconds
                            )
                        except Exception as crash:
                            # The interpreter and fuzz_input raise on what they do not
                            # support.
                            error = crash
                    if error is not None:
                        result = Result(
                            method=methodid.encode(),
                            version=version,
                            seed=seed,
                            split=args.split,
                            domain=domain,
                            stop_reason=Stop.CRASH,
                            error=repr(error),
                        )
                    out.write(json.dumps(asdict(result)) + "\n")
                    out.flush()
                    print(
                        f"{result.method} {version} {seed}: {result.stop_reason}",
                        file=sys.stderr,
                    )
