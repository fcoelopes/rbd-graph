"""Pointwise Fisher and profile likelihood bounds, conditional on selected models."""
import math
import numpy as np
from scipy.special import expit, logit, log_ndtr

from scipy.stats import chi2, norm
from rbd.profile import Likelihood, Profile
from rbd.crow_inference import mtbf_factors


def _bounds(value, variance, probability=True, z=1.959963984540054):
    if not math.isfinite(variance) or variance < 0:
        return None
    if probability:
        if not 0 < value < 1:
            return None  # rounded tail or unsupported boundary
        half = z * math.sqrt(variance) / (value * (1-value))
        return [float(expit(logit(value)+s*half)) for s in (-1, 1)]
    if value <= 0 or not math.isfinite(value):
        return None
    half = z * math.sqrt(variance) / value
    if math.log(value)+half > 709:
        return None
    return [math.exp(math.log(value)+s*half) for s in (-1, 1)]


def _mills(z):
    return np.exp(-.5*z*z - .5*math.log(2*math.pi) - log_ndtr(-z))


def _information(block):
    """Observed information in dimensionless coordinates, including right censoring."""
    n = len(block.ttf)
    if hasattr(block, "model"):
        # log Lambda(T), log beta at fixed observed exposure T.
        return np.eye(2)*n
    if block.failure_modes or not getattr(block.dist, "_mle", False):
        raise ValueError("Modos competitivos ou ajuste sem MLE.")
    kind, p = block.dist.dist_type, block.dist.params
    if kind == "exponential":
        return np.array([[float(n)]])
    data = np.array([*block.ttf, *block.suspended], dtype=float)
    if kind == "weibull":
        # local changes in beta*d(log eta) and d(log beta)
        z = p["beta"] * np.log(data/p["eta"])
        w = np.exp(z)
        cross = n - (w*(1+z)).sum()
        return np.array([[w.sum(), cross], [cross, (w*z*(1+z)).sum()-z[:n].sum()]])
    # d(mu)/sigma and d(log sigma) for (log)normal
    z = ((np.log(data)-p["mu_ln"])/p["sigma_ln"] if kind=="lognormal"
         else (data-p["mu"])/p["sigma"])
    u, v = z[:n], z[n:]
    h = _mills(v)
    d = h*(h-v)
    cross = 2*u.sum() + (h+v*d).sum()
    return np.array([[n+d.sum(), cross],
                     [cross, 2*(u*u).sum()+(v*h+v*v*d).sum()]])


def _leaf(block, cov, t):
    """Return R, Var(R), rate and Var(rate) at one time."""
    r = float(block.R(t))
    if hasattr(block, "model"):
        age = block.exposure
        b = block.model.beta
        if block.frozen:
            rate = block.model.intensity(age)
            dh = rate*np.ones(2)
            dr = -t*r*dh
            return r, float(dr@cov@dr), rate, float(dh@cov@dh)
        z = b*math.log1p(t/age)
        rate = block.model.intensity(age+t)
        dr = -r*len(block.ttf)*np.array([math.expm1(z), z*math.exp(z)])
        dh = rate*np.array([1., 1+z])
    else:
        kind, p = block.dist.dist_type, block.dist.params
        rate = block.dist.hazard(t)
        if kind == "exponential":
            dr, dh = np.array([-t*r*rate]), np.array([rate])
        elif t == 0:
            return 1., 0., rate, math.nan
        elif kind == "weibull":
            z = p["beta"]*math.log(t/p["eta"])
            dr = r*math.exp(z)*np.array([1., -z])
            dh = rate*np.array([-1., 1+z])
        else:
            z = ((math.log(t)-p["mu_ln"])/p["sigma_ln"] if kind=="lognormal"
                 else (t-p["mu"])/p["sigma"])
            dr = math.exp(-.5*z*z)/math.sqrt(2*math.pi)*np.array([1., z])
            diff = z-_mills(z)
            dh = rate*np.array([diff, z*diff-1])
    return r, float(dr@cov@dr), rate, float(dh@cov@dh)


def _system(node, leaves):
    if not hasattr(node, "children"):
        return leaves[node.name]
    pairs = [_system(child, leaves) for child in node.children]
    values = [p for p,_ in pairs]
    # Each independent input enters multilinearly. The partial derivative
    # is the difference between forcing that input up and forcing it down.
    variance = 0.
    for i, (_, var) in enumerate(pairs):
        values[i] = 1.
        up = node._combine(values)
        values[i] = 0.
        slope = up-node._combine(values)
        values[i] = pairs[i][0]
        variance += slope*slope*var
    return node._combine(values), variance


