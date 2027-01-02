"""Recurrent events on operational time. Risk intervals are open left, closed right."""
from bisect import bisect_left
from collections import Counter
from math import fsum, isclose, isfinite
from typing import Literal

import numpy as np
from pydantic import Field, model_validator
from scipy.special import logsumexp, ndtr

from rbd.survival import Feature, Record, design, optimize


class Interval(Record):
    subject: str = Field(min_length=1, max_length=256)
    start: float = Field(ge=0)
    stop: float = Field(gt=0)
    event: Literal[0, 1]
    values: list[str] = Field(max_length=12)


class Study(Record):
    model: Literal["ag", "pwp_total", "pwp_gap", "nhpp"]
    features: list[Feature] = Field(max_length=12)
    rows: list[Interval] = Field(min_length=2, max_length=10000)
    mission: float = Field(gt=0)
    age: float = Field(ge=0)
    profiles: list[int] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def validate_rows(self):
        if min(self.profiles)<0 or max(self.profiles)>=len(self.rows):
            raise ValueError("Confira os perfis selecionados.")
        if len({x.name.casefold() for x in self.features}) != len(self.features):
            raise ValueError("Nomes de covariáveis repetidos.")
        last = {}
        for i, row in enumerate(self.rows, 1):
            if row.start < last.get(row.subject, 0) or row.stop <= row.start:
                raise ValueError(f"Intervalo inválido ou sobreposto na linha {i}.")
            if len(row.values)!=len(self.features) or not all(row.values):
                raise ValueError(f"Complete as covariáveis da linha {i}.")
            last[row.subject] = row.stop
        if self.model != "nhpp" and (not self.features or len(last)<2):
            raise ValueError("AG e PWP exigem uma covariável e pelo menos duas unidades em risco.")
        return self


def _split(block, variables):
    # Boundaries near the same failure are snapped to its recorded epoch.
    times = np.cumsum(block.get("ttf") or []).tolist()
    end = block.get("observation_end") or (times[-1] if times else 0)
    if times and isclose(end,times[-1],rel_tol=1e-12):
        end = times[-1]
    if end<=0 or (times and times[-1]>end):
        raise ValueError("Confira a exposição de "+block["name"]+".")
    boundaries = {0., end, *times}
    for v in variables:
        if not v or v["basis"]!="interval":
            continue
        for r in v["readings"]:
            for t in (r["start"], r["stop"]):
                idx = bisect_left(times,t)
                if 0<t<end and not isclose(t,end,rel_tol=1e-12) and not any(
                        isclose(t,f,rel_tol=1e-12) for f in times[max(idx-1,0):idx+1]):
                    boundaries.add(t)
    if len(boundaries)>10001 or len(boundaries)*len(variables)>500000:
        raise ValueError("Reduza a quantidade de intervalos ou variáveis do estudo.")
    cuts = sorted(boundaries)
    failures = set(times)
    cursor = [0]*len(variables)
    rows = []
    for a,b in zip(cuts,cuts[1:]):
        values = []
        for j,v in enumerate(variables):
            value = ""
            if v:
                readings = v["readings"]
                if v["basis"]=="fixed":
                    value = readings[0]["value"]
                else:
                    mid = a+(b-a)/2
                    while cursor[j]<len(readings) and readings[cursor[j]]["stop"]<mid:
                        cursor[j] += 1
                    if cursor[j]<len(readings) and readings[cursor[j]]["start"]<mid:
                        value = readings[cursor[j]]["value"]
            values.append(value)
        rows.append(dict(subject=block["name"],start=a,stop=b,event=int(b in failures),values=values))
    return rows


