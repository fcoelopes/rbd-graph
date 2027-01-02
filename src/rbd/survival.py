"""Right-censored survival regression, independent of the live RBD."""
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator
from scipy.optimize import minimize
from scipy.special import log_ndtr, ndtr


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Feature(Record):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["numeric", "binary", "category"] = "numeric"
    unit: str = Field(default="", max_length=30)


class Sample(Record):
    stop: float = Field(gt=0)
    event: Literal[0, 1]
    start: float = Field(default=0, ge=0)
    subject: str = Field(default="", max_length=120)
    values: list[str] = Field(min_length=1, max_length=12)


class Study(Record):
    model: Literal["cox", "weibull_ph", "weibull_aft", "lognormal_aft"]
    features: list[Feature] = Field(min_length=1, max_length=12)
    rows: list[Sample] = Field(min_length=3, max_length=10000)
    mission: float = Field(gt=0)
    profiles: list[int] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def check(self):
        if min(self.profiles) < 0 or max(self.profiles) >= len(self.rows):
            raise ValueError("Selecione dois perfis da amostra.")
        if len({f.name.casefold() for f in self.features}) != len(self.features):
            raise ValueError("Nomes de covariáveis repetidos.")
        longitudinal = any(r.subject or r.start for r in self.rows)
        if longitudinal and self.model != "cox":
            raise ValueError("Use Cox PH para dados início–fim.")
        previous = {}
        for i, row in enumerate(self.rows, 1):
            if len(row.values) != len(self.features) or not all(row.values):
                raise ValueError(f"Complete todas as covariáveis da linha {i}.")
            if longitudinal:
                prior = previous.get(row.subject)
                if not row.subject or row.start >= row.stop or (prior and (prior.event or row.start < prior.stop)):
                    raise ValueError(f"Confira a unidade, a ordem ou a falha terminal na linha {i}.")
                previous[row.subject] = row
        return self


def dataset(run):
    """Only one lifetime per item. No invented pairing of competing risks or TBF."""
    inputs = run["inputs"]
    name = run["original"]
    source = next((b for g in inputs["graph"]["gates"].values() for b in g["children"]
                   if b.get("kind") == "block" and b["name"] == name), None)
    if not source:
        raise ValueError("Bloco ausente na versão.")
    result = dict(mission=inputs["t"], features=[], rows=[], excluded=[])
    if source.get("repairable") or source.get("model_type") == "repairable_crow":
        return dict(result, reason="O Crow contém falhas recorrentes. Use vidas independentes ou intervalos por unidade com uma falha terminal.")
    if source.get("failure_modes"):
        return dict(result, reason="Os modos concorrentes não identificam uma vida por unidade. Informe uma linha por item com o desfecho de interesse.")
    state = inputs["context"].get(inputs["system"], {})
    journal = state.get("blocks", {}).get(name, {}).get("journal", {})
    for event, key in [(1,"ttf"), (0,"suspended")]:
        for i, t in enumerate(source.get(key) or [], 1):
            result["rows"].append(dict(stop=t, event=event, values=[], label=("F" if event else "C")+str(i)))
    for v in journal.get("variables", []) + state.get("shared", []):
        if v["basis"] != "observation":
            result["excluded"].append(v["name"])
            continue
        readings = {("C" if r.get("censored") else "F")+str(r["observation"]): r["value"] for r in v["readings"]}
        result["features"].append(dict(name=v["name"], kind=v["kind"], unit=v.get("unit", "")))
        for row in result["rows"]:
            row["values"].append(readings.get(row["label"], ""))
    return result


