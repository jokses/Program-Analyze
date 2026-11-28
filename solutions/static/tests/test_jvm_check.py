from pathlib import Path

import dynamic
import fuzzer
from jvm_check import agent_records

import jpamb

REPO = Path(__file__).resolve().parents[3]


# The check compares the ranges the agent sees with the upper bound and with the
# ranges our interpreter covered, so the agent must record operands only at
# instructions where the interpreter records ranges.
def test_agent_records_only_where_the_interpreter_records_ranges():
    suite = jpamb.Suite.from_workdir(REPO)
    eff = jpamb.Effect(None)
    bc = jpamb.Bytecode(suite, eff, {})
    recorded = 0
    for methodid in fuzzer.all_methods(suite, eff=eff):
        for opcode in bc.getmethod(methodid).opcodes:
            if agent_records(opcode):
                recorded += 1
                assert dynamic.operands(opcode, [0, 0]), opcode
    assert recorded
