import dash
from dash import html, dcc, callback, Input, Output
from dash.dash_table import DataTable
import dash_bootstrap_components as dbc
from sqlalchemy import text

from models import Session
from components.clay_targets import DISCIPLINE_TARGETS
from components.clayshooting_nav import clayshooting_header

dash.register_page(__name__, path="/clayshooting/summary", redirect_from=["/clayshooting"])


def get_discipline_summary(start_date, end_date):
    """Rounds and shots per clay discipline, plus a total, for an inclusive date range.

    Live shots are ammunition fired (quantity). Simulated targets fire none, so their
    shots come from shots_scored and are counted separately.
    """
    try:
        session = Session()
        clauses, params = "", {}
        if start_date:
            clauses += " and v.visit_date >= :start_date"
            params["start_date"] = start_date
        if end_date:
            clauses += " and v.visit_date <= :end_date"
            params["end_date"] = end_date
        target_ids = [i for _, ids in DISCIPLINE_TARGETS for i in ids]
        rows = session.execute(
            text(f"""
                select e.firearm_target_id, count(*) as rounds,
                    coalesce(sum(e.quantity) filter (where not t.simulated), 0) as live_shots,
                    coalesce(sum(e.shots_scored) filter (where t.simulated), 0) as simulated_shots
                from firearm_end e
                join firearm_target t on t.id = e.firearm_target_id
                join firearm_visit v on e.firearm_visit_id = v.id
                where e.firearm_target_id = any(:target_ids){clauses}
                group by e.firearm_target_id
            """),
            {"target_ids": target_ids, **params},
        ).fetchall()
        session.close()
    except Exception as e:
        print(f"Error querying clay discipline summary: {e}")
        return []

    measures = ["Rounds", "Live Shots", "Simulated Shots"]
    by_target = {r[0]: dict(zip(measures, r[1:])) for r in rows}
    data = []
    for name, ids in DISCIPLINE_TARGETS:
        found = [by_target[i] for i in ids if i in by_target]
        data.append({"Discipline": name, **{m: sum(t[m] for t in found) for m in measures}})
    total = {"Discipline": "Total", **{m: sum(d[m] for d in data) for m in measures}}
    data.append(total)
    for row in data:
        row["% of Rounds"] = row["Rounds"] / total["Rounds"] if total["Rounds"] else 0
    return data


layout = dbc.Container(
    [
        clayshooting_header(),
        dbc.Row(
            dbc.Col([
                html.Label("Date Range"),
                html.Br(),
                dcc.DatePickerRange(
                    id="clay-summary-range",
                    display_format="YYYY-MM-DD",
                    clearable=True,
                ),
            ], md=6),
            className="mb-3",
        ),
        dbc.Row(
            dbc.Col(
                DataTable(
                    id="clay-summary-table",
                    columns=[
                        {"name": "Discipline", "id": "Discipline"},
                        {"name": "Rounds", "id": "Rounds", "type": "numeric"},
                        {"name": "% of Rounds", "id": "% of Rounds", "type": "numeric",
                         "format": {"specifier": ".1%"}},
                        {"name": "Live Shots", "id": "Live Shots", "type": "numeric"},
                        {"name": "Simulated Shots", "id": "Simulated Shots", "type": "numeric"},
                    ],
                    data=[],
                    # sorted in the callback so the Total row stays at the bottom
                    sort_action="custom",
                    sort_by=[],
                    style_cell={"textAlign": "left", "padding": "10px"},
                    style_header={"backgroundColor": "rgb(230, 230, 230)", "fontWeight": "bold"},
                    style_data_conditional=[
                        {"if": {"row_index": "odd"}, "backgroundColor": "rgb(248, 248, 248)"},
                        {"if": {"filter_query": '{Discipline} = "Total"'}, "fontWeight": "bold"},
                    ],
                ),
                md=6,
            ),
        ),
    ],
    fluid=True,
)


@callback(
    Output("clay-summary-table", "data"),
    Input("clay-summary-range", "start_date"),
    Input("clay-summary-range", "end_date"),
    Input("clay-summary-table", "sort_by"),
)
def update_summary(start_date, end_date, sort_by):
    data = get_discipline_summary(start_date, end_date)
    rows, total = data[:-1], data[-1:]
    for sort in reversed(sort_by or []):
        rows.sort(key=lambda r: r[sort["column_id"]], reverse=sort["direction"] == "desc")
    return rows + total
