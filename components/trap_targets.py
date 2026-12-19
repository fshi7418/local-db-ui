"""Target-by-target records for trap and double trap rounds.

Shared by the Trap and Double Trap pages (selectable round table plus a shot grid)
and by the Firearms page (read-only grid for one end).

A round is a run of *units*: a single target in trap, a pair in double trap. Each
unit has `per_unit` cells, one per target, in the order the shooter fired at them:

    trap         trap_target(shot_order, broken)                 one cell per target
    double trap  double_trap_target(pair_number, shot_order, broken)  1st and 2nd shot of each pair

So a double trap pair reads 1/0 (first broken, second missed), 0/1, 1/1 or 0/0.
Stations are not entered; they follow from the round's starting station.
"""
import dash_bootstrap_components as dbc
from dash import html, dcc, callback, Input, Output, State, ctx, no_update
from dash.dash_table import DataTable
from sqlalchemy import text

from models import Session, postgres_session
from models.firearm import TrapTarget, DoubleTrapTarget
from components.skeet_targets import SHOT_CELL_STYLE, SHOT_HEADER_STYLE

HIDDEN = {"display": "none"}
SHOWN = {"display": "block"}

NUM_STATIONS = 5
DEFAULT_UNITS = 25
MAX_UNITS = 200

KINDS = {
    "trap": {
        "label": "trap",
        "round_table": "trap_round",
        "target_table": "trap_target",
        "fk": "trap_round_id",
        "unit_col": "shot_order",
        "order_col": None,
        "model": TrapTarget,
        "per_unit": 1,
        "unit": "target",
        "units": "targets",
    },
    "double_trap": {
        "label": "double trap",
        "round_table": "double_trap_round",
        "target_table": "double_trap_target",
        "fk": "double_trap_round_id",
        "unit_col": "pair_number",
        "order_col": "shot_order",
        "model": DoubleTrapTarget,
        "per_unit": 2,
        "unit": "pair",
        "units": "pairs",
    },
}

ORDER_LABELS = {1: "1st", 2: "2nd"}

MISS_STYLE = {"backgroundColor": "#f8d7da", "fontWeight": "bold"}
TOTAL_STYLE = {"fontWeight": "bold", "backgroundColor": "rgb(240, 240, 240)"}
MISMATCH_STYLE = {"backgroundColor": "#fff3cd", "fontWeight": "bold"}


# ── Layout of a round ───────────────────────────────────────────────────────────

