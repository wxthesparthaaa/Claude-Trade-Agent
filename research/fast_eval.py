"""Run shipbar.evaluate for many ideas quickly. The verdict logic is shipbar.evaluate itself, unchanged; this only
collects every simulation it will ask for, computes each UNIQUE one once across all cores (LIVE's own runs are shared
by every idea), and then replays evaluate() from those results."""
import os, sys
for _v in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '1')          # one thread per worker process: no oversubscription
sys.path.insert(0, 'research')
from multiprocessing import Pool
import harness
import shipbar

WORKERS = max((os.cpu_count() or 2) - 2, 1)
DUMMY = dict(ret=0.0, cagr=0.0, mdd=0.1, orders=0)


def _key(u, p, a, b):
    return repr(sorted(u.items())), repr(p), a, b


def _job(job):
    u, p, a, b = job
    r = harness.simulate(u, p, a, b)
    return {k: r[k] for k in ('ret', 'cagr', 'mdd', 'orders')}


def run_all(ideas, live, pool):
    """ideas: {name: (grid, center)}. Returns {name: (ok, line)}."""
    cache, todo = {}, {}

    def lookup(u, p, a, b, record=False):
        k = _key(u, p, a, b)
        if k in cache:
            return cache[k]
        todo[k] = (dict(u), p, a, b)
        return DUMMY

    original, shipbar.simulate = shipbar.simulate, lookup
    try:
        while True:     # pass 1 collects; pass 2 collects the walk-forward OOS pick; the last pass has no misses
            todo.clear()
            out = {n: shipbar.evaluate(n, g, c, live=live) for n, (g, c) in ideas.items()}
            if not todo:
                return out
            keys = list(todo)
            for k, res in zip(keys, pool.imap(_job, [todo[k] for k in keys], chunksize=2)):
                cache[k] = res
    finally:
        shipbar.simulate = original
