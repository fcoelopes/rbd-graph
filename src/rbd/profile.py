"""Pointwise scalar profile likelihood. Independent fitted blocks, fixed model families."""
import math

import numpy as np
from scipy.optimize import minimize
from scipy.special import log_ndtr


class Likelihood:
    """Local coordinates are dimensionless, origin at the selected MLE."""
    def __init__(self, block):
        self.block = block
        self.n = len(block.ttf)
        if hasattr(block, "model"):
            self.kind = "crow"
            self.age = block.exposure
            self.shape = block.model.beta
        else:
            if block.failure_modes or not getattr(block.dist, "_mle", False):
                raise ValueError("O perfil requer um ajuste MLE único.")
            self.kind = block.dist.dist_type
            p = block.dist.params
            data = np.asarray([*block.ttf, *block.suspended], float)
            if self.kind == "weibull":
                self.shape, self.scale = p["beta"], p["eta"]
                self.data = self.shape*np.log(data/self.scale)
            elif self.kind == "exponential":
                self.rate = p["lambda_"]
                self.total = self.rate*data.sum()
            elif self.kind in ("normal", "lognormal"):
                if self.kind == "lognormal":
                    self.mu, self.sigma = p["mu_ln"], p["sigma_ln"]
                    data = np.log(data)
                else:
                    self.mu, self.sigma = p["mu"], p["sigma"]
                self.data = (data-self.mu)/self.sigma
            else:
                raise ValueError("Família sem perfil de verossimilhança.")
        self.size = 1 if self.kind=="exponential" else 2
        self.base = self.nll(np.zeros(self.size))

    def nll(self, u):
        x = u[0]
        if self.kind == "exponential":
            return self.total*math.expm1(x)-self.n*x
        y = u[1]
        if self.kind == "crow":
            # log cumulative intensity at end of observation and log shape
            return self.n*(math.expm1(x)-x+math.expm1(y)-y)
        if self.kind == "weibull":
            z = (self.data-x)*math.exp(y)
            return np.exp(np.minimum(z, 300)).sum()-z[:self.n].sum()-self.n*y
        z = (self.data-x)*math.exp(-y)
        return self.n*y+.5*(z[:self.n]**2).sum()-log_ndtr(-z[self.n:]).sum()

    def value(self, u, t, metric):
        """Monotone transforms: log cumulative hazard, log rate or log downtime odds."""
        x = u[0]
        if self.kind == "exponential":
            return math.log(self.rate)+x+(math.log(t) if metric=="R" else 0)
        y = u[1]
        if self.kind == "crow":
            b = self.shape*math.exp(y)
            if self.block.frozen and metric != "A":
                return math.log(self.n*b/self.age)+x+(math.log(t) if metric=="R" else 0.)
            z = b*math.log1p(t/self.age)
            if metric == "R":
                return math.log(self.n)+x+(math.log(math.expm1(z)) if z<40 else z)
            rate = math.log(self.n*b/self.age)+x
            if metric == "A":
                return rate+math.log(self.block.mttr)
            return rate+z-math.log1p(t/self.age)
        if self.kind == "weibull":
            z = (self.shape*math.log(t/self.scale)-x)*math.exp(y)
            return z if metric=="R" else z+math.log(self.shape/t)+y
        log = self.kind=="lognormal"
        z = (((math.log(t) if log else t)-self.mu)/self.sigma-x)*math.exp(-y)
        sf = float(log_ndtr(-z))
        if metric == "R":
            return math.log(-sf) if sf<0 else float(log_ndtr(z))
        return -.5*z*z-.5*math.log(2*math.pi)-sf-math.log(self.sigma)-y-(math.log(t) if log else 0.)


def _back(v, metric):
    if metric == "A":
        return math.exp(-float(np.logaddexp(0., v)))
    if metric == "R":
        return math.exp(-math.exp(v)) if v < 7 else 0.
    return math.exp(v)


class Profile:
    def __init__(self, models, cutoff, root=None):
        self.root, self.cutoff = root, cutoff
        self.parts = []
        offset = 0
        for model in models:
            self.parts.append((model, slice(offset, offset+model.size)))
            offset += model.size
        self.zero = np.zeros(offset)

    def loss(self, u):
        return sum(m.nll(u[i])-m.base for m,i in self.parts)

    def objective(self, u, t, metric):
        if len(self.parts)==1:
            m = self.parts[0][0]
            return m.value(u,t,"R" if metric=="A" and m.kind!="crow" else metric)
        values = {}
        for m,i in self.parts:
            key = "A" if metric=="A" and m.kind=="crow" else "R"
            values[m.block.name] = _back(m.value(u[i],t,key),key)
        def evaluate(node):
            if not hasattr(node,"children"):
                return values[node.name]
            return node._combine([evaluate(c) for c in node.children])
        p = evaluate(self.root)
        if not 0 < p < 1:
            p = min(max(p,1e-300),1-1e-15)
        return math.log(-math.log(p)) if metric=="R" else math.log1p(-p)-math.log(p)


    def interval(self, t, metric):
        if t == 0:
            if metric=="R":
                return [1.,1.]
            if metric=="rate" and self.parts[0][0].kind not in ("exponential","crow"):
                return None
        try:
            origin = self.objective(self.zero,t,metric)
            scale = max(1.,abs(origin))
            ends = []
            for sign in (1.,-1.):
                def target(u):
                    return sign*(self.objective(u,t,metric)-origin)/scale
                def constraint(u):
                    return self.cutoff-self.loss(u)
                starts = [self.zero]
                if len(self.parts)>1:
                    # Second initial point in the last block’s first coordinate.
                    other = self.zero.copy()
                    other[-2 if self.parts[-1][0].size==2 else -1] = .25*sign
                    starts.append(other)
                values = []
                for start in starts:
                    res = minimize(target,start,method="SLSQP",bounds=[(-25.,25.)]*len(start),
                                   constraints=dict(type="ineq",fun=constraint),
                                   options=dict(maxiter=120,ftol=1e-8))
                    if (res.success and abs(constraint(res.x))<1e-5 and
                            np.max(np.abs(res.x))<24.999 and np.isfinite(res.fun)):
                        values.append(res.fun)
                if not values:
                    return None
                ends.append(_back(origin+scale*sign*min(values),metric))
            return sorted(ends)
        except (ArithmeticError,ValueError):
            return None
