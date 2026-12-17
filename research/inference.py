"""Participant-level paired statistics. Fixed seeds keep reports reproducible."""
from itertools import product
from random import Random
from statistics import mean

SEED = 20261217


def scores(sus, tlx):
    # TLX performance is supplied as poor performance (high = worse).
    if (len(sus) != 10 or len(tlx) != 6
            or any(x is not None and (type(x) is not int or not 1 <= x <= 5) for x in sus)
            or any(x is not None and (type(x) not in (int,float) or not 0 <= x <= 100) for x in tlx)):
        raise ValueError('无效量表')
    usability = None if None in sus else 2.5 * sum(
        x - 1 if i % 2 == 0 else 5 - x for i,x in enumerate(sus))
    return usability, None if None in tlx else mean(tlx)


def holm(values):
    """Step-down adjustment across the available two-sided tests."""
    result = [None] * len(values)
    ordered = sorted((p,i) for i,p in enumerate(values) if p is not None)
    high = 0
    for j,(p,i) in enumerate(ordered):
        high = max(high, min(1., p * (len(ordered)-j)))
        result[i] = high
    return result


def paired(differences):
    d = sorted(differences)
    n = len(d)
    out = dict(n=n, delta=mean(d) if d else None, ci=None, p=None, method=None)
    if n < 2:
        return out
    rng = Random(SEED)
    sample = sorted(sum(rng.choices(d,k=n))/n for _ in range(4000))
    out['ci'] = [sample[99], sample[3899]]
    threshold = abs(sum(d)) - 1e-12
    # Zero differences have no effect on the sign-flip distribution.
    magnitudes = [abs(x) for x in d if x]
    k = len(magnitudes)
    if k <= 15:
        extreme = sum(abs(sum(x*s for x,s in zip(magnitudes,signs))) >= threshold
                      for signs in product((-1,1), repeat=k))
        out.update(p=extreme / (2**k), method='exact')
    else:
        rng = Random(SEED)
        extreme = sum(abs(sum(x if rng.getrandbits(1) else -x for x in magnitudes)) >= threshold
                      for _ in range(9999))
        out.update(p=(1+extreme)/10000, method='mc')
    return out