def design(study):
    columns, names, references = [], [], []
    for j, feature in enumerate(study.features):
        values = [r.values[j] for r in study.rows]
        name = feature.name
        if feature.kind == "category":
            levels = sorted(set(values))
            if not 2 <= len(levels) <= 13:
                raise ValueError(f"{name} precisa de 2 a 13 categorias.")
            references.append(name+" = "+levels[0])
            for level in levels[1:]:
                columns.append([float(x == level) for x in values])
                names.append(name+" · "+level)
        else:
            if feature.kind == "binary" and set(values) - {"0","1"}:
                raise ValueError(f"{name} aceita somente 0 ou 1.")
            try:
                columns.append([float(x.replace(",",".")) for x in values])
            except ValueError as exc:
                raise ValueError(f"Valor numérico inválido em {name}.") from exc
            names.append(name + (f" ({feature.unit})" if feature.unit else ""))
    if len(names) > 12:
        raise ValueError("Selecione até 12 coeficientes após expandir as categorias.")
    x = np.array(columns).T
    if not np.isfinite(x).all() or np.max(np.abs(x)) > 1e100:
        raise ValueError("Revise a escala das covariáveis.")
    sd = x.std(axis=0)
    if np.any(sd == 0):
        raise ValueError("Remova as covariáveis constantes.")
    z = (x-x.mean(axis=0))/sd
    if np.linalg.matrix_rank(z) < len(names):
        raise ValueError("Covariáveis linearmente dependentes.")
    return z, sd, names, references


def optimize(loss, initial, bounds, n):
    # Scale the search direction, but check the score and information on
    # the original likelihood scale, including for large censored samples.
    def average(theta):
        value, score = loss(theta)
        return value/n, score/n

    fit = minimize(average, initial, jac=True, bounds=bounds, method="L-BFGS-B",
                   options={"maxiter":500,"ftol":1e-14,"gtol":1e-9,"maxls":50})
    theta = fit.x
    value, score = loss(theta)
    if (not fit.success or not np.isfinite(value) or np.max(np.abs(score)) > 1e-4
            or any(v <= lo+1e-6 or v >= hi-1e-6 for v,(lo,hi) in zip(theta,bounds))):
        raise ValueError("Ajuste sem convergência interior. Verifique separação ou escala.")
    # Central differences of the analytic score give observed information.
    steps = 1e-5*np.maximum(1,np.abs(theta))
    info = np.array([(loss(theta+d)[1]-loss(theta-d)[1])/(2*h)
                     for d,h in zip(np.diag(steps),steps)])
    info = (info+info.T)/2
    ev = np.linalg.eigvalsh(info)
    if ev[0] < max(1e-7,ev[-1]*1e-10):
        raise ValueError("Informação insuficiente para estimar os efeitos.")
    return theta, np.linalg.inv(info), -value


def cox(z, start, stop, d, profiles, mission):
    # Interval (start, stop]. Each risk set is a difference of two cumulative sums.
    times, group, counts = np.unique(stop[d],return_inverse=True,return_counts=True)
    left = np.searchsorted(times,start,side="right")
    right = np.searchsorted(times,stop,side="right")
    fractions = (np.arange(d.sum())-np.repeat(counts.cumsum()-counts,counts))/np.repeat(counts,counts)
    index = np.repeat(np.arange(len(times)),counts)
    failures = z[d].sum(axis=0)

    def risk(w):
        return np.cumsum(np.bincount(left,w,len(times)+1)-np.bincount(right,w,len(times)+1))[:-1]

    def loss(b):
        linear = z@b
        offset = linear.max()
        w = np.exp(linear-offset)
        def efron(v):
            return risk(v)[index] - fractions*np.bincount(group,v[d],len(times))[index]
        den = efron(w)
        if np.any(den <= 1e-13):
            return 1e100, np.zeros_like(b)
        score = np.array([(efron(w*column)/den).sum() for column in z.T])
        return np.log(den).sum() + d.sum()*offset - failures@b, score-failures

    p = z.shape[1]
    b,cov,ll = optimize(loss,np.zeros(p),[(-25,25)]*p,len(z))
    if np.max(np.abs(b))>15:
        raise ValueError("Possível separação completa dos grupos.")
    # Efron coefficients with Breslow baseline at the centered covariate vector.
    cum = np.cumsum(counts/risk(np.exp(z@b)))
    h = cum[np.searchsorted(times,mission,side="right")-1] if mission>=times[0] else 0.
    survival = np.exp(-h*np.exp(profiles@b)) if mission<=stop.max() else [None,None]
    return b,cov,ll,survival,dict(last_event=times[-1])


