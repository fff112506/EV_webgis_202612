"""Single constrained fit with a real global prior and static fallback."""

import numpy as np

RIDGE = 1.0
MAX_ITER = 2500
TOL = 1e-8


def simplex(a):
    ordered = np.sort(a, axis=-1)[..., ::-1]
    offset = ((ordered.cumsum(-1) - 1) / np.arange(1, 25)).max(-1, keepdims=True)
    return np.maximum(a - offset, 0)


def solve(x, p, q, prior, ridge):
    gram = x.T @ (q[:, None] * x) + ridge * np.eye(4)
    rhs = (x.T @ (q[:, None] * p.reshape(len(x), 48))).reshape(4, 2, 24) + ridge * prior
    step = 1 / np.linalg.eigvalsh(gram)[-1]
    t = np.tile(prior, (4, 1, 1))
    for _ in range(MAX_ITER):
        new = simplex(t - step * (np.einsum("ij,jdh->idh", gram, t) - rhs))
        if np.max(abs(new - t)) < TOL:
            return new
        t = new
    return None


def diagnostics(x):
    centered = x - x.mean(0)
    norms = np.linalg.norm(centered, axis=0)
    z = centered / np.maximum(norms, 1e-12)
    rank = int(np.linalg.matrix_rank(x))
    condition = float(np.linalg.cond(x)) if rank == 4 else None
    return dict(
        rank=rank,
        correlation=(z.T @ z).tolist(),
        constant=(norms < 1e-12).tolist(),
        support=(x >= 0.1).sum(0).tolist(),
        condition=condition
        if condition is not None and np.isfinite(condition)
        else None,
    )


def valid_weights(t, shape):
    return (
        t is not None
        and np.shape(t) == shape
        and np.isfinite(t).all()
        and np.min(t) >= 0
        and np.allclose(t.sum(-1), 1, atol=TOL, rtol=0)
    )


def fit(samples, x, groups):
    state = dict(
        model_type="M0",
        dynamic_supported=False,
        curves=None,
        global_curve=None,
        scale=None,
        diagnostics=dict(rank=None, condition=None, support=[0] * 4),
        fit_status="skipped",
        fallback="no_eligible_profiles",
        weights_valid=None,
    )
    if not samples:
        return state
    p, rates, n, days = map(np.array, zip(*(samples[i] for i in sorted(samples))))
    _, inv, size = np.unique(groups, return_inverse=True, return_counts=True)
    q = np.log1p(n) * np.sqrt(np.minimum(days, 365)) / size[inv]
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        q /= q.mean()
        prior = np.average(p, axis=0, weights=q)
        scale = np.average(rates / rates.mean(1, keepdims=True), axis=0, weights=q)
    if not (
        valid_weights(prior, (2, 24)) and np.isfinite(scale).all() and np.min(scale) > 0
    ):
        return dict(state, fallback="invalid_global_profile", weights_valid=False)
    state.update(
        model_type="M1",
        dynamic_supported=True,
        global_curve=prior,
        scale=scale,
        curves=np.tile(prior, (4, 1, 1)),
        weights_valid=True,
    )
    try:
        if not np.isfinite(x).all() or np.min(x) < 0:
            return dict(state, fallback="invalid_features")
        info = diagnostics(x)
        state["diagnostics"] = info
        covered = x.sum(1) > 0
        if covered.sum() < 4 or len(set(groups[covered])) < 3:
            return dict(state, fallback="insufficient_sites_or_groups")
        if min(info["support"]) < 2 or info["rank"] < 4:
            return dict(state, fallback="insufficient_support_or_rank")
        if info["condition"] is None or info["condition"] > 100:
            return dict(state, fallback="ill_conditioned")
        with np.errstate(invalid="raise", over="raise", divide="raise"):
            t = solve(x, p, q, prior, RIDGE)
        if t is None:
            return dict(state, fallback="nonconvergence", fit_status="iteration_limit")
        if not valid_weights(t, (4, 2, 24)):
            return dict(state, fallback="invalid_weights", fit_status="invalid")
    except (ArithmeticError, ValueError, RuntimeError, np.linalg.LinAlgError):
        return dict(state, fallback="numerical_failure", fit_status="failed")
    return dict(state, model_type="M2", curves=t, fallback=None, fit_status="converged")
