"""Grouped inner selection, constrained calibration and independent evaluation."""

from dataclasses import asdict, dataclass, replace

import numpy as np
from sklearn.model_selection import GroupKFold


@dataclass(frozen=True)
class Config:
    radius: int = 1000
    sigma: float = 0.5
    ridge: float = 1
    minimum: int = 100
    trust: bool = True
    normalize: bool = True


def candidates():
    # One-factor sensitivity around the initial configuration.
    base = Config()
    return [
        base,
        replace(base, radius=500),
        replace(base, radius=1500),
        replace(base, sigma=0),
        replace(base, sigma=1),
        replace(base, ridge=0.1),
        replace(base, ridge=10),
        replace(base, minimum=200),
        replace(base, trust=False),
        replace(base, normalize=False),
    ]


def simplex(a):
    ordered = np.sort(a, axis=-1)[..., ::-1]
    offset = ((ordered.cumsum(-1) - 1) / np.arange(1, 25)).max(-1, keepdims=True)
    return np.maximum(a - offset, 0)


def solve(x, p, q, prior, ridge):
    gram = x.T @ (q[:, None] * x) + ridge * np.eye(4)
    rhs = (x.T @ (q[:, None] * p.reshape(len(x), 48))).reshape(4, 2, 24) + ridge * prior
    step = 1 / np.linalg.eigvalsh(gram)[-1]
    t = np.tile(prior, (4, 1, 1))
    for _ in range(2500):
        new = simplex(t - step * (np.einsum("ij,jdh->idh", gram, t) - rhs))
        if np.max(abs(new - t)) < 1e-8:
            return new
        t = new
    return None


def diagnostics(x):
    centered = x - x.mean(0)
    norms = np.linalg.norm(centered, axis=0)
    z = centered / np.maximum(norms, 1e-12)
    rank = int(np.linalg.matrix_rank(x))
    return dict(
        rank=rank,
        correlation=(z.T @ z).tolist(),
        constant=(norms < 1e-12).tolist(),
        support=(x >= 0.1).sum(0).tolist(),
        condition=float(np.linalg.cond(x)) if rank == 4 else None,
    )


class Study:
    def __init__(self, profiles, ids, features, groups):
        self.ids = np.array(ids)
        self.groups = groups
        self.features = features
        self.p, self.rates, self.n, self.days = map(
            np.array, zip(*(profiles[i] for i in ids))
        )

    def fit(self, idx, c):
        idx = idx[self.n[idx] >= c.minimum]
        if not len(idx):
            return None
        _, inv, size = np.unique(
            self.groups[idx], return_inverse=True, return_counts=True
        )
        q = np.log1p(self.n[idx]) * np.sqrt(np.minimum(self.days[idx], 365)) / size[inv]
        if not c.trust:
            q = np.ones(len(idx))
        q /= q.mean()
        p = self.p[idx]
        rates = self.rates[idx]
        scale = np.average(rates / rates.mean(1, keepdims=True), axis=0, weights=q)
        if not c.normalize:
            # Fit daily volumes on a common scale then convert to shares.
            p = (
                p
                * rates[:, :, None]
                / np.average(rates, axis=0, weights=q)[None, :, None]
            )
        prior = np.average(p, axis=0, weights=q)
        x = self.features[c.radius, c.sigma][idx]
        info = diagnostics(x)
        reason = None
        t = None
        if info["rank"] < 4 or min(info["support"]) < 2:
            reason = "insufficient_support"
        elif info["condition"] > 100:
            reason = "ill_conditioned"
        else:
            t = solve(x, p, q, prior, c.ridge)
            if t is None:
                reason = "nonconvergence"
        return dict(
            global_curve=prior,
            scale=scale,
            curves=t if t is not None else np.tile(prior, (4, 1, 1)),
            fallback=reason,
            diagnostics=info,
            stations=len(idx),
            orders=int(self.n[idx].sum()),
        )

    def predict(self, fit, c, test):
        x = self.features[c.radius, c.sigma][test]
        m1 = np.broadcast_to(fit["global_curve"], (len(test), 2, 24))
        m2 = np.einsum("ij,jdh->idh", x, fit["curves"])
        m2[x.sum(1) == 0] = m1[x.sum(1) == 0]
        return dict(M0=np.full_like(m1, 1 / 24), M1=m1, M2=m2)

    def select(self, train):
        count = len(set(self.groups[train]))
        trials = []
        best = None
        if count >= 3:
            folds = list(
                GroupKFold(min(count, 4), shuffle=True, random_state=31).split(
                    train, groups=self.groups[train]
                )
            )
            for c in candidates():
                fits = []
                predictions = []
                for a, b in folds:
                    fit = self.fit(train[a], c)
                    if fit is None:
                        break
                    fits.append(fit)
                    predictions.append(self.predict(fit, c, train[b]))
                if len(fits) != len(folds):
                    trials.append(dict(config=asdict(c), skip="empty_training_fold"))
                    continue
                y = self.p[np.concatenate([train[b] for a, b in folds])]
                scores = {
                    m: metrics(y, np.concatenate([p[m] for p in predictions]))
                    for m in predictions[0]
                }
                instability = float(np.std([f["curves"] for f in fits], axis=0).max())
                failures = [f["fallback"] for f in fits if f["fallback"]]
                trials.append(
                    dict(
                        config=asdict(c),
                        scores=scores,
                        max_hour_sd=instability,
                        fallbacks=failures,
                    )
                )
                # Ablations intentionally excluded from deployment.
                if (
                    c.normalize
                    and c.trust
                    and c.sigma
                    and not failures
                    and instability <= 0.05
                ):
                    if scores["M2"]["mae"] + 1e-10 < scores["M1"]["mae"] and (
                        best is None or scores["M2"]["mae"] < best[0]
                    ):
                        best = scores["M2"]["mae"], c
        c = best[1] if best else Config()
        fit = self.fit(train, c)
        if not best:
            fit["fallback"] = fit["fallback"] or (
                "too_few_groups" if count < 3 else "no_stable_inner_gain"
            )
            fit["curves"] = np.tile(fit["global_curve"], (4, 1, 1))
        return c, fit, trials

    def validate(self, train, test, target):
        c, fit, _ = self.select(train)
        predictions = self.predict(fit, c, test)
        return dict(
            config=asdict(c),
            train=fit["stations"],
            test_ids=self.ids[test],
            train_ids=self.ids[train[self.n[train] >= c.minimum]],
            test=len(test),
            fallback=fit["fallback"],
            scores={m: metrics(target, p) for m, p in predictions.items()},
        )


def metrics(y, p):
    diff = y - p
    a = y - y.mean(-1, keepdims=True)
    b = p - p.mean(-1, keepdims=True)
    denom = np.linalg.norm(a, axis=-1) * np.linalg.norm(b, axis=-1)
    valid = denom > 1e-12
    corr = (a * b).sum(-1)[valid] / denom[valid]
    return dict(
        mae=float(abs(diff).mean()),
        rmse=float(np.sqrt((diff**2).mean())),
        correlation=float(corr.mean()) if corr.size else None,
        defined=int(corr.size),
    )
