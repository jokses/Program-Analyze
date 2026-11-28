from dataclasses import replace
from pathlib import Path

import pytest
from fuzzer import Version, fuzz, methods_reached

import jpamb
import jvm

REPO = Path(__file__).resolve().parents[3]

CYCLE = {
    "callsCallCycle:(II)I",
    "callsCallCycleNext:(II)I",
    "callsCallCycleFork:(II)I",
    "callsCallCycleLoop:(II)I",
    "boundSize:(I)I",
}


# callsBowtie also calls AssertionError.<init>, and the calls from callsCallCycle
# go through four other methods and back to it.
@pytest.mark.parametrize(
    ("method", "reached"),
    [
        (
            "callsBowtie:(II)I",
            {
                "callsBowtie:(II)I",
                "bowtieLeft:(II)I",
                "bowtieRight:(II)I",
                "bowtieLeftBack:(II)I",
                "bowtieRightBack:(II)I",
            },
        ),
        ("callsCallCycle:(II)I", CYCLE),
    ],
)
def test_methods_reached_follows_every_call_into_case_methods_only(method, reached):
    bc = jpamb.Bytecode(jpamb.Suite.from_workdir(REPO), jpamb.Effect(None), {})
    methodid = jvm.AbsMethodID.decode(f"jpamb.cases.Calls.{method}")
    called = methods_reached(bc, methodid)
    assert {
        callee.encode().removeprefix("jpamb.cases.Calls.") for callee in called
    } == reached


# The same method, version and seed give the same runs, which the evaluation's
# seeds rely on. Only the CPU time may differ.
@pytest.mark.parametrize("version", list(Version))
def test_fuzz_gives_the_same_result_for_the_same_seed(version):
    bc = jpamb.Bytecode(jpamb.Suite.from_workdir(REPO), jpamb.Effect(None), {})
    methodid = jvm.AbsMethodID.decode("jpamb.cases.Dependent.divisionLoop:(I)V")
    runs = [
        fuzz(bc, methodid, version=version, seed=3, split="three-ranges")
        for _ in range(2)
    ]
    assert replace(runs[0], cpu_seconds=0) == replace(runs[1], cpu_seconds=0)
