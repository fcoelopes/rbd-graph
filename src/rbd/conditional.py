"""Scenario calculation on the current RBD using fixed operating profiles."""
import math
from typing import Annotated

import numpy as np
from pydantic import Field, model_validator

from rbd import engine, recurrent, survival


class Profile(survival.Record):
    block: str = Field(min_length=1, max_length=256)
    study: Annotated[survival.Study | recurrent.Study, Field(discriminator="model")]
    values: list[str] = Field(max_length=12)
    age: float = Field(default=0, ge=0)
    order: int = Field(default=1, ge=1, le=10000)


class Scenario(survival.Record):
    mission: float = Field(gt=0)
    profiles: list[Profile] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def unique_blocks(self):
        if len({p.block for p in self.profiles})!=len(self.profiles):
            raise ValueError("Selecione um perfil por bloco.")
        return self


def _design(profile, warnings):
    study=profile.study
    if len(profile.values)!=len(study.features) or not all(profile.values):
        raise ValueError("Complete o perfil operacional.")
    if not study.features:
        return np.empty((len(study.rows),0)),np.empty(0)
    z,sd,names,_=survival.design(study)
    if sum(row.event for row in study.rows)<=len(names):
        raise ValueError("Falhas insuficientes para o ajuste.")
    # Transform the target with the training columns, never refit with a fake observation.
    delta=[]
    for j,(feature,value) in enumerate(zip(study.features,profile.values)):
        column=[row.values[j] for row in study.rows]
        if feature.kind=="category":
            if value not in column:
                raise ValueError("Categoria desconhecida em "+feature.name)
            for level in sorted(set(column))[1:]:
                delta.append(int(value==level)-int(column[0]==level))
        else:
            if feature.kind=="binary" and value not in ("0","1"):
                raise ValueError("Use 0 ou 1 em "+feature.name)
            x=float(value.replace(",","."))
            if not math.isfinite(x):
                raise ValueError("Valor não finito em "+feature.name)
            sample=[float(v.replace(",",".")) for v in column]
            if x<min(sample) or x>max(sample):
                warnings.append(feature.name+" fora do intervalo observado.")
            delta.append(x-sample[0])
    return z,z[0]+np.array(delta)/sd


def _next_event(study,z,target,event,age,end,order):
    # Breslow baseline conditional on reaching the requested stratum.
    _,clusters=np.unique([row.subject for row in study.rows],return_inverse=True)
    coef,_,_,_=recurrent._cox(study,z,event,clusters)
    previous={}
    observed={}
    rows=[]
    for i,r in enumerate(study.rows):
        k=observed.get(r.subject,0)+1
        origin=previous.get(r.subject,0.) if study.model=="pwp_gap" else 0.
        if study.model=="ag" or k==order:
            rows.append((r.start-origin,r.stop-origin,r.event,float((z[i]-target)@coef)))
        if r.event:
            previous[r.subject]=r.stop
            observed[r.subject]=k
    if not rows or not any(r[2] for r in rows):
        raise ValueError("Ordem de falha sem eventos observados.")
    a,b,d,eta=np.asarray(rows).T
    # Do not silently assume zero hazard during a gap in follow-up.
    covered=age
    for i in np.argsort(a):
        if a[i]>covered:
            break
        covered=max(covered,b[i])
    if end>covered:
        raise ValueError("Missão fora do acompanhamento deste estrato. Reduza a missão ou ajuste a idade.")
    times,counts=np.unique(b[(d>0)&(b>age)&(b<=end)],return_counts=True)
    left=np.searchsorted(times,a,"right")
    right=np.searchsorted(times,b,"right")
    weights=np.exp(eta)
    n=len(times)+1
    risk=np.cumsum(np.bincount(left,weights,n)-np.bincount(right,weights,n))[:-1]
    if not np.isfinite(risk).all() or np.any(risk<=0):
        raise ValueError("Conjunto em risco instável.")
    return math.exp(-float(np.sum(counts/risk)))


