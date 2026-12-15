"""Land-cover scenarios (Phase 1B): each place run once per Point Mode land cover.

The app's Point Mode offers ten land-cover cards. Phase 1B runs every place with each of them, so the
curves show how NG changes when the cover changes (fire, clearing, development). The coverages get a
`land_cover` axis in the order of CLASSES. A place's default land cover is its Phase 1A run (its own LAI
and canopy height); this module gives the DHSVM class, LAI and canopy height for the other nine, and says
which combinations are plausible (the others are nodata).

STAND-IN, provisional. H. Yan's answer (8 Dec 2026): one regional set of values per class (overstory and
understory height, max LAI and monthly LAI ratios of each layer), with tables for Interior Alaska. The app
cannot take those yet (one LAI-ratio set for both layers, the understory from its CONUS class table), so
until his code or our decision on it:
  * LAI and height: the median over the cells of that class in his Interior table
    (gridcell_current_lulc.csv, version of 8 Dec 2026, columns max_LAI and mean_height_m);
  * Open: LAI 0 and height 0, as the app sets them;
  * Moss: DHSVM class 6, which the app's Moss card sends, with the Grass medians (his table has no moss cells);
  * every combination is plausible.
Only `scenario_values` and `plausible` change when the rule is settled (the app may also need his per-layer LAI).

The live app keeps the cell's own LAI and height when a user clicks another card (Open sets both to 0).
That can't be the rule here: about half the places are Open (LAI 0, height 0), which would give forests
with no leaves and no height.

SCOPE sets which places get the nine other covers: 'reference' (the five reference places, to test the
stages while the rule is a stand-in) or 'all'. Places outside the scope have only their default land cover.
"""
import pandas as pd

# (key, Point Mode card label, DHSVM vegetation class); the index is the coverage's land_cover index
CLASSES = [('open', 'Open', 1), ('evergreen', 'Evergreen forest', 2), ('deciduous', 'Deciduous forest', 3),
           ('mixed', 'Mixed forest', 4), ('crop', 'Crop', 5), ('grass', 'Grassland', 6), ('shrub', 'Shrub', 7),
           ('pasture', 'Pasture', 8), ('wetland', 'Wetland', 9), ('moss', 'Moss', 6)]
INDEX = {k: i for i, (k, _, _) in enumerate(CLASSES)}
SCOPE = 'reference'
RULE = "stand-in: median of the class in H. Yan's Interior table"
RULE_TEXT = (
    "Each place's default land cover uses its own LAI and canopy height (the same run as the default-land-cover "
    "curves). The other land covers are provisional: H. Yan's regional values for a changed cover are not in his "
    "app yet. Until they are, they use the median LAI (max_LAI) and canopy height (mean_height_m) of that class "
    "over the cells of H. Yan's Interior Alaska table (gridcell_current_lulc.csv, version of 8 December 2026); "
    "Open uses LAI 0 and height 0, as the app does; Moss runs as DHSVM class 6 (grass), which the app's Moss "
    "card sends, with the grass medians, because the table has no moss cells.")


def class_medians(author_table):
    """{class: (LAI, height m)}: medians over the cells of each class in H. Yan's table, to 2 dp."""
    t = pd.read_csv(author_table)
    t = t.dropna(subset=['max_LAI', 'mean_height_m'])     # the app runs cells without values as Open
    med = t.groupby(t.dominant_LULC.str.strip().str.lower())[['max_LAI', 'mean_height_m']].median()
    return {c: (round(float(r.max_LAI), 2), round(float(r.mean_height_m), 2)) for c, r in med.iterrows()}


def scenario_values(key, medians):
    """(DHSVM class, LAI, height m) for a place switched to land cover `key` (stand-in rule)."""
    code = CLASSES[INDEX[key]][2]
    if key == 'open':
        return code, 0.0, 0.0
    lai, height = medians['grass' if key == 'moss' else key]
    return code, lai, height


def plausible(place, key):
    """Whether land cover `key` makes sense at this place (stand-in: always)."""
    return True


def scenario_table(defaults, author_table, scope_ids):
    """One row per place with a land cover and per class: the inputs of that run.

    source 'site': the place's default land cover with its own LAI and height (the Phase 1A run);
    source 'stand-in': the values from `scenario_values`. `run` is True for the rows a scenario run is needed
    for (in scope, plausible, not the place's default land cover)."""
    med = class_medians(author_table)
    scope_ids = set(scope_ids)
    rows = []
    for p in defaults[defaults.cover_code >= 0].itertuples(index=False):
        for i, (key, label, _) in enumerate(CLASSES):
            own = key == p.land_cover
            if own:
                code, lai, height, source = int(p.cover_code), float(p.lai), float(p.height_m), 'site'
            else:
                code, lai, height = scenario_values(key, med)
                source = 'stand-in'
            ok = own or plausible(p, key)
            rows.append(dict(id=p.id, land_cover_index=i, land_cover=key, cover_code=code, lai=lai, height_m=height,
                             source=source, plausible=ok, in_scope=own or p.id in scope_ids,
                             run=(not own) and ok and p.id in scope_ids))
    t = pd.DataFrame(rows)
    unknown = sorted(set(defaults.loc[defaults.cover_code >= 0, 'land_cover']) - set(INDEX))
    if unknown:
        raise ValueError(f'land covers not among the Point Mode classes: {unknown}')
    return t
