"""Draw the README's two diagrams as SVG, each in a light and a dark version.

  docs/images/ngidf_overview_{light,dark}.svg   from H. Yan's app to the web page
  docs/images/ngidf_pipeline_{light,dark}.svg   the stages in order: what each reads, what it writes

The README shows them with <picture>, so GitHub picks the version for the reader's theme. The layout is
plain code (no layout engine): the text below is the place to edit, and widths are fixed, so keep lines short.

    python3 -I scripts/reports/readme_diagrams.py [--out-dir docs/images]
"""
import argparse
from pathlib import Path
from xml.sax.saxutils import escape

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"
# GitHub's page colours, so the diagrams sit on the README like part of it
THEMES = {
    'light': dict(bg='#ffffff', fg='#1f2328', muted='#59636e', line='#818b98', rule='#d1d9e0',
                  stripe='#f6f8fa', stage='#ddf4ff', stage_edge='#54aeff', stage_fg='#0a3069',
                  prod='#fff1ec', prod_edge='#e8431a', prod_fg='#8a2104', serve='#f6f8fa', serve_edge='#afb8c1'),
    'dark': dict(bg='#0d1117', fg='#e6edf3', muted='#9198a1', line='#6e7681', rule='#3d444d',
                 stripe='#151b23', stage='#0c2d4f', stage_edge='#1f6feb', stage_fg='#cae8ff',
                 prod='#3a1a10', prod_edge='#f0683f', prod_fg='#ffd8cc', serve='#151b23', serve_edge='#3d444d'),
}


def text(x, y, s, size=12, fill='fg', anchor='start', weight=400, mono=False, spacing=None):
    ls = f' letter-spacing="{spacing}"' if spacing else ''
    return (f'<text x="{x}" y="{y}" font-family="{MONO if mono else SANS}" font-size="{size}" '
            f'font-weight="{weight}" fill="{{{fill}}}" text-anchor="{anchor}"{ls}>{escape(s)}</text>')


def arrow(x1, y1, x2, y2, color='line', width=1.6):
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{{{color}}}" stroke-width="{width}" '
            f'marker-end="url(#head)"/>')


def tag(cx, cy, label):
    """A small dashed pill with bold text, centred on (cx, cy)."""
    w = len(label) * 6.9 + 22
    return (f'<rect x="{cx - w / 2}" y="{cy - 11}" width="{w}" height="22" rx="11" fill="{{bg}}" '
            f'stroke="{{stage_edge}}" stroke-width="1.5" stroke-dasharray="5 3"/>'
            + text(cx, cy + 4, label, 12, 'stage_fg', 'middle', 700))


def svg(w, h, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'role="img" aria-label="{escape(title)}">\n<title>{escape(title)}</title>\n'
            '<defs><marker id="head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{line}"/></marker></defs>\n'
            f'<rect width="{w}" height="{h}" fill="{{bg}}"/>\n' + '\n'.join(body) + '\n</svg>\n')


# ------------------------------------------------------------------------------------------ overview
OVERVIEW = [  # (title, line 1, line 2, style)
    ('NG-IDF app code', 'Python + R,', 'no Docker', 'stage'),
    ('Pipeline', '37 stages, about', '7,000 model runs', 'stage'),
    ('Package', 'QC report (PDF) and', 'Rasdaman files', 'prod'),
    ('Rasdaman (Zeus)', 'fit coverages,', 'ingested by hand', 'serve'),
    ('SNAP API', 'curve and band', 'from ξ, α and k', 'serve'),
    ('Web page', 'plots and', 'CSV download', 'serve'),
]