def parametric(model, z, stop, d, profiles, mission):
    # u = k*log(t) - X*theta. For Weibull, exp(u) is cumulative hazard.
    # For lognormal, u is the standardized log lifetime, k = 1/sigma.
    normal = model == "lognormal_aft"
    y = np.log(stop)
    center = y.mean()
    y = y-center
    x = np.column_stack([np.ones(len(z)),z])
    matrix = np.column_stack([-x,y])

    def loss(params):
        k = params[-1]
        u = matrix@params
        if normal:
            logpdf = -.5*(u*u+np.log(2*np.pi))
            logsf = log_ndtr(-u)
            value = -np.where(d,logpdf,logsf).sum()
            derivative = np.where(d,u,np.exp(logpdf-logsf))
        else:
            if u.max()>300:
                return 1e140, np.zeros_like(params)
            derivative = np.exp(u)-d
            value = np.exp(u).sum()-u[d].sum()
        grad = matrix.T@derivative
        grad[-1] -= d.sum()/k
        return value + (y[d]+center).sum()-d.sum()*np.log(k), grad

    params,cov,ll = optimize(loss,np.r_[np.zeros(x.shape[1]),1.],
                             [(-100,100)]*x.shape[1]+[(1e-5,1000)],len(z))
    k = params[-1]
    b = params[1:-1]
    jac = np.eye(len(params))[1:-1]
    if model=="weibull_ph":
        coef, jac = -b, -jac
    else:
        coef = b/k
        jac = jac/k
        jac[:,-1] = -b/k**2
    u = k*(np.log(mission)-center)-params[0]-profiles@b
    survival = ndtr(-u) if normal else np.exp(-np.exp(np.minimum(u,700)))
    extra = dict(sigma=1/k) if normal else dict(shape=k)
    extra["log_location_centered"] = center+params[0]/k
    return coef,jac@cov@jac.T,ll,survival,extra


def analyze(study):
    z,sd,names,refs = design(study)
    d = np.array([bool(r.event) for r in study.rows])
    stop = np.array([r.stop for r in study.rows])
    start = np.array([r.start for r in study.rows])
    if d.sum()<=len(names):
        raise ValueError("São necessárias mais falhas que coeficientes.")
    profiles = z[study.profiles]
    args = (profiles,study.mission)
    if study.model=="cox":
        b,cov,ll,survival,extra = cox(z,start,stop,d,*args)
    else:
        b,cov,ll,survival,extra = parametric(study.model,z,stop,d,*args)
    effects = []
    for name,coef,se in zip(names,b/sd,np.sqrt(np.diag(cov))/sd):
        lo,hi = coef-1.95996398454*se,coef+1.95996398454*se
        if not np.isfinite([lo,hi]).all() or max(abs(lo),abs(hi))>700 or se<=0:
            raise ValueError("Intervalo não estimável. Revise a escala ou a separação.")
        effects.append(dict(name=name,coef=coef,se=se,ratio=np.exp(coef),
                            low=np.exp(lo),high=np.exp(hi),p=2*ndtr(-abs(coef/se))))
    warnings = []
    if d.sum()<10*len(names):
        warnings.append("Poucas falhas por coeficiente. As estimativas podem ser instáveis.")
    if study.mission > stop.max():
        warnings.append("Missão além dos dados. "+("Cox sem extrapolação." if study.model=="cox" else "Previsões extrapoladas."))
    if study.rows[0].subject:
        warnings.append("Perfis mantidos constantes na previsão. O ajuste usa os intervalos de cada unidade.")
    units = len({r.subject for r in study.rows}) if study.rows[0].subject else len(stop)
    if not all(v is None or np.isfinite(v) for v in survival):
        raise ValueError("Previsão não estimável. Revise os perfis.")
    return dict(model=study.model,units=units,failures=int(d.sum()),censored=units-int(d.sum()),
                references=refs,log_likelihood=ll,effects=effects,parameters=extra,
                survival=list(survival),warnings=warnings)