def unit_station(discipline, starting_station, n):
    """Station of the n-th unit (1-based), or None if the starting station is unknown.

    American trap and doubles shoot five targets (pairs) at a station before moving
    on; international disciplines move to the next station after every one.
    """
    if not starting_station:
        return None
    per_station = 1 if (discipline or "").strip().lower() == "international" else NUM_STATIONS
    return (starting_station - 1 + (n - 1) // per_station) % NUM_STATIONS + 1


def cells(kind, n_units):
    """Every (unit, shot order) of a round, in shooting order."""
    per_unit = KINDS[kind]["per_unit"]
    return [(n, k) for n in range(1, n_units + 1) for k in range(1, per_unit + 1)]


# How a round is laid out in a DataTable:
#   trap         one row, one column per target, cells 1 (break) / 0 (miss)
#   double trap  one column per pair and two rows: the 1st shot of every pair on
#                top, the 2nd below; cells are a filled square (break) or an
#                empty one (miss), toggled by clicking
HIT, MISS = "■", "□"
ORDER_COL = "order"

# double trap cells are just the squares: no borders, no padding
DT_CELL_STYLE = {
    "textAlign": "center",
    "padding": "0",
    "minWidth": "16px",
    "width": "16px",
    "maxWidth": "16px",
    "fontSize": "18px",
    "lineHeight": "20px",
    "border": "none",
    "backgroundColor": "transparent",
}
DT_EDIT_CELL_STYLE = {**DT_CELL_STYLE, "cursor": "pointer"}
DT_HEADER_STYLE = {
    "backgroundColor": "white",
    "fontWeight": "bold",
    "fontSize": "12px",
    "border": "none",
    "padding": "2px 0",
    "textAlign": "center",
    "whiteSpace": "normal",
}
ORDER_COL_STYLE = {"fontSize": "11px", "color": "#888", "minWidth": "28px", "width": "28px",
                   "maxWidth": "28px", "textAlign": "right", "paddingRight": "6px"}
# a gap, not a line, between stations
STATION_EDGE = "10px solid white"


def cell_style(kind, editable=False):
    if kind == "trap":
        return SHOT_CELL_STYLE
    return DT_EDIT_CELL_STYLE if editable else DT_CELL_STYLE


def header_style(kind):
    return SHOT_HEADER_STYLE if kind == "trap" else DT_HEADER_STYLE


def cell_id(n):
    """Column id of unit n: a trap target, or a double trap pair (both its rows)."""
    return f"u{n}"


def _symbol(value):
    return "" if value is None else (HIT if value else MISS)


def unit_stations(discipline, starting_station, n_units):
    return [unit_station(discipline, starting_station, n) for n in range(1, n_units + 1)]


def grid_columns(kind, n_units, discipline=None, starting_station=None):
    """DataTable columns for a round; header rows are merged where they repeat.

    Station headers are only shown when the station of every unit is known.
    """
    stations = unit_stations(discipline, starting_station, n_units)
    per_target = (discipline or "").strip().lower() == "international"
    columns = []
    if kind == "double_trap":
        columns.append({"name": [""], "id": ORDER_COL})
    for n, st in zip(range(1, n_units + 1), stations):
        # international moves station every target: a single column only fits the number
        header = "" if st is None else (str(st) if per_target else f"Station {st}")
        if kind == "trap":
            name = [header, str(n)] if st is not None else [str(n)]
            columns.append({"name": name, "id": cell_id(n), "type": "numeric"})
        else:
            columns.append({"name": [header], "id": cell_id(n)})
    return columns


def grid_rows(kind, n_units, values):
    """Table rows for {(unit, order): 1/0}; cells with no value are blank."""
    if kind == "trap":
        return [{cell_id(n): ("" if values.get((n, 1)) is None else values[(n, 1)])
                 for n in range(1, n_units + 1)}]
    return [
        {ORDER_COL: ORDER_LABELS[k],
         **{cell_id(n): _symbol(values.get((n, k))) for n in range(1, n_units + 1)}}
        for k in (1, 2)
    ]


def read_grid(kind, n_units, rows):
    """{(unit, order): raw cell value} from table rows, the inverse of grid_rows."""
    rows = rows or []
    raw = {}
    for n, k in cells(kind, n_units):
        row = rows[k - 1] if len(rows) >= k else {}
        value = row.get(cell_id(n))
        if kind == "double_trap":
            value = {HIT: 1, MISS: 0}.get(value, value)
        raw[(n, k)] = value
    return raw


def grid_styles(kind, n_units, discipline=None, starting_station=None):
    """(style_data_conditional, style_cell_conditional) for a round's grid."""
    if kind == "trap":
        misses = [
            {"if": {"filter_query": f"{{{cell_id(n)}}} = 0", "column_id": cell_id(n)}, **MISS_STYLE}
            for n in range(1, n_units + 1)
        ]
        return misses, []
    # a divider wherever the station changes; with no stations, every five pairs
    stations = unit_stations(discipline, starting_station, n_units)
    edges = [
        {"if": {"column_id": cell_id(n)}, "borderLeft": STATION_EDGE}
        for n in range(2, n_units + 1)
        if (stations[n - 1] != stations[n - 2] if starting_station else (n - 1) % NUM_STATIONS == 0)
    ]
    return [], [{"if": {"column_id": ORDER_COL}, **ORDER_COL_STYLE}] + edges


def toggle_cell(kind, rows, active_cell):
    """Rows with the clicked double trap square flipped, or None if nothing to flip."""
    if kind != "double_trap" or not active_cell or not rows:
        return None
    col, r = active_cell.get("column_id"), active_cell.get("row")
    if col == ORDER_COL or r is None or r >= len(rows) or col not in rows[r]:
        return None
    rows = [dict(row) for row in rows]
    rows[r][col] = MISS if rows[r][col] == HIT else HIT
    return rows


# ── Database ────────────────────────────────────────────────────────────────────

def get_round_info(kind, round_id):
    """One round and its target-by-target record: {(unit, shot order): 1 or 0}."""
    spec = KINDS[kind]
    order = spec["order_col"] or "1"
    try:
        session = Session()
        row = session.execute(text(f"""
            select r.id, r.discipline, r.num_break, r.starting_station, v.visit_date, e.quantity
            from {spec['round_table']} r
            join firearm_end e on r.firearm_end_id = e.id
            join firearm_visit v on e.firearm_visit_id = v.id
            where r.id = :id
        """), {"id": round_id}).fetchone()
        targets = session.execute(text(f"""
            select {spec['unit_col']}, {order}, broken from {spec['target_table']}
            where {spec['fk']} = :id
        """), {"id": round_id}).fetchall()
        session.close()
    except Exception as e:
        print(f"Error querying {spec['label']} round {round_id}: {e}")
        return None
    if not row:
        return None
    return {
        "id": row[0],
        "discipline": row[1],
        "num_break": row[2],
        "starting_station": row[3],
        "visit_date": row[4].strftime("%Y-%m-%d") if row[4] else None,
        "quantity": row[5],
        "targets": {(n, k): 1 if broken else 0 for n, k, broken in targets},
    }


def get_rounds_targets(kind, round_ids):
    """Target-by-target records for several rounds: {round id: {(unit, order): 1/0}}."""
    if not round_ids:
        return {}
    spec = KINDS[kind]
    order = spec["order_col"] or "1"
    try:
        session = Session()
        rows = session.execute(text(f"""
            select {spec['fk']}, {spec['unit_col']}, {order}, broken from {spec['target_table']}
            where {spec['fk']} = any(:ids)
        """), {"ids": list(round_ids)}).fetchall()
        session.close()
    except Exception as e:
        print(f"Error querying {spec['label']} targets: {e}")
        return None
    targets = {}
    for round_id, n, k, broken in rows:
        targets.setdefault(round_id, {})[(n, k)] = 1 if broken else 0
    return targets


def units_on_file(targets):
    return max((n for n, _ in targets), default=0)


def default_units(kind, info):
    """How many targets (pairs) the grid starts with."""
    if info["targets"]:
        return units_on_file(info["targets"])
    # firearm_end.quantity counts cartridges; only American disciplines fire
    # exactly one per target
    quantity = info.get("quantity")
    if quantity and (info.get("discipline") or "").strip().lower() == "american":
        return min(MAX_UNITS, max(1, quantity // KINDS[kind]["per_unit"]))
    return DEFAULT_UNITS


# ── Summaries ───────────────────────────────────────────────────────────────────

def summarize(kind, targets, n_units, discipline=None, starting_station=None):
    """One line on a round's record: breaks, breaks per station, and for double
    trap how each pair went."""
    parts = []
    all_cells = cells(kind, n_units)
    recorded = [targets[c] for c in all_cells if c in targets]
    parts.append(f"{sum(recorded)}/{len(recorded)} broken")

    if starting_station:
        by_station = {}
        for (n, k), hit in targets.items():
            st = unit_station(discipline, starting_station, n)
            hits, total = by_station.get(st, (0, 0))
            by_station[st] = (hits + hit, total + 1)
        parts.append(" ".join(f"St{st} {h}/{t}" for st, (h, t) in sorted(by_station.items())))

    if kind == "double_trap":
        outcomes = pair_outcomes(targets)
        if any(outcomes.values()):
            parts.append(format_outcomes(outcomes))
    return " · ".join(parts)


PAIR_OUTCOMES = {(1, 1): "both", (1, 0): "1st only", (0, 1): "2nd only", (0, 0): "neither"}


def pair_outcomes(targets, outcomes=None):
    """Count double trap pairs by result; pairs missing a shot are skipped."""
    outcomes = outcomes if outcomes is not None else {label: 0 for label in PAIR_OUTCOMES.values()}
    for n in {n for n, _ in targets}:
        first, second = targets.get((n, 1)), targets.get((n, 2))
        if first is not None and second is not None:
            outcomes[PAIR_OUTCOMES[(first, second)]] += 1
    return outcomes


def format_outcomes(outcomes):
    return "pairs: " + ", ".join(f"{label} {count}" for label, count in outcomes.items())


# ── Read-only grids ─────────────────────────────────────────────────────────────

def render_round(kind, targets, discipline=None, starting_station=None):
    """Read-only grid for one round (used on the Firearms page)."""
    n_units = units_on_file(targets)
    data_style, cell_cond = grid_styles(kind, n_units, discipline, starting_station)
    return html.Div([
        DataTable(
            columns=grid_columns(kind, n_units, discipline, starting_station),
            data=grid_rows(kind, n_units, targets),
            merge_duplicate_headers=True,
            style_table={"overflowX": "auto"},
            style_cell=cell_style(kind),
            style_cell_conditional=cell_cond,
            style_header=header_style(kind),
            style_data_conditional=data_style,
        ),
        html.Small(summarize(kind, targets, n_units, discipline, starting_station),
                   className="text-muted"),
    ])


def render_multi_rounds(kind, rounds, targets):
    """Read-only grid for several rounds, in the given order: one row per trap
    round, two (1st and 2nd shots) per double trap round.

    Columns are by position in the round. Stations are shown only when every
    round started at the same station and has the same discipline.
    """
    n_units = max([units_on_file(targets.get(r["ID"], {})) for r in rounds] + [1])
    all_cells = cells(kind, n_units)
    rows_per_round = KINDS[kind]["per_unit"]
    hits_per_col = {c: 0 for c in all_cells}
    recorded_per_col = {c: 0 for c in all_cells}
    data, style = [], []
    for i, r in enumerate(rounds):
        stored = targets.get(r["ID"], {})
        rows = grid_rows(kind, n_units, stored)
        for c in all_cells:
            if stored.get(c) is not None:
                recorded_per_col[c] += 1
                hits_per_col[c] += stored[c]
        hits = sum(stored.values())
        first = len(data)
        rows[0].update({"Round": r["ID"], "Date": r.get("Visit Date"), "Breaks": r.get("Breaks"),
                        "Recorded": f"{hits}/{len(stored)}" if stored else "none"})
        if stored and r.get("Breaks") is not None and hits != r["Breaks"]:
            style.append({"if": {"row_index": first, "column_id": "Recorded"}, **MISMATCH_STYLE})
        if rows_per_round > 1 and i % 2:
            # shade every other double trap round so its two rows read together
            style += [{"if": {"row_index": first + j}, "backgroundColor": "rgb(246, 246, 246)"}
                      for j in range(rows_per_round)]
        data += rows

    tooltips = [{} for _ in data]
    for k in range(1, rows_per_round + 1):
        fractions = {cell_id(n): f"{hits_per_col[(n, k)]}/{recorded_per_col[(n, k)]}"
                     for n in range(1, n_units + 1) if recorded_per_col[(n, k)]}
        if kind == "trap":
            total = dict(fractions)
            tooltips.append({})
        else:
            # a fraction does not fit under a square: show breaks, hover for the fraction
            total = {cell_id(n): hits_per_col[(n, k)] for n in range(1, n_units + 1)
                     if recorded_per_col[(n, k)]}
            total[ORDER_COL] = ORDER_LABELS[k]
            tooltips.append({c: f"{ORDER_LABELS[k]} shot: {f} broken" for c, f in fractions.items()})
        if k == 1:
            all_hits, all_recorded = sum(hits_per_col.values()), sum(recorded_per_col.values())
            total.update({"Round": "Total", "Date": "",
                          "Breaks": sum(r.get("Breaks") or 0 for r in rounds),
                          "Recorded": f"{all_hits}/{all_recorded}" if all_recorded else "none"})
        data.append(total)
        style.append({"if": {"row_index": len(data) - 1}, **TOTAL_STYLE,
                      **({"fontSize": "11px", "backgroundColor": "transparent"}
                         if kind == "double_trap" else {})})

    starts = {(r.get("Start Station"), r.get("Discipline")) for r in rounds}
    start, discipline = next(iter(starts)) if len(starts) == 1 else (None, None)
    columns = grid_columns(kind, n_units, discipline, start)
    data_style, cell_cond = grid_styles(kind, n_units, discipline, start)
    depth = len(columns[-1]["name"])
    info_columns = [{"name": [name] * depth, "id": name} for name in ("Round", "Date", "Breaks", "Recorded")]
    if kind == "double_trap":
        columns[0]["name"] = [""] * depth
    notes = [
        "Columns are by position in the round. Blank cells have no target recorded. "
        "Recorded = breaks / targets on file; it is highlighted when it differs from "
        "the round's Breaks. The Total rows count breaks per position"
        + ("; hover over one for breaks out of rounds recorded." if kind == "double_trap" else ".")
    ]
    if kind == "double_trap":
        notes.insert(0, f"{HIT} break, {MISS} miss; the top row is the 1st shot of each pair.")
    if kind == "double_trap":
        outcomes = None
        for r in rounds:
            outcomes = pair_outcomes(targets.get(r["ID"], {}), outcomes)
        if any(outcomes.values()):
            notes.append(f"Across these rounds, {format_outcomes(outcomes)}.")
    return [
        DataTable(
            columns=info_columns + columns,
            data=data,
            merge_duplicate_headers=True,
            style_table={"overflowX": "auto"},
            style_cell=cell_style(kind),
            style_cell_conditional=[
                {"if": {"column_id": c}, "minWidth": "90px", "width": "90px", "maxWidth": "90px",
                 "fontSize": "14px"}
                for c in ("Date", "Recorded")
            ] + [
                {"if": {"column_id": c}, "minWidth": "56px", "width": "56px", "maxWidth": "56px",
                 "fontSize": "14px"}
                for c in ("Round", "Breaks")
            ] + [
                {"if": {"column_id": c}, "padding": "0 6px", "textAlign": "left"}
                for c in ("Round", "Date", "Breaks", "Recorded") if kind == "double_trap"
            ] + cell_cond,
            style_header=header_style(kind),
            style_data_conditional=data_style + style,
            tooltip_data=tooltips,
            tooltip_delay=0,
            tooltip_duration=None,
        ),
        html.Small(" ".join(notes), className="text-muted"),
    ]


# ── Page layout ─────────────────────────────────────────────────────────────────

def rounds_section(p):
    """Help text, selection buttons and the selectable rounds table."""
    return [
        html.P(
            "Filter with the controls above or the table's column filters, then tick "
            "rounds to see their targets. One round opens an editable grid; several "
            "show side by side in the table's order.",
            className="text-muted small mb-2",
        ),
        html.Div([
            dbc.Button("Select all filtered", id=f"{p}-select-all", size="sm",
                       color="secondary", outline=True, className="me-2"),
            dbc.Button("Clear selection", id=f"{p}-clear-selection", size="sm",
                       color="secondary", outline=True),
        ], className="mb-2"),
        dbc.Spinner(html.Div(id=f"{p}-table-message")),
        DataTable(
            id=f"{p}-rounds-table",
            columns=[],
            data=[],
            sort_action="native",
            filter_action="native",
            page_action="native",
            page_size=10,
            row_selectable="multi",
            selected_rows=[],
            style_table={"overflowX": "auto"},
            style_cell={"textAlign": "left", "padding": "10px"},
            style_header={"backgroundColor": "rgb(230, 230, 230)", "fontWeight": "bold"},
            style_data_conditional=[
                {"if": {"row_index": "odd"}, "backgroundColor": "rgb(248, 248, 248)"},
                {"if": {"state": "selected"}, "backgroundColor": "rgba(0, 116, 217, 0.1)",
                 "border": "1px solid #0074D9"},
            ],
        ),
    ]


def targets_section(p, kind):
    """The target grid. Its components stay in the layout because the save callback
    reads them as State."""
    spec = KINDS[kind]
    how = HOW_TO[kind]
    return [
        dcc.Store(id=f"{p}-round-store"),
        dcc.Store(id=f"{p}-shown-rounds"),
        dbc.Row(
            dbc.Col([
                html.Div(id=f"{p}-targets-header"),
                html.Div(id=f"{p}-targets-message"),
                html.Div(id=f"{p}-multi-targets"),
                html.Div(
                    [
                        dbc.Row(
                            [
                                dbc.Col([
                                    html.Label(f"Number of {spec['units']}"),
                                    dbc.Input(id=f"{p}-unit-count", type="number",
                                              min=1, max=MAX_UNITS, step=1, debounce=True),
                                ], width="auto"),
                                dbc.Col(html.Small(how, className="text-muted"), className="align-self-end"),
                            ],
                            className="mb-2",
                        ),
                        editor_table(f"{p}-targets-table", kind),
                        html.Small(id=f"{p}-targets-summary", className="text-muted"),
                        html.Div(
                            dbc.Checklist(
                                id=f"{p}-replace-targets",
                                options=[{"label": " Replace existing targets for this round",
                                          "value": "overwrite"}],
                                value=[],
                                switch=True,
                            ),
                            id=f"{p}-replace-row",
                            className="mt-3",
                            style=HIDDEN,
                        ),
                        dbc.Button("Save Targets", id=f"{p}-save-targets", color="success", className="mt-3"),
                    ],
                    id=f"{p}-targets-editor",
                    style=HIDDEN,
                ),
                html.Div(id=f"{p}-save-result", className="mt-3"),
            ], width=12),
            id=f"{p}-targets-row",
            style=HIDDEN,
            className="mb-3",
        ),
    ]


def summary_text(kind, info, n_units):
    if not info["targets"]:
        return ("No target-by-target record yet. Every target starts as a break, and "
                "nothing is saved until you press Save Targets.")
    text_ = summarize(kind, info["targets"], n_units, info["discipline"], info["starting_station"])
    on_file = units_on_file(info["targets"])
    if on_file != n_units:
        text_ += f" · {on_file} {KINDS[kind]['units']} on file"
    return text_


HOW_TO = {
    "trap": "Enter 1 for a break and 0 for a miss.",
    "double_trap": (f"Click a square to switch it between {HIT} break and {MISS} miss. The top "
                    "row is the target you fired at first in each pair, the bottom row the second."),
}


def editor_table(table_id, kind):
    """An empty editable grid; callbacks fill in its columns, data and styles.
    Trap cells are typed into; double trap squares are clicked (see toggle_cell)."""
    return DataTable(
        id=table_id,
        columns=[],
        data=[],
        editable=kind == "trap",
        merge_duplicate_headers=True,
        style_table={"overflowX": "auto"},
        style_cell=cell_style(kind, editable=True),
        style_header=header_style(kind),
        # no highlight on the clicked square; the click only flips it
        css=[{"selector": "td.cell--selected, td.focused",
              "rule": "background-color: inherit !important; box-shadow: none !important;"}],
    )


def editor_grid(kind, info, n_units, current=None):
    """Grid for a stored round: unsaved edits, then what is on file, then breaks."""
    return entry_grid(kind, n_units, info["discipline"], info["starting_station"],
                      current, info["targets"])


def entry_grid(kind, n_units, discipline=None, starting_station=None, current=None, stored=None):
    """(columns, rows, style_data_conditional, style_cell_conditional) of an editable
    grid of `n_units`. Each cell takes its value from the `current` table rows (an
    edit in progress), else `stored` {(unit, order): 1/0}, else 1 (break)."""
    stored = stored or {}
    edits = {c: v for c, v in read_grid(kind, n_units, current).items() if v not in (None, "")}
    values = {c: edits.get(c, stored.get(c, 1)) for c in cells(kind, n_units)}
    if kind == "trap":
        rows = [{cell_id(n): values[(n, 1)] for n in range(1, n_units + 1)}]
    else:
        rows = grid_rows(kind, n_units, values)
    data_style, cell_cond = grid_styles(kind, n_units, discipline, starting_station)
    return grid_columns(kind, n_units, discipline, starting_station), rows, data_style, cell_cond


def target_rows(kind, results, discipline, starting_station):
    """Column values for trap_target / double_trap_target rows (without the round id)."""
    rows = []
    for (n, k), hit in sorted(results.items()):
        values = {"station": unit_station(discipline, starting_station, n), "broken": bool(hit)}
        if kind == "trap":
            values["shot_order"] = n
        else:
            values["pair_number"] = n
            values["shot_order"] = k
        rows.append(values)
    return rows


def station_breaks(results, discipline, starting_station):
    """{station: breaks} from a target-by-target record; {} if stations are unknown."""
    if not starting_station:
        return {}
    totals = {}
    for (n, _k), hit in results.items():
        st = unit_station(discipline, starting_station, n)
        totals[st] = totals.get(st, 0) + hit
    return totals


def parse_cells(kind, n_units, rows):
    """Read the grid rows into {(unit, order): 0/1}; `bad` lists cells that are not
    a break or a miss."""
    results, bad = {}, []
    for (n, k), value in read_grid(kind, n_units, rows).items():
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = None
        if value not in (0, 1):
            bad.append(f"{n}" if kind == "trap" else f"pair {n} {ORDER_LABELS[k]}")
            continue
        results[(n, k)] = value
    return results, bad


# ── Callbacks ───────────────────────────────────────────────────────────────────

def register_toggle(table_id, kind):
    """Clicking a double trap square flips it between break and miss."""
    if kind != "double_trap":
        return

    @callback(
        Output(table_id, "data", allow_duplicate=True),
        Output(table_id, "active_cell"),
        Output(table_id, "selected_cells"),
        Input(table_id, "active_cell"),
        State(table_id, "data"),
        prevent_initial_call=True,
    )
    def toggle_square(active_cell, data):
        rows = toggle_cell(kind, data, active_cell)
        if rows is None:
            return no_update, None, []
        # clear the active cell so a second click on the same square fires again
        return rows, None, []


def register_callbacks(p, kind, get_rounds, all_columns, empty_text):
    """Wire up a Trap or Double Trap page. `get_rounds(discipline)` returns the
    rows of the rounds table; each has "ID", "Visit Date" and "Breaks"."""
    spec = KINDS[kind]
    model = spec["model"]

    @callback(
        Output(f"{p}-table-message", "children"),
        Output(f"{p}-rounds-table", "columns"),
        Output(f"{p}-rounds-table", "data"),
        Output(f"{p}-rounds-table", "selected_rows"),
        Output(f"{p}-rounds-table", "style_table"),
        Input(f"{p}-filter-discipline", "value"),
        Input(f"{p}-filter-date-range", "start_date"),
        Input(f"{p}-filter-date-range", "end_date"),
        Input(f"{p}-filter-columns", "value"),
        State(f"{p}-rounds-table", "selected_rows"),
        State(f"{p}-rounds-table", "data"),
    )
    def load_table(discipline, start_date, end_date, selected_columns, selected_rows, old_data):
        data = get_rounds(discipline=discipline)
        if start_date:
            data = [r for r in data if r["Visit Date"] and r["Visit Date"] >= start_date]
        if end_date:
            data = [r for r in data if r["Visit Date"] and r["Visit Date"] <= end_date]
        if not data:
            return html.P(empty_text, className="text-muted"), [], [], [], HIDDEN
        columns = [c for c in all_columns if c["id"] in selected_columns] if selected_columns else all_columns
        # keep the rounds that were selected and are still in the table
        kept = {old_data[i]["ID"] for i in (selected_rows or []) if old_data and i < len(old_data)}
        selected = [i for i, r in enumerate(data) if r["ID"] in kept]
        return None, columns, data, selected, {"overflowX": "auto"}

    @callback(
        Output(f"{p}-rounds-table", "selected_rows", allow_duplicate=True),
        Input(f"{p}-select-all", "n_clicks"),
        Input(f"{p}-clear-selection", "n_clicks"),
        State(f"{p}-rounds-table", "derived_virtual_indices"),
        prevent_initial_call=True,
    )
    def select_all(_all, _clear, virtual_indices):
        if ctx.triggered_id == f"{p}-select-all":
            return list(virtual_indices or [])
        return []

    @callback(
        Output(f"{p}-targets-row", "style"),
        Output(f"{p}-targets-header", "children"),
        Output(f"{p}-targets-message", "children"),
        Output(f"{p}-targets-editor", "style"),
        Output(f"{p}-unit-count", "value"),
        Output(f"{p}-targets-table", "columns"),
        Output(f"{p}-targets-table", "data"),
        Output(f"{p}-targets-table", "style_data_conditional"),
        Output(f"{p}-targets-summary", "children"),
        Output(f"{p}-replace-row", "style"),
        Output(f"{p}-replace-targets", "value"),
        Output(f"{p}-round-store", "data"),
        Output(f"{p}-save-result", "children"),
        Output(f"{p}-multi-targets", "children"),
        Output(f"{p}-shown-rounds", "data"),
        Output(f"{p}-targets-table", "style_cell_conditional"),
        Input(f"{p}-rounds-table", "selected_rows"),
        Input(f"{p}-rounds-table", "derived_virtual_indices"),
        State(f"{p}-rounds-table", "data"),
        State(f"{p}-shown-rounds", "data"),
    )
    def load_targets(selected_rows, virtual_indices, table_data, shown):
        hidden = (HIDDEN, "", None, HIDDEN, None, [], [], [], "", HIDDEN, [], None, None, None, [], [])
        if not selected_rows or not table_data:
            return hidden
        # selected rounds in the order the table shows them; rounds hidden by a
        # column filter drop out
        selected = set(selected_rows)
        order = virtual_indices if virtual_indices is not None else range(len(table_data))
        rounds = [table_data[i] for i in order if i in selected and i < len(table_data)]
        if not rounds:
            return hidden
        ids = [r["ID"] for r in rounds]
        # re-sorting or re-filtering without changing what is shown keeps the grid,
        # including unsaved edits
        if ids == shown:
            return (no_update,) * 16

        if len(rounds) > 1:
            targets = get_rounds_targets(kind, ids)
            header = html.H5(f"{len(rounds)} rounds selected", className="mt-3 mb-2")
            if targets is None:
                multi = dbc.Alert("Could not load the targets for these rounds.", color="danger")
            else:
                multi = render_multi_rounds(kind, rounds, targets)
            message = html.P("Select a single round to edit its targets.", className="text-muted small")
            return (SHOWN, header, message, HIDDEN, None, [], [], [], "", HIDDEN, [], None, None, multi, ids, [])

        info = get_round_info(kind, ids[0])
        if info is None:
            return hidden
        title = [f"Round {info['id']}", info["discipline"] or "—", info["visit_date"] or "—"]
        if info["starting_station"]:
            title.append(f"started at station {info['starting_station']}")
        header = html.H5(" · ".join(title), className="mt-3 mb-2")
        message = None
        if not info["starting_station"]:
            message = html.P("This round has no starting station, so targets are not "
                             "assigned to stations.", className="text-muted small")
        n_units = default_units(kind, info)
        columns, data, style, cell_cond = editor_grid(kind, info, n_units)
        store = {"round_id": info["id"]}
        return (SHOWN, header, message, SHOWN, n_units, columns, data, style,
                summary_text(kind, info, n_units), SHOWN if info["targets"] else HIDDEN, [],
                store, None, None, ids, cell_cond)

    @callback(
        Output(f"{p}-targets-table", "columns", allow_duplicate=True),
        Output(f"{p}-targets-table", "data", allow_duplicate=True),
        Output(f"{p}-targets-table", "style_data_conditional", allow_duplicate=True),
        Output(f"{p}-targets-summary", "children", allow_duplicate=True),
        Output(f"{p}-targets-table", "style_cell_conditional", allow_duplicate=True),
        Input(f"{p}-unit-count", "value"),
        State(f"{p}-targets-table", "data"),
        State(f"{p}-round-store", "data"),
        prevent_initial_call=True,
    )
    def resize_grid(n_units, table_data, store):
        if not store or not n_units or not 1 <= n_units <= MAX_UNITS:
            return (no_update,) * 5
        info = get_round_info(kind, store["round_id"])
        if info is None:
            return (no_update,) * 5
        columns, data, style, cell_cond = editor_grid(kind, info, int(n_units), table_data)
        return columns, data, style, summary_text(kind, info, int(n_units)), cell_cond

    register_toggle(f"{p}-targets-table", kind)

    @callback(
        Output(f"{p}-save-result", "children", allow_duplicate=True),
        Output(f"{p}-targets-summary", "children", allow_duplicate=True),
        Output(f"{p}-replace-row", "style", allow_duplicate=True),
        Output(f"{p}-replace-targets", "value", allow_duplicate=True),
        Input(f"{p}-save-targets", "n_clicks"),
        State(f"{p}-targets-table", "data"),
        State(f"{p}-unit-count", "value"),
        State(f"{p}-round-store", "data"),
        State(f"{p}-replace-targets", "value"),
        prevent_initial_call=True,
    )
    def save_targets(_, table_data, n_units, store, overwrite):
        def failed(alert):
            return alert, no_update, no_update, no_update

        if not store or not table_data:
            return failed(dbc.Alert("Select a round first.", color="warning"))
        if not n_units or not 1 <= n_units <= MAX_UNITS:
            return failed(dbc.Alert(f"Number of {spec['units']} must be 1 to {MAX_UNITS}.", color="danger"))
        n_units = int(n_units)
        round_id = store["round_id"]

        results, bad = parse_cells(kind, n_units, table_data)
        if bad:
            return failed(dbc.Alert("Every target must be a break or a miss. Check: " + ", ".join(bad),
                                    color="danger"))

        info = get_round_info(kind, round_id)
        if info is None:
            return failed(dbc.Alert(f"{spec['label'].capitalize()} round {round_id} no longer exists.",
                                    color="danger"))
        existing = len(info["targets"])
        if existing and "overwrite" not in (overwrite or []):
            return failed(dbc.Alert(
                f"Round {round_id} already has {existing} target(s) on file. "
                f"Tick “Replace existing targets for this round” to overwrite them.",
                color="warning",
            ))

        try:
            deleted = 0
            if existing:
                deleted = postgres_session.query(model).filter(
                    getattr(model, spec["fk"]) == round_id
                ).delete(synchronize_session=False)
            for values in target_rows(kind, results, info["discipline"], info["starting_station"]):
                postgres_session.add(model(**{spec["fk"]: round_id}, **values))
            postgres_session.commit()
        except Exception as e:
            postgres_session.rollback()
            return failed(dbc.Alert(f"Error saving targets: {e}", color="danger", dismissable=True))

        total = sum(results.values())
        lines = [html.Div(f"Saved {len(results)} targets for round {round_id}. "
                          f"Breaks: {total}/{len(results)}.")]
        if deleted:
            lines.append(html.Div(f"Replaced {deleted} previously recorded target(s)."))
        if info["num_break"] is not None and info["num_break"] != total:
            lines.append(html.Div(
                f"Note: {spec['round_table']}.num_break is {info['num_break']}, which does not "
                f"match the {total} break(s) entered here. The round total was left unchanged.",
                className="fw-bold",
            ))
        refreshed = get_round_info(kind, round_id) or info
        return (dbc.Alert(lines, color="success", dismissable=True),
                summary_text(kind, refreshed, n_units), SHOWN, [])