def predict(profile,leaf,t):
    study=profile.study
    repairable=isinstance(leaf,engine.RepairableBlockNode)
    if isinstance(study,recurrent.Study)!=repairable or getattr(leaf,"failure_modes",None):
        raise ValueError("O modelo não é compatível com o tipo deste bloco.")
    warnings=[]
    z,target=_design(profile,warnings)
    event=np.array([r.event==1 for r in study.rows])
    stop=np.array([r.stop for r in study.rows])
    start=np.array([r.start for r in study.rows])
    if event.sum()<max(2,z.shape[1]+1):
        raise ValueError("Falhas insuficientes.")
    if event.sum()<10*z.shape[1]:
        warnings.append("Poucas falhas por coeficiente.")
    info=dict(model=study.model,warnings=warnings)
    if not repairable:
        if study.model=="cox":
            if t>stop.max() or start.min()>0:
                raise ValueError("Cox não extrapola fora do período observado.")
            _,_,_,values,_=survival.cox(z,start,stop,event,target[None,:],t)
        else:
            _,_,_,values,_=survival.parametric(study.model,z,stop,event,target[None,:],t)
            if t>stop.max():
                warnings.append("Projeção além dos tempos observados.")
        return float(values[0]),None,info

    age=profile.age
    end=age+t
    if not math.isfinite(end) or end<=age:
        raise ValueError("Revise a idade e a missão.")
    info.update(age=age)
    if study.model!="nhpp":
        prob=_next_event(study,z,target,event,age,end,profile.order)
        warnings.append("R até a próxima falha. Sem intensidade instantânea para estimar disponibilidade.")
        return prob,None,info

    shift=np.average(z,axis=0,weights=stop-start)
    centered=z-shift
    fit=study.model_copy(update=dict(age=age,mission=t))
    coef,_,_,params=recurrent._nhpp(fit,centered,event)
    beta=params["shape"]
    scale=math.log(params["lambda_centered"])+float((target-shift)@coef)
    rho=math.exp(scale+math.log(beta)+(beta-1)*math.log(age)) if age>0 else (
        math.exp(scale) if beta==1 else 0. if beta>1 else None)
    if leaf.frozen:
        if rho is None:
            raise ValueError("Informe idade positiva para a intensidade congelada.")
        mean=rho*t
        warnings.append("Cenário RGA congelado na intensidade da idade selecionada.")
    else:
        increment=-math.expm1(-beta*math.log1p(t/age)) if age else 1.
        mean=math.exp(scale+beta*math.log(end)+math.log(increment))
    if not math.isfinite(mean):
        raise ValueError("Exposição fora da escala numérica.")
    if end>stop.max():
        warnings.append("Projeção além da exposição observada.")
    if leaf.mttr is None:
        warnings.append("Sem TTR ou MTTR para disponibilidade.")
    availability=None if rho is None or leaf.mttr is None else 1/(1+rho*leaf.mttr)
    info.update(intensity=rho,expected=mean,beta=beta)
    return math.exp(-mean),availability,info


def calculate(raw,scenario):
    root=engine.build_tree_analytic(raw)
    nr,rep=[],[]
    engine._collect_nodes(root,nr,rep)
    leaves=nr+rep
    by_name={b.name:b for b in leaves}
    t=scenario.mission
    r={b.name:b.R(t) for b in leaves}
    a={b.name:b.availability if isinstance(b,engine.RepairableBlockNode) else r[b.name] for b in leaves}
    original=engine.mission_values(root,leaves,r,a if rep else None)
    details={}
    for profile in scenario.profiles:
        name=profile.block
        if name not in by_name:
            raise ValueError("Bloco ausente no diagrama atual: "+name)
        try:
            with np.errstate(over="raise",invalid="raise",divide="raise"):
                value,avail,info=predict(profile,by_name[name],t)
            if not 0<=value<=1:
                raise ValueError("Probabilidade inválida.")
        except (ArithmeticError,ValueError) as exc:
            raise ValueError(f"{name} · {exc}") from exc
        r[name]=value
        a[name]=avail if isinstance(by_name[name],engine.RepairableBlockNode) else value
        details[name]=info
    return dict(**engine.mission_values(root,leaves,r,a if rep else None),
                t=t,original=original,profiles=details)
