import argparse
import subprocess
from collections import defaultdict

import checks
import dynamic
import fuzzer
import jvm_agent
from unbounded import RangeCoverageOracle

import jpamb
import jvm
from jvm.state import PC

# A JVM run that takes longer than this is *, like a run over the interpreter's steps.
JVM_TIMEOUT = 5.0

# MAX_STEPS and MAX_ARRAY_SIZE stop our interpreter but not the JVM.
OUR_LIMITS = ("*", "out of memory")
# The agent records the index of a load from an array of int-like elements only.
AGENT_ARRAY_ELEMENTS = (jvm.Int, jvm.Boolean, jvm.Byte, jvm.Char, jvm.Short)
# The versions that keep inputs. random keeps none, so the JVM sees none of its runs.
KEEPING_VERSIONS = (fuzzer.Version.INSTRUCTION, fuzzer.Version.RANGE)


# The instructions where the agent records the int operands, numbered like
# dynamic.operands numbers them: both operands of an if and of an idiv or irem, the
# operand of an ifz and the index of an array load. The interpreter also records the
# index of an array store and of a load from an array of objects, which the agent
# does not.
def agent_records(opcode: jvm.Opcode) -> bool:
    match opcode:
        case jvm.If() | jvm.Ifz():
            return True
        case jvm.Binary(type=jvm.Int(), operant=jvm.BinaryOpr.Div | jvm.BinaryOpr.Rem):
            return True
        case jvm.ArrayLoad(type=element):
            return isinstance(element, AGENT_ARRAY_ELEMENTS)
        case _:
            return False


def opcode_at(bc, pc: PC) -> jvm.Opcode:
    return bc.getmethod(pc.method).opcodes[pc.offset]


# The ranges of the operands the agent saw in the methods our interpreter runs, cut
# at the split points the way the interpreter cuts them. The JVM also runs the static
# initializer of a class, which jpamb leaves out. The agent numbers the instructions
# of a method from 0 like jpamb does, so its index is our pc.
def observed_ranges(bc, observation, split: str, reached) -> set[tuple]:
    ranges = set()
    for (method, index, position), values in observation.values.items():
        pc = PC(jvm.AbsMethodID.decode(method), index)
        if pc.method not in reached:
            continue
        opcode = opcode_at(bc, pc)
        assert agent_records(opcode), f"The agent's {method} {index} is {opcode}"
        comparisons = dynamic.comparisons_in_method(pc.method)
        points = dynamic.split_points(set(comparisons), split)
        for value in set(values):
            low, high = dynamic.range_of(value, points)
            ranges.add((pc, position, low, high))
    return ranges


# The JVM prints an uncaught exception on stderr after Exception in thread "main",
# and jpamb.Runtime throws one for an exception it has no outcome for.
def java_exception(stderr: str) -> str:
    line = next(line for line in stderr.splitlines() if "Exception in thread" in line)
    _, _, exception = line.partition('" ')
    return exception


# The covered ranges of a row at the instructions the agent records, and how many of
# them the JVM saw for the row's kept inputs. For range every input that covers
# something new is kept, so its kept inputs should reach all of them. instruction
# keeps an input only for a new instruction, so its kept inputs may reach fewer.
def covered_on_jvm(bc, row, ranges_by_code) -> tuple[int, int]:
    covered = {
        tuple(encoded)
        for encoded in row["ranges"]
        if agent_records(opcode_at(bc, PC.decode(encoded[0])))
    }
    seen = set()
    for code in row["kept_inputs"]:
        seen |= ranges_by_code.get(code, set())
    return len(covered), len(covered & seen)


def main():
    parser = argparse.ArgumentParser(
        description="Run every input fuzzer-with-upper-bound kept again on the JVM, and"
        " compare each outcome with our interpreter's, each range the agent sees"
        " with the upper bound, and the ranges each run covered with those its kept"
        " inputs reach on the JVM."
    )
    parser.add_argument("runs", help="the JSON lines file of fuzzer-with-upper-bound")
    rows = checks.read_rows(parser.parse_args().runs)
    rows = [row for row in rows if row["stop_reason"] != fuzzer.Stop.CRASH]
    suite, eff = jpamb.setup()
    bc = jpamb.Bytecode(suite, eff, {})
    kept = defaultdict(set)
    for row in rows:
        kept[row["method"]].update(row["kept_inputs"])
    split, domain = checks.split_and_domain(rows)

    same = 0
    our_limits = 0
    differences = []
    # Why the JVM gave no outcome for an input, and the inputs.
    refused = defaultdict(list)
    seen = 0
    # The ranges outside the upper bound, each with the first input that reached it.
    outside = {}
    # The ranges the JVM saw for each kept input of each method, encoded like a row's.
    ranges_by_code = defaultdict(dict)
    for name, codes in sorted(kept.items()):
        methodid = jvm.AbsMethodID.decode(name)
        upper_bound = RangeCoverageOracle.build(bc, methodid, split, domain).upper_bound
        reached = fuzzer.methods_reached(bc, methodid)
        method_ranges = set()
        for code in sorted(codes):
            # jpamb writes the char ' as ''' which it cannot read back.
            try:
                input = jpamb.case.Input.decode(code)
            except ValueError:
                refused["jpamb cannot read the input back"].append(code)
                continue
            ours = dynamic.run(bc, methodid, input, max_steps=fuzzer.MAX_STEPS).outcome
            try:
                observation = jvm_agent.run_with_agent(
                    methodid, input, timeout_seconds=JVM_TIMEOUT
                )
            except subprocess.CalledProcessError as error:
                refused[java_exception(error.stderr)].append(code)
                continue
            if ours in OUR_LIMITS:
                our_limits += 1
            elif ours == observation.outcome:
                same += 1
            else:
                differences.append((name, code, ours, observation.outcome))
            ranges = observed_ranges(bc, observation, split, reached)
            for range_ in ranges - upper_bound:
                outside.setdefault(fuzzer.encode_range(range_), code)
            method_ranges |= ranges
            encoded = {fuzzer.encode_range(range_) for range_ in ranges}
            ranges_by_code[name][code] = encoded
        seen += len(method_ranges)
    ran = same + our_limits + len(differences)
    print(
        f"inputs run on the JVM {ran} | same outcome {same}"
        f" | over our limits {our_limits} | different {len(differences)}"
    )
    for difference in differences:
        print("  different:", *difference)
    for reason, codes in refused.items():
        print(f"no outcome from the JVM, {reason}: {len(codes)}, like {codes[0]!r}")
    print(f"ranges seen on the JVM {seen} | outside the upper bound {len(outside)}")
    for range_, code in sorted(outside.items()):
        print("  outside:", *range_, code)
    for version in KEEPING_VERSIONS:
        covered = reached = 0
        for row in rows:
            if row["version"] == version:
                counts = covered_on_jvm(bc, row, ranges_by_code[row["method"]])
                covered += counts[0]
                reached += counts[1]
        print(
            f"{version} covered ranges the agent sees, once per seed, {covered}"
            f" | reached on the JVM by the kept inputs {reached}"
        )
