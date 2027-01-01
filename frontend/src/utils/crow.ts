export function intervals(values: number[], cumulative: boolean) {
  return values.map((v,i) => {
    const gap = cumulative && i ? v-values[i-1] : v;
    if (!Number.isFinite(gap) || gap <= 0)
      throw new Error("Informe tempos positivos e, para TTE, estritamente crescentes. Linha "+(i+1));
    return gap;
  });
}

export function epochs(tbf: number[]) {
  let total = 0;
  return tbf.map(dt => total += dt);
}
