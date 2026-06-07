"""
get_ttf: Gerador de Tempos até Falha (TTF) via CLI

Uso:
    python get_ttf.py weibull --beta 2.19 --eta 1700 --n 10
    python get_ttf.py exponencial --rate 0.02 --n 5 --seed 42
    python get_ttf.py lognormal --mean 3 --sigma 0.5 --n 20
    python get_ttf.py normal --loc 100 --scale 15 --n 10
    python get_ttf.py gamma --shape 3 --scale 10 --n 15

    # Formatos de saída
    python get_ttf.py weibull -b 2.19 -e 1700 --fmt csv      # CSV
    python get_ttf.py weibull -b 2.19 -e 1700 --fmt json     # JSON
    python get_ttf.py weibull -b 2.19 -e 1700 --no-stats     # Só TTFs
    python get_ttf.py weibull -b 2.19 -e 1700 --no-header    # Sem cabeçalho

Distribuições suportadas: weibull, exponencial, lognormal, normal, gamma
"""

import argparse
import sys
import numpy as np
from scipy import stats
from scipy.special import gamma as gamma_func


def gerar_ttf(distribuicao: str, params: dict, n: int, seed: int = None) -> np.ndarray:
    """Gera n TTFs a partir da distribuição e parâmetros especificados."""
    rng = np.random.default_rng(seed)
    dist = distribuicao.lower().strip()
    p = params.copy()

    if dist == 'weibull':
        c = p['beta']
        scale = p['eta']
        loc = p.get('loc', 0.0)
        return rng.weibull(a=c, size=n) * scale + loc

    elif dist == 'exponencial':
        scale = 1.0 / p['rate']
        loc = p.get('loc', 0.0)
        return rng.exponential(scale=scale, size=n) + loc

    elif dist == 'lognormal':
        return rng.lognormal(mean=p['mean'], sigma=p['sigma'], size=n)

    elif dist == 'normal':
        return rng.normal(loc=p['loc'], scale=p['scale'], size=n)

    elif dist == 'gamma':
        return rng.gamma(shape=p['shape'], scale=p['scale'], size=n) + p.get('loc', 0.0)

    else:
        raise ValueError(f"Distribuição '{distribuicao}' não suportada")


def calcular_metricas(distribuicao: str, params: dict):
    """Calcula métricas teóricas da distribuição."""
    dist = distribuicao.lower().strip()
    p = params.copy()

    metricas = {}

    if dist == 'weibull':
        beta = p['beta']
        eta = p['eta']
        metricas['mttf'] = eta * gamma_func(1 + 1/beta)
        metricas['mediana'] = eta * (np.log(2)) ** (1/beta)
        metricas['modo'] = eta * ((beta - 1)/beta) ** (1/beta) if beta > 1 else 0

    elif dist == 'exponencial':
        rate = p['rate']
        metricas['mttf'] = 1.0 / rate
        metricas['mediana'] = np.log(2) / rate
        metricas['modo'] = 0

    elif dist == 'lognormal':
        mu = p['mean']
        sigma = p['sigma']
        metricas['mttf'] = np.exp(mu + sigma**2 / 2)
        metricas['mediana'] = np.exp(mu)
        metricas['modo'] = np.exp(mu - sigma**2)

    elif dist == 'normal':
        metricas['mttf'] = p['loc']
        metricas['mediana'] = p['loc']
        metricas['modo'] = p['loc']

    elif dist == 'gamma':
        alpha = p['shape']
        beta_param = p['scale']
        metricas['mttf'] = alpha * beta_param
        # Aproximação para mediana e modo
        metricas['mediana'] = alpha * beta_param * (1 - 1/(9*alpha))**3 if alpha > 1 else alpha * beta_param
        metricas['modo'] = (alpha - 1) * beta_param if alpha > 1 else 0

    return metricas


