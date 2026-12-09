"""Pixel permutations with an additive color and Euclidean motion objective."""

from dataclasses import dataclass

@dataclass(frozen=True)
class Options:
    motion_weight: float = 0.10
    sweeps: int = 8
    seed: int = 12345
    close_loop: bool = False
    initializer: str = "tiled"


COLOR_SCALE = 3 * 255.0 ** 2


def fit(source, targets, options=Options()):
    from solvers import multiscale, tiled
    modules = {"multiscale": multiscale, "tiled": tiled}
    if options.initializer not in modules:
        raise ValueError("unknown initializer")
    config = vars(options).copy()
    del config["initializer"]
    return modules[options.initializer].solve(source, targets, config)


def solve(source, targets, config):
    """Shared benchmark entry point, referenced as nailify_solver:solve."""
    return fit(source, targets, Options(seed=config.seed))


def sequential(source, targets, config):
    """Ablation using this solver's objective and initialization alone."""
    return fit(source, targets, Options(sweeps=0, seed=config.seed))