def dataset(run, fleet=False):
    inputs = run["inputs"]
    selected = run["original"]
    blocks = [b for g in inputs["graph"]["gates"].values() for b in g["children"]
              if b.get("kind")=="block" and (b.get("model_type")=="repairable_crow" or
                 (not b.get("model_type") and b.get("repairable")))]
    blocks.sort(key=lambda b:b["name"]!=selected)
    result = dict(mission=inputs["t"],features=[],rows=[],units=[b["name"] for b in blocks],excluded=[])
    if not blocks or blocks[0]["name"]!=selected:
        return dict(result,reason="A importação automática requer um bloco Crow-AMSAA. Use um estudo por unidade.")
    blocks = blocks if fleet else blocks[:1]
    features, sources = {}, {}
    for block in blocks:
        path,_,name = block["name"].rpartition("/")
        ctx = inputs["context"].get(path.split("/")[-1] if path else inputs["system"],{})
        local = ctx.get("blocks",{}).get(name,{}).get("journal",{})
        variables = sources[block["name"]] = {}
        for v in local.get("variables",[])+ctx.get("shared",[]):
            if v["basis"]=="observation":
                result["excluded"].append(v["name"])
                continue
            key = ("S · "+v["name"][:76]) if v["scope"]=="system" else v["name"]
            spec = dict(name=key,kind=v["kind"],unit=v.get("unit",""))
            if key in variables or features.setdefault(key,spec)!=spec:
                raise ValueError("Revise nome, unidade e tipo de "+key+" na frota.")
            variables[key] = v
    result["features"] = list(features.values())
    for b in blocks:
        result["rows"].extend(_split(b,[sources[b["name"]].get(k) for k in features]))
        if len(result["rows"])>10000:
            raise ValueError("A frota excede 10.000 intervalos. Use um subconjunto por CSV.")
    return result


def _risk_sets(rows, model):
    """Use a separate time axis for each event order in PWP."""
    order, previous = Counter(), {}
    groups = {}
    for i,r in enumerate(rows):
        k = 1 if model=="ag" else order[r.subject]+1
        origin = previous.get(r.subject,0.) if model=="pwp_gap" else 0.
        groups.setdefault(k,[]).append((i,r.start-origin,r.stop-origin,r.event))
        if r.event:
            order[r.subject]+=1
            previous[r.subject]=r.stop
    strata = []
    for k,group in groups.items():
        i,a,b,d = np.array(group).T
        d = d.astype(bool)
        if not d.any():
            continue
        t,counts = np.unique(b[d],return_counts=True)
        strata.append((i.astype(int),np.searchsorted(t,a,"right"),np.searchsorted(t,b,"right"),counts))
    return strata


def _cox(study,z,event,clusters):
    strata = _risk_sets(study.rows,study.model)
    observed = z[event].sum(axis=0)

    def evaluate(coef, residual=False):
        # Breslow ties. Sum interval weights at each distinct failure time.
        loss = -observed@coef
        score = -observed.copy()
        scores = np.zeros_like(z) if residual else None
        for ids,left,right,counts in strata:
            n = len(counts)
            x = z[ids]
            eta = x@coef
            offset = eta.max()
            weights = np.exp(eta-offset)

            def risk(v):
                return np.cumsum(np.bincount(left,v,n+1)-np.bincount(right,v,n+1))[:-1]

            denominator = risk(weights)
            if np.any(denominator<=1e-12):
                if residual:
                    raise ValueError("Conjunto em risco numericamente instável.")
                return 1e100,np.zeros_like(coef)
            mean = np.column_stack([risk(weights*col) for col in x.T])/denominator[:,None]
            loss += counts@(np.log(denominator)+offset)
            score += counts@mean
            if residual:
                # Cluster score integral of (Z - risk-set mean) dM.
                hazard = counts/denominator
                base = np.r_[0.,np.cumsum(hazard)]
                weighted = np.vstack([np.zeros(len(coef)),np.cumsum(mean*hazard[:,None],axis=0)])
                scores[ids] = (event[ids,None]*(x-mean[np.maximum(right-1,0)]) -
                               weights[:,None]*(x*(base[right]-base[left])[:,None] -
                                                (weighted[right]-weighted[left])))
        return scores if residual else (loss,score)

    p=z.shape[1]
    coef,bread,ll=optimize(evaluate,np.zeros(p),[(-25,25)]*p,len(z))
    if np.max(np.abs(coef))>15:
        raise ValueError("Possível separação entre unidades.")
    cluster_scores=np.zeros((clusters.max()+1,p))
    np.add.at(cluster_scores,clusters,evaluate(coef,True))
    influence=cluster_scores@bread
    covariance=influence.T@influence
    if np.linalg.matrix_rank(cluster_scores,tol=1e-8)<p:
        raise ValueError("Poucas unidades independentes para a variância robusta.")
    return coef,covariance,ll,dict(strata=len(strata),ties="Breslow")