def overview():
    W, H, bw, gap, y0, bh = 960, 162, 136, 28, 50, 76
    body = []
    xs = [2 + i * (bw + gap) for i in range(len(OVERVIEW))]
    # the two halves: computed once, served on request
    for (a, b), label in (((0, 2), 'Once per release, on Chinook'), ((3, 5), 'Each time someone asks for a curve')):
        x1, x2 = xs[a], xs[b] + bw
        body.append(f'<path d="M{x1},{y0 - 12} V{y0 - 20} H{x2} V{y0 - 12}" fill="none" stroke="{{rule}}" stroke-width="1.5"/>')
        half = len(label) * 3.9 + 12                      # about half the label's width at 12.5 px, plus a margin
        body.append(f'<rect x="{(x1 + x2) / 2 - half}" y="{y0 - 31}" width="{2 * half}" height="20" fill="{{bg}}"/>')
        body.append(text((x1 + x2) / 2, y0 - 16, label, 12.5, 'muted', 'middle', 600))
    for x, (t, l1, l2, style) in zip(xs, OVERVIEW):
        fill, edge, fg = {'stage': ('stage', 'stage_edge', 'stage_fg'), 'prod': ('prod', 'prod_edge', 'prod_fg'),
                          'serve': ('serve', 'serve_edge', 'fg')}[style]
        body.append(f'<rect x="{x}" y="{y0}" width="{bw}" height="{bh}" rx="8" fill="{{{fill}}}" '
                    f'stroke="{{{edge}}}" stroke-width="1.5"/>')
        body.append(text(x + bw / 2, y0 + 27, t, 13, fg, 'middle', 650))
        body.append(text(x + bw / 2, y0 + 47, l1, 12, 'muted', 'middle'))
        body.append(text(x + bw / 2, y0 + 63, l2, 12, 'muted', 'middle'))
    for x in xs[:-1]:
        body.append(arrow(x + bw + 4, y0 + bh / 2, x + bw + gap - 4, y0 + bh / 2, width=2))
    body.append(text(W / 2, H - 12, 'Nothing runs when someone asks for a curve: Rasdaman returns stored numbers, '
                     'and the SNAP API applies one formula.', 12, 'muted', 'middle'))
    return svg(W, H, body, 'From the NG-IDF app to the web page')


# ------------------------------------------------------------------------------------------ pipeline
# Each phase: (caption, [(stage, what it does, [reads], [writes], style)]). Reads are from outside the
# pipeline; each stage also uses the outputs of the stages above it. Writes are relative to the stage's
# directory, $DATA_ROOT/stages/<stage>/<fingerprint>/, except in the last phase.
PIPELINE = [
    ('Set up', [
        ('app', 'NG-IDF app code (Python + R, no Docker)', ['github.com/ua-snap/NG_IDF', 'tag app-a582a5c (pinned commit)'],
         ['out/app/  (the app at that commit)', 'out/appinfo.json  (method settings)'], 'stage'),
        ('inputs', 'Check source checksums', ['raw/*/SHA256SUMS'], ['out/inputs.json'], 'stage'),
        ('places', 'Model cells, 565 places', ['raw/earthmaps_places/', 'communities_20261117.json',
                                              'WRF and CESM grid files (archive)'], ['out/places_ak.csv'], 'stage'),
    ]),
    ('Prepare the inputs (side by side)', [
        ('defaults', 'Land cover, LAI, height', ['raw/nlcd_2016_ak/', 'raw/glass_lai_2016_500m/',
                                                'raw/landfire_evh_2016_ak/', "raw/hyan_20261208/  (H. Yan's table)"],
         ['out/place_defaults.csv'], 'stage'),
        ('extract (11)', 'Raw WRF/CESM values', ['/import/beegfs/CMIP6/arctic-cmip6/',
                                                'NG-IDL-Full-Forcing/whole_AK_forcing/'],
         ['out/<dataset>/block_<year>.npz'], 'stage'),
        ('forcing (12)', 'Weather for every cell', ['raw/daymet_v4_pixels/', 'raw/glo90_dem/',
                                                    "raw/hyan_20261208/  (elevation)"],
         ['out/<dataset>/data_<lat>_<lon>', "out/validation.json  (vs H. Yan's files)"], 'stage'),
        ('dhsvm', 'Compile DHSVM 3.2 from source', [], ['out/DHSVM3.2'], 'stage'),
    ]),
    ('Run the model', [
        ('reference', "5 places, H. Yan's inputs", ['/import/beegfs/CMIP6/arctic-cmip6/NG-IDL/',
                                                    "(H. Yan's own forcing files)"],
         ['out/reference.json', 'out/runs/'], 'stage'),
        ('runs', '6,700 runs, default land cover', [], ['out/<place>/<dataset>/result.npz'], 'stage'),
        ('runs_landcover', 'The other land covers', ['ngidf/landcover.py', '(default LAI/height, H. Yan rule TBD)'],
         ['out/<place>/<cover>/<dataset>/result.npz', 'out/landcover_table.csv'], 'stage'),
    ]),
    ('Assemble and check', [
        ('coverage', 'Three coverages, recipes', [],
         ['out/ngidf_places.nc  out/ngidf_places_am.nc', 'out/ngidf_places_fit.nc  out/*inputs.csv'], 'stage'),
        ('qa', 'Checks and HTML report', [], ['out/report.html  out/qa.json'], 'stage'),
    ]),
    ('Deliver', [
        ('package', 'QC package, every flow run', [],
         ['$DATA_ROOT/packages/<time>_<model>_<run>/', 'ngidf_qc_*.pdf  rasdaman/'], 'prod'),
        ('Rasdaman on Zeus', 'Ingested by hand', [], ['ngidf_places_fit', 'ngidf_places_fit_all_landcover'], 'serve'),
        ('SNAP API', 'Serves the web page', [], ['curves, bands and CSV, on request'], 'serve'),
    ]),
]