def criar_parser():
    """Cria o parser de argumentos com subcomandos por distribuição."""

    parser = argparse.ArgumentParser(
        prog='ttf-gen',
        description='Gerador de Tempos até Falha (TTF) via simulação Monte Carlo',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos:
  %(prog)s weibull --beta 2.19 --eta 1700 --n 10
  %(prog)s exponencial --rate 0.02 --n 5 --seed 42
  %(prog)s lognormal --mean 3 --sigma 0.5 --n 20
  %(prog)s normal --loc 100 --scale 15 --n 10
  %(prog)s gamma --shape 3 --scale 10 --n 15
        """
    )

    parser.add_argument('-v', '--version', action='version', version='%(prog)s 1.0.0')

    subparsers = parser.add_subparsers(dest='distribuicao', help='Distribuição de probabilidade')

    # ── Weibull ──
    weibull = subparsers.add_parser('weibull', help='Distribuição Weibull')
    weibull.add_argument('--beta', '-b', type=float, required=True, help='Parâmetro de forma (β)')
    weibull.add_argument('--eta', '-e', type=float, required=True, help='Parâmetro de escala (η)')
    weibull.add_argument('--loc', type=float, default=0.0, help='Parâmetro de localização (default: 0)')

    # ── Exponencial ──
    exponencial = subparsers.add_parser('exponencial', help='Distribuição Exponencial')
    exponencial.add_argument('--rate', '-r', type=float, required=True, help='Taxa de falha (λ)')
    exponencial.add_argument('--loc', type=float, default=0.0, help='Parâmetro de localização (default: 0)')

    # ── Lognormal ──
    lognormal = subparsers.add_parser('lognormal', help='Distribuição Lognormal')
    lognormal.add_argument('--mean', '-m', type=float, required=True, help='Média do log (μ)')
    lognormal.add_argument('--sigma', '-s', type=float, required=True, help='Desvio-padrão do log (σ)')

    # ── Normal ──
    normal = subparsers.add_parser('normal', help='Distribuição Normal')
    normal.add_argument('--loc', '-m', type=float, required=True, help='Média (μ)')
    normal.add_argument('--scale', '-s', type=float, required=True, help='Desvio-padrão (σ)')

    # ── Gamma ──
    gamma = subparsers.add_parser('gamma', help='Distribuição Gamma')
    gamma.add_argument('--shape', '-a', type=float, required=True, help='Parâmetro de forma (α)')
    gamma.add_argument('--scale', '-b', type=float, required=True, help='Parâmetro de escala (β)')
    gamma.add_argument('--loc', type=float, default=0.0, help='Parâmetro de localização (default: 0)')

    # Argumentos comuns a todas as distribuições
    for sub in [weibull, exponencial, lognormal, normal, gamma]:
        sub.add_argument('--n', '-n', type=int, default=10, help='Quantidade de TTFs (default: 10)')
        sub.add_argument('--seed', type=int, default=None, help='Semente para reprodutibilidade')
        sub.add_argument('--fmt', choices=['csv', 'json', 'table'], default='table', 
                        help='Formato de saída (default: table)')
        sub.add_argument('--no-stats', action='store_true', help='Ocultar estatísticas')
        sub.add_argument('--no-header', action='store_true', help='Ocultar cabeçalho')

    return parser


def formatar_saida(ttfs, fmt, no_header):
    """Formata a saída dos TTFs."""
    if fmt == 'csv':
        return ",".join(f"{t:.4f}" for t in ttfs)
    elif fmt == 'json':
        import json
        return json.dumps([round(float(t), 4) for t in ttfs])
    else:  # table
        linhas = []
        if not no_header:
            linhas.append(f"{'#':>4}  {'TTF (h)':>12}  {'TTF (dias)':>12}  {'TTF (anos)':>12}")
            linhas.append("-" * 50)
        for i, t in enumerate(ttfs, 1):
            linhas.append(f"{i:4d}  {t:12.2f}  {t/24:12.2f}  {t/(24*365.25):12.4f}")
        return "\n".join(linhas)


def main():
    parser = criar_parser()
    args = parser.parse_args()

    if not args.distribuicao:
        parser.print_help()
        sys.exit(1)

    # Extrai parâmetros específicos da distribuição
    dist = args.distribuicao
    params = {}

    if dist == 'weibull':
        params = {'beta': args.beta, 'eta': args.eta, 'loc': args.loc}
    elif dist == 'exponencial':
        params = {'rate': args.rate, 'loc': args.loc}
    elif dist == 'lognormal':
        params = {'mean': args.mean, 'sigma': args.sigma}
    elif dist == 'normal':
        params = {'loc': args.loc, 'scale': args.scale}
    elif dist == 'gamma':
        params = {'shape': args.shape, 'scale': args.scale, 'loc': args.loc}

    # Gera TTFs
    try:
        ttfs = gerar_ttf(dist, params, args.n, args.seed)
    except Exception as e:
        print(f"Erro ao gerar TTFs: {e}", file=sys.stderr)
        sys.exit(1)

    # Saída
    if not args.no_header:
        print(f"\n{'=' * 60}")
        print(f"TTF-GEN | {dist.upper()}")
        print(f"{'=' * 60}")
        print(f"Parâmetros: {params}")
        print(f"Amostras: {args.n} | Seed: {args.seed if args.seed else 'aleatório'}")

    print(f"\n{formatar_saida(ttfs, args.fmt, args.no_header)}")

    # Estatísticas
    if not args.no_stats:
        print(f"\n{'─' * 60}")
        print("ESTATÍSTICAS DA AMOSTRA:")
        print(f"  Média:    {np.mean(ttfs):.2f} h")
        print(f"  Mediana:  {np.median(ttfs):.2f} h")
        print(f"  Min:      {np.min(ttfs):.2f} h")
        print(f"  Max:      {np.max(ttfs):.2f} h")
        print(f"  Desv.Pad: {np.std(ttfs, ddof=1):.2f} h")

        # Métricas teóricas
        metricas = calcular_metricas(dist, params)
        print(f"\nMÉTRICAS TEÓRICAS:")
        print(f"  MTTF:     {metricas['mttf']:.2f} h")
        print(f"  Mediana:  {metricas['mediana']:.2f} h")
        print(f"  Modo:     {metricas['modo']:.2f} h")

    print(f"\n{'=' * 60}")


if __name__ == '__main__':
    main()