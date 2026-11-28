import fuzzer
from unbounded import DOMAINS, RangeCoverageOracle


def upper_bound_of(bc, methodid, split, domain):
    return RangeCoverageOracle.build(bc, methodid, split, domain).upper_bound


# The fuzzer's command line, but with the interval analysis as the upper bound.
def main():
    fuzzer.main(upper_bound_of=upper_bound_of, domains=tuple(DOMAINS))