def _nhpp(study,z,event):
    # Profile out lambda from the full power-law process likelihood.
    a=np.array([r.start for r in study.rows])
    b=np.array([r.stop for r in study.rows])
    logb=np.log(b)
    positive=a>0
    log_ratio=np.log(a[positive])-logb[positive]
    near=a[positive]>b[positive]/2
    log_ratio[near]=np.log1p((a[positive][near]-b[positive][near])/b[positive][near])
    n=int(event.sum())
    observed=z[event].sum(axis=0)
    log_events=logb[event].sum()

    def integral(shape,coef):
        terms=shape*logb+z@coef
        slope=logb.copy()
        q=shape*log_ratio
        mass=-np.expm1(q)
        terms[positive]+=np.log(mass)
        slope[positive]-=log_ratio*np.exp(q)/mass
        total=logsumexp(terms)
        return total,np.exp(terms-total),slope

    def loss(theta):
        shape=theta[0]
        total,w,slope=integral(shape,theta[1:])
        value=n*(1+total-np.log(n)-np.log(shape))-(shape-1)*log_events-observed@theta[1:]
        gradient=np.r_[n*(w@slope-1/shape)-log_events,n*(w@z)-observed]
        return value,gradient

    theta,cov,ll=optimize(loss,np.r_[1.,np.zeros(z.shape[1])],[(1e-4,1000)]+[(-25,25)]*z.shape[1],n)
    shape,coef=theta[0],theta[1:]
    log_lambda=np.log(n)-integral(shape,coef)[0]
    end=study.age+study.mission
    if not np.isfinite(end) or end<=study.age:
        raise ValueError("Confira idade e duração da missão.")
    log_increment=shape*np.log(end)
    if study.age:
        log_increment+=np.log(-np.expm1(-shape*np.log1p(study.mission/study.age)))
    forecasts=[]
    for i in study.profiles:
        log_count=log_lambda+z[i]@coef+log_increment
        if abs(log_lambda)>700 or log_count>700:
            raise ValueError("Reescale a exposição e a missão.")
        count=np.exp(log_count)
        forecasts.append(dict(expected=count,reliability=np.exp(-count)))
    return coef,cov[1:,1:],ll,dict(shape=shape,shape_se=np.sqrt(cov[0,0]),
                                  lambda_centered=np.exp(log_lambda),forecasts=forecasts)


def analyze(study):
    if study.features:
        z,sd,names,refs=design(study)
    else:
        z,sd,names,refs=np.empty((len(study.rows),0)),[],[],[]
    event=np.array([bool(r.event) for r in study.rows])
    units,clusters=np.unique([r.subject for r in study.rows],return_inverse=True)
    n=int(event.sum())
    if n<max(2,len(names)+1):
        raise ValueError("Falhas insuficientes para estimar os efeitos.")
    warnings=[]
    lengths=np.array([r.stop-r.start for r in study.rows])
    if not isfinite(lengths.sum()):
        raise ValueError("Exposição total fora da escala.")
    if not np.isfinite(z).all():
        raise ValueError("Confira a escala dos dados.")
    if study.model=="nhpp":
        # A boundary that merely splits unchanged operating conditions must
        # not change the reference intensity.
        if names:
            z -= np.average(z,axis=0,weights=lengths)
        coef,cov,ll,details=_nhpp(study,z,event)
        if study.age+study.mission>max(r.stop for r in study.rows):
            warnings.append("Projeção além da exposição observada.")
    else:
        coef,cov,ll,details=_cox(study,z,event,clusters)
        if len(units)<30:
            warnings.append("Poucas unidades para inferência robusta. Interprete os intervalos com cautela.")
    if n<10*len(names):
        warnings.append("Poucas falhas por coeficiente.")
    effects=[]
    for i,label in enumerate(names):
        b=coef[i]/sd[i]
        se=np.sqrt(cov[i,i])/sd[i]
        lo,hi=b-1.95996398454*se,b+1.95996398454*se
        if not np.isfinite([lo,hi]).all() or se<=0 or max(abs(lo),abs(hi))>700:
            raise ValueError("Efeito não estimável. Confira a escala das covariáveis.")
        effects.append(dict(name=label,coef=b,se=se,ratio=np.exp(b),low=np.exp(lo),high=np.exp(hi),
                            p=2*ndtr(-abs(b/se))))
    return dict(model=study.model,units=len(units),failures=n,exposure=fsum(lengths),
                effects=effects,log_likelihood=ll,references=refs,warnings=warnings,**details)