# The earlier stages each one reads (ngidf/pipeline.py, Stage.needs, without the environment stages)
USES = {
    'places': ['inputs', 'app'],
    'defaults': ['places'],
    'extract (11)': ['places'],
    'forcing (12)': ['extract (11)', 'places', 'inputs'],
    'dhsvm': ['app (its DHSVM source)'],
    'reference': ['app', 'dhsvm', 'places'],
    'runs': ['places', 'defaults', 'forcing (12)', 'dhsvm', 'app', 'reference'],
    'runs_landcover': ['places', 'defaults', 'forcing (12)', 'dhsvm', 'app', 'reference'],
    'coverage': ['runs', 'runs_landcover', 'places', 'defaults', 'app'],
    'qa': ['coverage', 'runs', 'runs_landcover'],
    'package': ['coverage', 'qa', "every stage's checks"],
    'Rasdaman on Zeus': ['package (rasdaman/ folder)'],
    'SNAP API': ['Rasdaman on Zeus'],
}


def wrap_uses(names, width=40):
    """'from above: a, b, c' over as many lines as needed."""
    lines, cur = [], 'from above: '
    for i, n in enumerate(names):
        piece = n + (', ' if i < len(names) - 1 else '')
        if len(cur) + len(piece) > width and cur.strip():
            lines.append(cur.rstrip())
            cur = ''
        cur += piece
    lines.append(cur.rstrip())
    return lines