def crow_bounds(block, tail):
    """Gamma pivot at last event, or Garwood count limits at fixed exposure."""
    from rbd.growth import diagnostics
    n = len(block.ttf)
    fixed = block.observation_end is not None
    df = 2*n if fixed else 2*(n-1)
    def bounds(alpha):
        beta = block.model.beta * chi2.ppf([alpha,1-alpha],df)/(2*n)
        mean = chi2.ppf([alpha,1-alpha],[2*n,2*(n+int(fixed))])/2
        return beta, mean
    beta, mean = bounds(tail)
    # Simultaneous marginal limits via Bonferroni give conservative intensity limits.
    b, m = bounds(tail/2)
    # Extreme confidence levels may round the upper probability to 1.
    # Never discard a valid mission calculation for a missing interval.
    mtbf = intensity = None
    if 1-tail < 1:
        try:
            factors = np.array(mtbf_factors(n, fixed, tail))
            limits = factors * block.mttf_current
            if np.all(np.isfinite(limits)) and min(limits) > 0:
                mtbf = limits.tolist()
                intensity = (1/limits[::-1]).tolist()
        except (ArithmeticError, ValueError, RuntimeError):
            pass
    fisher = np.exp(np.array([-1., 1.])*norm.isf(tail)*math.sqrt(2/n))/block.mttf_current
    return dict(scenario=block.crow_scenario, mtbf=mtbf,
                intensity_fisher=fisher.tolist(), intensity_bonferroni=(b*m/block.exposure).tolist(),
                growth=diagnostics(block, tail), beta=beta.tolist(), cumulative=mean.tolist(),
                cumulative_rate=(mean/block.exposure).tolist(),
                intensity=intensity, exposure=block.exposure,
                last_failure=sum(block.ttf), termination="time" if fixed else "failure")


def attach(response, root, blocks, method="fisher", level=.95, side="both"):
    records = {row.name:row for row in response.blocks_nr+response.blocks_r}
    tail = (1-level)/(2 if side=="both" else 1)
    z = norm.isf(tail)
    meta = dict(level=level, side=side, method=method, bx=response.metrics.bx or 10.)
    errors = (ValueError, ArithmeticError, np.linalg.LinAlgError)
    matrices, models = {}, []
    small = any(len(b.ttf)<10 for b in blocks)
    for b in blocks:
        row = records[b.name]
        row.confidence = dict(meta, events=len(b.ttf))
        if hasattr(b,"model"):
            row.confidence["crow"] = crow_bounds(b,tail)
        try:
            if method=="lr":
                model = Likelihood(b)
                fit = Profile([model],z*z/2)
            else:
                info = _information(b)
                np.linalg.cholesky(info)
                if not np.isfinite(info).all() or np.linalg.cond(info)>1e12:
                    raise ValueError
                cov = np.linalg.inv(info)
            def point(time):
                if method=="lr":
                    return [fit.interval(time,"R"),fit.interval(time,"rate")]
                r,v,h,w = _leaf(b,cov,time)
                return [[1.,1.] if not time else _bounds(r,v,z=z),_bounds(h,w,False,z)]
            bands = [point(time) for time,*_ in row.life_curve]
            r, rate = point(response.t)
            row.confidence.update(R=r,hazard=rate,bands=bands)
            if hasattr(b,"model") and b.mttr is not None:
                a=b.availability
                row.confidence["availability"] = (fit.interval(0,"A") if method=="lr" else
                    _bounds(a,(a*(1-a))**2*float(cov.sum()),z=z))
            if method=="lr":
                models.append(model)
            else:
                matrices[b.name]=cov
        except errors:
            row.confidence["reason"]="Informação insuficiente, ajuste incompatível ou instável."
    response.confidence = dict(meta,small_sample=small)
    if len(models)+len(matrices)!=len(blocks) or len(records)!=len(blocks):
        response.confidence["reason"]="IC do sistema indisponível. Confira os ajustes dos ativos."
        return
    if method=="lr":
        joint=Profile(models,z*z/2,root)

    def system(time,metric):
        if method=="lr":
            return joint.interval(time,metric)
        pairs={}
        for b in blocks:
            matrix=matrices[b.name]
            if metric=="A" and hasattr(b,"model"):
                a=b.availability
                pairs[b.name]=(a,(a*(1-a))**2*float(matrix.sum()))
            else:
                pairs[b.name]=_leaf(b,matrix,time)[:2]
        return _bounds(*_system(root,pairs),z=z)

    r=system(response.t,"R")
    response.confidence.update(R=r,F=[1-r[1],1-r[0]] if r else None)
    if response.availability is not None:
        response.confidence["availability"]=system(response.t,"A")
    if not 0<response.t<1e300:
        return
    points=[]
    for i in range(41):
        t=response.t*i/20
        try:
            band = [1.,1.] if not i else r if i==20 else system(t,"R")
            points.append([t,root.R(t),band])
        except errors:
            return
    response.confidence["curve"]=points
