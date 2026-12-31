"""Turn a captured MHCCA dashboard session into the recovered-score CSVs.

Usage: python3 extract_scores.py <capture-dir> <out-dir>

<capture-dir> is what capture-dashboard.mjs writes: messages.json (every
shiny:message the page received) and pop_table.json (the population-weighted
rank table's server response). Three CSVs are written:

- cvi-scores.csv: FSA, observed and projected CVI scores and perceived climate
  anxiety, read from the two Plotly scatters on the "Vulnerability Perception
  Discrepancy" tab (x = CVI, y = anxiety, text = FSA). Exact values.
- cvi-normalized.csv: each Leaflet layer's position 0-1 on the dashboard's
  light blue -> orange -> red ramp (interpolated in CIE Lab across the layer's
  min-max), recovered from the polygon fill colours. Approximate: the nearest
  of 4,001 ramp steps; a fill more than 3 Delta E from the ramp is left blank.
- pop-weighted-ranks.csv: the dashboard's own population-weighted ranks.
"""
import csv
import json
import sys
from pathlib import Path

RAMP = ['#ADD8E6', '#FFA500', '#FF0000']
STEPS = 4000
MAX_DELTA_E = 3
# (Leaflet output, its legend title) -> column. Every indicator choice redraws the
# map with its own legend, so the title says which layer a draw is.
LAYERS = {
    ('observed_map', 'Exposure'): 'obs_exposure',
    ('observed_map', 'Sensitivity'): 'obs_sensitivity',
    ('observed_map', 'Adaptive Capacity'): 'obs_adaptive_capacity',
    ('observed_map', 'Climate Vulnerability'): 'obs_cvi',
    ('projected_map', 'Exposure'): 'proj_exposure',
    ('projected_map', 'Sensitivity'): 'proj_sensitivity',
    ('projected_map', 'Adaptive Capacity'): 'proj_adaptive_capacity',
    ('projected_map', 'Climate Vulnerability'): 'proj_cvi',
    ('pop_map', 'Population-Weighted Observed Climate Vulnerability'): 'popw_obs_cvi',
    ('pop_map', 'Population-Weighted Projected Climate Vulnerability'): 'popw_proj_cvi',
    ('dis_map', 'Observed Vulnerability Discrepancy'): 'discrepancy_obs',
    ('dis_map', 'Projected & Observed Vulnerability Discrepancy'): 'discrepancy_proj',
    ('dis_map', 'Perceived Climate Anxiety'): 'anxiety',
}


def srgb_to_linear(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lab(hex_colour):
    r, g, b = (srgb_to_linear(int(hex_colour[i:i + 2], 16)) for i in (1, 3, 5))
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def ramp():
    stops = [lab(c) for c in RAMP]
    out = []
    for i in range(STEPS + 1):
        t = i / STEPS
        s = t * (len(stops) - 1)
        k = min(int(s), len(stops) - 2)
        u = s - k
        out.append((t, [stops[k][j] + (stops[k + 1][j] - stops[k][j]) * u for j in range(3)]))
    return out


def position(fill, steps):
    if not isinstance(fill, str) or not fill.startswith('#'):
        return None
    target = lab(fill)
    t, distance = min(((t, sum((p[j] - target[j]) ** 2 for j in range(3)) ** 0.5) for t, p in steps), key=lambda z: z[1])
    return round(t, 4) if distance <= MAX_DELTA_E else None


def draws(message):
    """Each full Leaflet redraw in a message: (output, legend title, FSAs, fills)."""
    for output, widget in message.get('values', {}).items():
        if not isinstance(widget, dict) or 'calls' not in widget.get('x', {}):
            continue
        calls = widget['x']['calls']
        title = next((c['args'][0].get('title') for c in calls if c['method'] == 'addLegend'), None)
        for call in calls:
            if call['method'] == 'addPolygons' and isinstance(call['args'][6], list) and len(call['args'][6]) == 193:
                yield output, title, call['args'][6], call['args'][3]['fillColor']


def main(capture, out):
    messages = [entry['m'] for entry in json.loads((capture / 'messages.json').read_text())]
    out.mkdir(parents=True, exist_ok=True)

    scatters = {}
    for message in messages:
        for name in ('dis_plot', 'dis_plot_proj'):
            widget = message.get('values', {}).get(name)
            if isinstance(widget, dict):
                trace = widget['x']['data'][0]
                scatters[name] = dict(zip(trace['text'], zip(trace['x'], trace['y'])))
    observed, projected = scatters['dis_plot'], scatters['dis_plot_proj']
    assert len(observed) == 193 and observed.keys() == projected.keys()
    with (out / 'cvi-scores.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['FSA', 'observed_cvi_pca', 'projected_observed_cvi_pca', 'perceived_climate_anxiety'])
        for fsa, (x, y) in observed.items():
            assert projected[fsa][1] == y
            writer.writerow([fsa, repr(x), repr(projected[fsa][0]), '' if y is None else repr(y)])

    steps = ramp()
    columns, order = {}, None
    for message in messages:
        for output, title, fsas, fills in draws(message):
            name = LAYERS.get((output, title))
            if name:
                order = order or fsas
                columns[name] = {fsa: position(fill, steps) for fsa, fill in zip(fsas, fills)}
    missing = [name for name in LAYERS.values() if name not in columns]
    assert not missing, f'layers not captured: {missing}'
    with (out / 'cvi-normalized.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['FSA', *LAYERS.values()])
        for fsa in order:
            writer.writerow([fsa, *('' if columns[c][fsa] is None else columns[c][fsa] for c in LAYERS.values())])

    table = json.loads((capture / 'pop_table.json').read_text())
    assert table['recordsTotal'] == 193 and len(table['data']) == 193
    with (out / 'pop-weighted-ranks.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['FSA', 'location_name', 'popw_obs_rank', 'popw_proj_rank'])
        for _, fsa, name, observed_rank, projected_rank in table['data']:
            writer.writerow([fsa, name, observed_rank, projected_rank])


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]))