def pipeline():
    W = 960
    LX, CX0, CX1, RX = 307, 347, 613, 653          # left text right edge, centre box, right text start
    LINE, CAP, GAP = 15, 34, 16
    body = []
    y = 8
    body.append(text(LX, y + 14, 'READS', 12, 'muted', 'end', 700, spacing=1))
    body.append(text(LX, y + 30, 'raw/ is $DATA_ROOT/raw/', 11.5, 'muted', 'end', mono=True))
    body.append(text(LX, y + 45, 'from above: outputs of earlier stages', 11.5, 'muted', 'end'))
    body.append(text((CX0 + CX1) / 2, y + 14, 'STAGE', 12, 'muted', 'middle', 700, spacing=1))
    body.append(text((CX0 + CX1) / 2, y + 30, 'in the order they run', 11.5, 'muted', 'middle'))
    body.append(text(RX, y + 14, 'WRITES', 12, 'muted', 'start', 700, spacing=1))
    body.append(text(RX, y + 30, 'out/ is $DATA_ROOT/stages/', 11.5, 'muted', mono=True))
    body.append(text(RX + 62, y + 45, '<stage>/<fingerprint>/out/', 11.5, 'muted', mono=True))   # under 'stages/'
    y += 56
    body.append(f'<line x1="0" y1="{y}" x2="{W}" y2="{y}" stroke="{{rule}}" stroke-width="1"/>')
    y += 8
    body.append(f'<rect x="1" y="{y}" width="{W - 2}" height="44" rx="8" fill="{{bg}}" stroke="{{stage_edge}}" '
                f'stroke-width="1.5" stroke-dasharray="6 4"/>')
    body.append(text(W / 2, y + 18, 'No Docker, no container', 13, 'stage_fg', 'middle', 700))
    body.append(text(W / 2, y + 35, "Every job runs the app's code directly, in conda environments built by env_ngidf, "
                     'env_msim, env_geo and env_report (out/env/, from config/*.lock.txt)', 11.5, 'muted', 'middle'))
    y += 52
    prev_bottom = None
    stripes, content = [], []
    for k, (caption, rows) in enumerate(PIPELINE):
        top = y
        parallel = 'side by side' in caption
        content.append(text(0, y + 21, caption.upper(), 11.5, 'stage_fg' if k < 4 else 'prod_fg', 'start', 700,
                            spacing=0.8))
        y += CAP
        for j, (name, what, reads, writes, style) in enumerate(rows):
            left = [(r, 'path') for r in reads]
            left += [(u, 'uses') for u in (wrap_uses(USES[name]) if name in USES else [])]
            bh = max(46, max(len(left), len(writes)) * LINE + 16)
            if parallel and j > 0:
                pass                                       # independent stages: no arrow between them
            elif parallel and j == 0 and k + 1 < len(PIPELINE):
                content.append(arrow((CX0 + CX1) / 2, prev_bottom + 2, (CX0 + CX1) / 2, y - 3, width=1.8))
            elif prev_bottom is not None:
                content.append(arrow((CX0 + CX1) / 2, prev_bottom + 2, (CX0 + CX1) / 2, y - 3, width=1.8))
            fill, edge, fg = {'stage': ('stage', 'stage_edge', 'stage_fg'), 'prod': ('prod', 'prod_edge', 'prod_fg'),
                              'serve': ('serve', 'serve_edge', 'fg')}[style]
            content.append(f'<rect x="{CX0}" y="{y}" width="{CX1 - CX0}" height="{bh}" rx="7" fill="{{{fill}}}" '
                           f'stroke="{{{edge}}}" stroke-width="1.4"/>')
            mid = y + bh / 2
            content.append(text((CX0 + CX1) / 2, mid - 3, name, 13.5, fg, 'middle', 700, mono=style == 'stage' or name == 'package'))
            content.append(text((CX0 + CX1) / 2, mid + 14, what, 12, 'muted', 'middle'))
            if left:
                y0 = mid - (len(left) - 1) * LINE / 2 + 4
                for i, (s, kind) in enumerate(left):      # paths in mono; earlier stages in muted sans
                    content.append(text(LX, y0 + i * LINE, s, 11.5, 'muted' if kind == 'uses' else 'fg', 'end',
                                        mono=kind == 'path'))
                content.append(arrow(LX + 6, mid, CX0 - 4, mid))
            if writes:
                y0 = mid - (len(writes) - 1) * LINE / 2 + 4
                for i, s in enumerate(writes):
                    content.append(text(RX, y0 + i * LINE, s, 11.5, 'fg', 'start', mono=True))
                content.append(arrow(CX1 + 4, mid, RX - 6, mid))
            if not (parallel and j < len(rows) - 1):
                prev_bottom = y + bh
            y += bh + GAP
        if k % 2 == 0:
            stripes.append(f'<rect x="0" y="{top}" width="{W}" height="{y - top - GAP / 2}" rx="6" fill="{{stripe}}"/>')
        y += 2
    H = y + 4
    return svg(W, H, body + stripes + content, 'NG-IDF pipeline: each stage, what it reads and what it writes')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out-dir', type=Path, default=Path(__file__).resolve().parents[2] / 'docs/images')
    args = ap.parse_args()
    for name, make in (('ngidf_overview', overview), ('ngidf_pipeline', pipeline)):
        template = make()
        for theme, colors in THEMES.items():
            out = args.out_dir / f'{name}_{theme}.svg'
            s = template
            for k, v in colors.items():
                s = s.replace('{' + k + '}', v)
            out.write_text(s)
            print(out)


if __name__ == '__main__':
    main()
