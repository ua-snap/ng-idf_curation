"""Figures and worked numbers for docs/gumbel_and_k_table.md (the Gumbel curve, the bootstrap and the k table).

Everything uses an illustrative curve (xi = 20 mm, alpha = 5 mm, 31 years fitted) and the same arithmetic as the
pipeline: the L-moment Gumbel fit of get_IDF.R (lmom samlmu + pelgum, ngidf/build_coverage.py gumbel_fit) and the
app's parametric bootstrap (quagum(runif(n)), refit, percentiles; build_coverage.py k_table). The k values drawn in
the figures are those of the coverage's ci_k_table attribute, read from a fit coverage file.

Writes docs/images/gumbel/*.png and prints the numbers quoted in the guide.

    python -I scripts/reports/gumbel_guide_figures.py <ngidf_places_fit.nc> [--out-dir docs/images/gumbel]
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from netCDF4 import Dataset  # noqa: E402

EULER = 0.5772156649015329
XI, A, N = 20.0, 5.0, 31
RPS = [2, 5, 10, 25, 50, 100, 500]
INK, ORG, FAN, MUTE = '#111214', '#e84600', '#9aa0a8', '#575a62'
T_CURVE = np.geomspace(1.02, 500, 200)


def yT(T):
    return -np.log(-np.log(1 - 1 / np.asarray(T, 'f8')))


def fit(x):
    """L-moment Gumbel fit along the last axis: (xi, alpha), as lmom::pelgum(samlmu(x))."""
    x = np.sort(np.asarray(x, 'f8'), axis=-1)
    n = x.shape[-1]
    b0 = x.mean(-1)
    b1 = (x * (np.arange(n) / (n - 1))).sum(-1) / n
    a = (2 * b1 - b0) / np.log(2)
    return b0 - EULER * a, a


def draw(rng, shape, xi=XI, a=A):
    """quagum(runif(n)): depths read off the parent curve at random non-exceedance probabilities."""
    u = rng.random(shape)
    return xi - a * np.log(-np.log(u)), u


def axes_T(ax, ymax, ylabel='depth (mm)', ymin=0):
    ax.set_xscale('log')
    ax.set_xticks([1, 2, 5, 10, 25, 50, 100, 500])
    ax.set_xticklabels(['1', '2', '5', '10', '25', '50', '100', '500'])
    ax.set_xlim(1, 500)
    ax.set_ylim(ymin, ymax)
    ax.set_xlabel('return period T (years, log scale)', fontsize=9)
    ax.set_ylabel(ylabel, fontsize=9)
    style(ax)


def style(ax):
    ax.grid(True, color='#e3e5e8', lw=0.8)
    ax.set_axisbelow(True)
    for s in ('top', 'right'):
        ax.spines[s].set_visible(False)
    ax.tick_params(labelsize=8, color='#bbbbbb')


def save(fig, path):
    fig.tight_layout()
    fig.savefig(path, facecolor='white', dpi=150)
    plt.close(fig)
    print(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('fit_nc', help='a fit coverage file (ngidf_places_fit.nc) for its ci_k_table attribute')
    ap.add_argument('--out-dir', type=Path,
                    default=Path(__file__).resolve().parents[2] / 'docs/images/gumbel')
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with Dataset(args.fit_nc, 'r') as nc:
        k = json.loads(nc.ci_k_table)
    P = np.array(k['probabilities'])
    KT = {int(n): (np.array(k['k_lower'][n]), np.array(k['k_upper'][n])) for n in k['k_lower']}
    col = {T: int(np.argmin(np.abs(P - (1 - 1 / T)))) for T in RPS}

    # ---- the illustrative record: 31 values whose L-moment fit is exactly xi 20, alpha 5
    z = -np.log(-np.log(np.random.default_rng(11).random(N)))
    x0, a0 = fit(z)
    obs = XI + A * (z - x0) / a0
    l1 = obs.mean()
    srt = np.sort(obs)
    l2 = 2 * (srt * np.arange(N) / (N - 1)).sum() / N - l1
    print(f'record: lambda1 {l1:.2f} mm, lambda2 {l2:.3f} mm, alpha {l2 / np.log(2):.3f}, '
          f'xi {l1 - EULER * l2 / np.log(2):.3f}')

    # 1. the annual maxima
    fig, ax = plt.subplots(figsize=(8, 2.8))
    top3 = np.argsort(obs)[-3:]
    ax.bar(np.arange(1, N + 1), obs, color=[INK if i in top3 else FAN for i in range(N)], width=0.7)
    ax.set_xlabel('year of record (the three largest are darker)', fontsize=9)
    ax.set_ylabel('annual maximum (mm)', fontsize=9)
    ax.set_xlim(0.3, N + 0.7)
    style(ax)
    save(fig, args.out_dir / 'annual_maxima.png')

    # 2. Gumbel probability plot: ranked values at Weibull plotting positions, with the fitted curve
    fig, ax = plt.subplots(figsize=(8, 4))
    desc = np.sort(obs)[::-1]
    Tpp = (N + 1) / np.arange(1, N + 1)
    ax.plot(T_CURVE, XI + A * yT(T_CURVE), color=INK, lw=2.5, label='Gumbel curve, ξ = 20 mm, α = 5 mm')
    ax.plot(Tpp, desc, 'o', color=INK, mec='white', ms=6, label='annual maximum at its plotting position (n + 1) / rank')
    for r, (dx, dy) in zip((1, 2, 3), ((-8, 8), (-8, 10), (-8, 10))):
        ax.annotate(f'rank {r} → T = {(N + 1) / r:.3g}', (Tpp[r - 1], desc[r - 1]), xytext=(dx, dy),
                    textcoords='offset points', ha='right', fontsize=8)
    ax.text(300, XI + A * yT(300) + 2, 'x = ξ + α·y', ha='right', fontsize=9)
    axes_T(ax, 70)
    ax.legend(loc='upper left', frameon=False, fontsize=8)
    save(fig, args.out_dir / 'probability_plot.png')

    # 3. what xi and alpha do
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True)
    for v, ls in ((15, ':'), (20, '-'), (25, '--')):
        axs[0].plot(T_CURVE, v + A * yT(T_CURVE), color=INK, ls=ls, lw=2, label=f'ξ = {v} mm')
    for v, ls in ((3, ':'), (5, '-'), (7, '--')):
        axs[1].plot(T_CURVE, XI + v * yT(T_CURVE), color=ORG, ls=ls, lw=2, label=f'α = {v} mm')
    axs[0].set_title('ξ moves the whole curve up or down (α = 5 mm)', fontsize=9, loc='left')
    axs[1].set_title('α sets how steeply it climbs (ξ = 20 mm)', fontsize=9, loc='left')
    for ax in axs:
        axes_T(ax, 70)
        ax.legend(loc='upper left', frameon=False, fontsize=8)
    axs[1].set_ylabel('')
    save(fig, args.out_dir / 'xi_alpha.png')

    # 4. a fan of bootstrapped curves
    rng = np.random.default_rng(5)
    xs, _ = draw(rng, (200, N))
    bx, ba = fit(xs)
    Tb = np.geomspace(1.02, 500, 60)
    fanc = bx[:, None] + ba[:, None] * yT(Tb)[None, :]
    fig, ax = plt.subplots(figsize=(8, 4))
    for c in fanc:
        ax.plot(Tb, c, color=FAN, lw=0.6, alpha=0.5)
    ax.plot(Tb, np.percentile(fanc, 5, axis=0), color=INK, lw=1.6, ls='--', label='5th and 95th percentiles (≈ 90% band)')
    ax.plot(Tb, np.percentile(fanc, 95, axis=0), color=INK, lw=1.6, ls='--')
    ax.plot(T_CURVE, XI + A * yT(T_CURVE), color=INK, lw=2.8, label='true curve (the parent)')
    ax.plot([], [], color=FAN, lw=1.5, label='200 bootstrapped curves')
    axes_T(ax, 70)
    ax.legend(loc='upper left', frameon=False, fontsize=8)
    save(fig, args.out_dir / 'bootstrap_fan.png')

    # 5. one synthetic record, step by step (a stormy record: its largest year is rarer than 100 years)
    rng = np.random.default_rng(2026)
    for _ in range(10000):
        d, u = draw(rng, N)
        if u.max() > 0.99:
            break
    o = np.argsort(d)[::-1]
    d, u = d[o], u[o]
    t_true = 1 / (1 - u)
    t_pp = (N + 1) / np.arange(1, N + 1)
    rx, ra = fit(d)
    many, _ = draw(np.random.default_rng(8), (150, N))
    mx, ma = fit(many)
    fig, axs = plt.subplots(2, 2, figsize=(10, 7.2))
    titles = ['1. Draw 31 synthetic years on the parent curve\n(each at its true return period 1 / (1 − F))',
              '2. Keep only the depths; rank them and place each at\nits plotting position (n + 1) / rank',
              '3. Fit a Gumbel to the 31 depths (L-moments):\none bootstrapped curve',
              '4. Repeat; the 5th and 95th percentiles of many\nbootstrapped curves are the band']
    for ax, t in zip(axs.flat, titles):
        ax.plot(T_CURVE, XI + A * yT(T_CURVE), color=INK, lw=2.4)
        ax.set_title(t, fontsize=9, loc='left')
        axes_T(ax, 75)
    axs[0, 0].plot(np.minimum(t_true, 500), d, 'o', color=ORG, mec='white', ms=6)
    axs[0, 0].annotate(f'largest year: drawn at T ≈ {t_true[0]:.0f} yr', (min(t_true[0], 500), d[0]),
                       xytext=(-8, 6), textcoords='offset points', ha='right', fontsize=8, color=ORG)
    ax = axs[0, 1]
    for a_, b_, y_ in zip(np.minimum(t_true, 500), t_pp, d):
        ax.annotate('', (b_, y_), (a_, y_), arrowprops=dict(arrowstyle='->', color=ORG, lw=0.8, alpha=0.7))
    ax.plot(np.minimum(t_true, 500), d, 'o', mfc='none', mec=ORG, ms=5, alpha=0.6)
    ax.plot(t_pp, d, 'o', color=ORG, mec='white', ms=6)
    ax.annotate('rank 1: placed at 32 yr', (t_pp[0], d[0]), xytext=(-8, 6), textcoords='offset points', ha='right',
                fontsize=8, color=ORG)
    ax = axs[1, 0]
    ax.plot(t_pp, d, 'o', color=ORG, mec='white', ms=5, alpha=0.8)
    ax.plot(T_CURVE, rx + ra * yT(T_CURVE), color=ORG, lw=2.2)
    ax.annotate(f'100-yr depth: {rx + ra * yT(100):.1f} mm\n(true curve: {XI + A * yT(100):.1f} mm)',
                (100, rx + ra * yT(100)), xytext=(-10, 10), textcoords='offset points', ha='right', fontsize=8,
                color=ORG)
    ax = axs[1, 1]
    fan2 = mx[:, None] + ma[:, None] * yT(Tb)[None, :]
    for c in fan2:
        ax.plot(Tb, c, color=FAN, lw=0.5, alpha=0.5)
    ax.plot(Tb, np.percentile(fan2, 5, axis=0), color=INK, lw=1.5, ls='--')
    ax.plot(Tb, np.percentile(fan2, 95, axis=0), color=INK, lw=1.5, ls='--')
    ax.plot(T_CURVE, XI + A * yT(T_CURVE), color=INK, lw=2.4)
    save(fig, args.out_dir / 'bootstrap_steps.png')
    print('stormy record, five largest years: depth, true T, plotting position')
    for r in range(5):
        print(f'  rank {r + 1}: {d[r]:.1f} mm, true T {t_true[r]:.1f} yr, plotted at {t_pp[r]:.1f} yr')
    print(f'  this record: xi* {rx:.2f}, alpha* {ra:.2f}, 100-yr {rx + ra * yT(100):.1f} mm')

    # 6. one set of random F's, three curves: (depth - xi) / alpha comes out the same
    u = np.random.default_rng(31).random(N)
    zs = -np.log(-np.log(u))
    print('same F values, three curves (first three F:', ', '.join(f'{v:.3f}' for v in u[:3]), ')')
    for xi, a in ((0, 1), (20, 5), (6, 1.5)):
        fx, fa = fit(xi + a * zs)
        q = fx + fa * yT(100)
        print(f'  xi {xi}, alpha {a}: depths {", ".join(f"{v:.2f}" for v in (xi + a * zs)[:3])}; refit xi* {fx:.3f}, '
              f'alpha* {fa:.3f}; 100-yr {q:.2f}; (depth - xi) / alpha = {(q - xi) / a:.4f}')

    # 7. three different curves, each with its own bootstrap: mm, then standard units
    panels = [('NG-IDF, 24 h, snowy interior place', 20, 5, 3), ('Precipitation, 1 h, dry place', 6, 1.5, 17),
              ('NG-IDF, 72 h, wet coastal place', 45, 12, 29)]
    kl, ku = KT[N]
    fig, axs = plt.subplots(2, 3, figsize=(11, 6.4))
    for j, (title, xi, a, seed) in enumerate(panels):
        bxs, _ = draw(np.random.default_rng(seed), (300, N), xi, a)
        fx, fa = fit(bxs)
        fanc = fx[:, None] + fa[:, None] * yT(Tb)[None, :]
        for row, std in ((0, False), (1, True)):
            ax = axs[row, j]
            tr = (lambda v: (v - xi) / a) if std else (lambda v: v)
            for c in fanc:
                ax.plot(Tb, tr(c), color=FAN, lw=0.5, alpha=0.45)
            ax.plot(Tb, tr(np.percentile(fanc, 5, axis=0)), color=INK, lw=1.4, ls='--')
            ax.plot(Tb, tr(np.percentile(fanc, 95, axis=0)), color=INK, lw=1.4, ls='--')
            ax.plot(T_CURVE, tr(xi + a * yT(T_CURVE)), color=INK, lw=2.2)
            for T in RPS[1:]:
                lo, hi = xi + a * kl[col[T]], xi + a * ku[col[T]]
                ax.plot([T, T], [tr(lo), tr(hi)], color=ORG, lw=3.5, solid_capstyle='round')
            if std:
                axes_T(ax, 10, 'standard units (depth − ξ) / α' if j == 0 else '', ymin=-2)
            else:
                axes_T(ax, (xi + a * 9) * 1.02, 'depth (mm)' if j == 0 else '')
                ax.set_title(f'{title}\nξ = {xi:g} mm, α = {a:g} mm', fontsize=9, loc='left')
    save(fig, args.out_dir / 'k_collapse.png')

    # 8. the k table itself: standard curve, its bootstrap fan, and k_lower..k_upper (n_fit 31)
    fx, fa = fit(draw(np.random.default_rng(3), (200, N), 0, 1)[0])
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for c in fx[:, None] + fa[:, None] * yT(Tb)[None, :]:
        ax.plot(Tb, c, color=FAN, lw=0.5, alpha=0.5)
    ax.plot(T_CURVE, yT(T_CURVE), color=INK, lw=2.6, label='standard curve, ξ = 0 and α = 1 (its depth is y)')
    ax.plot([], [], color=FAN, lw=1.5, label='200 bootstrapped curves')
    ax.plot([], [], color=ORG, lw=3.5, label='k_lower to k_upper (n_fit = 31)')
    for T in RPS:
        lo, hi = kl[col[T]], ku[col[T]]
        ax.plot([T, T], [lo, hi], color=ORG, lw=4, solid_capstyle='round')
        ax.plot(T, yT(T), 'o', color=INK, ms=4)
        ha, dx = ('right', -7) if T == 500 else ('left', 7)
        ax.annotate(f'{hi:.2f}', (T, hi), xytext=(dx, 0), textcoords='offset points', ha=ha, va='center', fontsize=8)
        ax.annotate(f'{lo:.2f}', (T, lo), xytext=(dx, 0), textcoords='offset points', ha=ha, va='center', fontsize=8)
    axes_T(ax, 10, 'standard depth', ymin=-2)
    ax.legend(loc='upper left', frameon=False, fontsize=8)
    save(fig, args.out_dir / 'k_table.png')

    # numbers quoted in the guide
    j = col[100]
    print(f'100-yr, n 31: y {yT(100):.4f}; k {kl[j]:.4f} .. {ku[j]:.4f}; '
          f'band {XI + A * kl[j]:.2f} .. {XI + A * ku[j]:.2f} mm around {XI + A * yT(100):.2f} mm')
    # how far the app's 500-draw band scatters around the k-table band
    rng = np.random.default_rng(500)
    los, his = [], []
    for _ in range(2000):
        bx_, ba_ = fit(draw(rng, (500, N))[0])
        q = bx_ + ba_ * yT(100)
        los.append(np.percentile(q, 5))
        his.append(np.percentile(q, 95))
    print(f'500-draw band at 100 yr (xi 20, alpha 5): lower {np.mean(los):.2f} ± {np.std(los):.2f} mm, '
          f'upper {np.mean(his):.2f} ± {np.std(his):.2f} mm (mean ± 1 sd of 2000 repeats)')


if __name__ == '__main__':
    main()
