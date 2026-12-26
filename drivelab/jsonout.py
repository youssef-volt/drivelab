"""JSON written at the precision a second machine can reproduce.

Every number in `results/` is compared byte for byte by CI, in a fresh clone. A double carries about
sixteen significant digits and two machines disagree in the last one or two of them: the same fit on
the same pinned data gave a residual of 13614.870184901663 here and 13614.870184901665 on a CI
runner, and a winding temperature of 130.26648259522935 against 130.26648259523. That is not a
difference in the measurement, it is a difference in the order the CPU added the same numbers, and
committing it asked a fresh clone to reproduce the last bit of somebody's processor.

So everything written into `results/` goes through here and is rounded to twelve significant digits.
Twelve is four digits more than any number in this repository means, and it is the precision the two
machines agree on. The rounding is applied on the way out, never to the numbers the code computes
with.
"""
import json

#: significant digits kept in every float written to results/
SIG = 12


def round_floats(obj, sig=SIG):
    """Round every float inside ``obj`` to ``sig`` significant digits."""
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        if obj != obj or obj in (float("inf"), float("-inf")):
            return obj
        return float("%.*g" % (sig, obj))
    if isinstance(obj, dict):
        return {k: round_floats(v, sig) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [round_floats(v, sig) for v in obj]
    return obj


def dumps(obj, **kwargs):
    return json.dumps(round_floats(obj), **kwargs)


def dump(obj, fh, **kwargs):
    return json.dump(round_floats(obj), fh, **kwargs)
