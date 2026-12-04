#!/usr/bin/env python3
"""Analyze the cleaned Texas WBGT+HEAT export and build an interactive HTML report.

Expected input columns:
  Latitude, Longitude, Id, ObservedAt, AvgWBGT, AvgHeatIndex, Region,
  WBGTReadings, HeatIndexReadings, ObservedAtUtc

The script uses ObservedAt as the local Central-time field, combines the two
30-minute observations in each station-hour, and evaluates weekday practice
hours (3:00-6:00 p.m.) against UIL Class 2 and Class 3 thresholds.

UIL class is NOT inferred from THSADA Region. Edit data/station_classes.csv
and assign UIL_Class = 2 or 3 for each station before using the mixed-class
results as statewide class-adjusted results.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import sys
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import plotly.io as pio

# ---------------------------------------------------------------------------
# SETTINGS YOU MAY CHANGE
# ---------------------------------------------------------------------------

# The data are 30-minute observations. The code averages them into hourly
# station readings before applying the UIL zone thresholds.
PRACTICE_START_HOUR = 15  # 3 p.m., Central time
PRACTICE_END_HOUR = 18    # exclusive; includes 3 p.m., 4 p.m., and 5 p.m.
WEEKDAYS_ONLY = True      # school-day proxy: Monday-Friday; no holiday calendar

# Primary-analysis QA screen. These are screening bounds, NOT UIL thresholds.
# Numeric readings outside this range remain in the source data and are flagged
# in the QA output; they are excluded from primary charts to avoid impossible
# sensor values overwhelming the temperature summaries. Change to None to
# disable either bound. A sensitivity CSV is also written using all numeric
# readings, without this screen.
WBGT_MIN_FOR_PRIMARY = 0.0
WBGT_MAX_FOR_PRIMARY = 110.0

# UIL activity-zone cutoffs, in degrees Fahrenheit. Boundaries are represented
# as half-open intervals so that no value falls between two zones.
ZONE_ORDER = ["Green", "Yellow", "Orange", "Red", "Black"]
ZONE_COLORS = {
    "Green": "#4FA36A",
    "Yellow": "#E4C63A",
    "Orange": "#E78935",
    "Red": "#D34A40",
    "Black": "#171717",
}
DARK = "#0D0F12"
PANEL = "#14181D"
GRID = "#29313A"
TEXT = "#E9EDF2"
MUTED = "#A7B0BA"

# Alternative 3-hour scheduling windows shown in the reference image.
PRACTICE_WINDOWS = [
    (7, 10, "7–10 a.m."),
    (12, 15, "12–3 p.m."),
    (15, 18, "3–6 p.m."),
    (16, 19, "4–7 p.m."),
    (17, 20, "5–8 p.m."),
    (18, 21, "6–9 p.m."),
]

EXPECTED_COLUMNS = [
    "Latitude", "Longitude", "Id", "ObservedAt", "AvgWBGT", "AvgHeatIndex",
    "Region", "WBGTReadings", "HeatIndexReadings", "ObservedAtUtc",
]

# The coordinates excluded in the earlier cleaning step. This is a safety
# check only; the supplied cleaned file should already contain zero such rows.
EXCLUDED_LAT = 32.803272
EXCLUDED_LON = -96.841213
COORD_TOLERANCE = 0.000001

# ---------------------------------------------------------------------------
# GENERAL HELPERS
# ---------------------------------------------------------------------------


def zone_for_class(values: pd.Series, class_number: int) -> pd.Series:
    """Return UIL heat-zone labels for WBGT values under one class threshold."""
    x = pd.to_numeric(values, errors="coerce")
    if class_number == 2:
        cuts = [-np.inf, 79.7, 84.7, 87.7, 89.8, np.inf]
    elif class_number == 3:
        cuts = [-np.inf, 82.0, 87.0, 90.1, 92.1, np.inf]
    else:
        raise ValueError("UIL_Class must be 2 or 3")
    return pd.cut(x, bins=cuts, labels=ZONE_ORDER, right=False, ordered=True).astype("object")


def pct(numerator: float, denominator: float) -> float:
    return float(100.0 * numerator / denominator) if denominator else np.nan


def pct_table(frame: pd.DataFrame, category: str, zones: Iterable[str] = ZONE_ORDER) -> dict[str, float]:
    counts = frame[category].value_counts(dropna=True)
    denom = int(counts.sum())
    return {z: pct(int(counts.get(z, 0)), denom) for z in zones}


def month_label(month_number: int) -> str:
    return pd.Timestamp(year=2026, month=int(month_number), day=1).strftime("%B")


def make_template(meta: pd.DataFrame, class_file: Path) -> tuple[pd.DataFrame, int]:
    """Create/update the editable station-class file without overwriting decisions."""
    user_columns = ["UIL_Class", "School_Name", "School_District", "Class_Decision_Notes"]
    current = meta[["StationID", "Latitude", "Longitude", "THSADA_Region", "Observations"]].copy()

    if class_file.exists():
        old = pd.read_csv(class_file, dtype={"StationID": "string", "UIL_Class": "string"})
        if "StationID" not in old.columns:
            raise ValueError(f"{class_file} exists but has no StationID column")
        old["StationID"] = old["StationID"].astype("string").str.strip().str.upper()
        old = old.drop_duplicates("StationID", keep="last")
        keep = [c for c in ["StationID", *user_columns] if c in old.columns]
        assignments = current.merge(old[keep], on="StationID", how="left")
    else:
        assignments = current.copy()
        for col in user_columns:
            assignments[col] = ""

    for col in user_columns:
        if col not in assignments.columns:
            assignments[col] = ""
    assignments["UIL_Class"] = assignments["UIL_Class"].fillna("").astype(str).str.strip()
    assignments = assignments[[
        "StationID", "Latitude", "Longitude", "THSADA_Region", "Observations",
        "UIL_Class", "School_Name", "School_District", "Class_Decision_Notes",
    ]]
    assignments = assignments.sort_values(["THSADA_Region", "StationID"], na_position="last")
    class_file.parent.mkdir(parents=True, exist_ok=True)
    assignments.to_csv(class_file, index=False)

    valid = assignments["UIL_Class"].astype(str).str.strip().isin(["2", "3"])
    return assignments, int(valid.sum())


def apply_class_assignments(hourly: pd.DataFrame, class_file: Path) -> tuple[pd.DataFrame, int, int]:
    assignments = pd.read_csv(class_file, dtype={"StationID": "string", "UIL_Class": "string"})
    assignments["StationID"] = assignments["StationID"].astype("string").str.strip().str.upper()
    assignments = assignments.drop_duplicates("StationID", keep="last")
    cls = assignments.set_index("StationID")["UIL_Class"].to_dict()
    out = hourly.copy()
    out["UIL_Class"] = out["Id"].astype("string").str.upper().map(cls)
    out["UIL_Class"] = pd.to_numeric(out["UIL_Class"], errors="coerce")
    out.loc[~out["UIL_Class"].isin([2, 3]), "UIL_Class"] = np.nan
    assigned_stations = int(assignments["UIL_Class"].astype(str).str.strip().isin(["2", "3"]).sum())
    total_stations = int(hourly["Id"].nunique())
    out["Zone_Actual"] = np.where(
        out["UIL_Class"].eq(2), out["Zone_Class2"],
        np.where(out["UIL_Class"].eq(3), out["Zone_Class3"], None),
    )
    return out, assigned_stations, total_stations


def write_csv(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def base_layout(fig: go.Figure, title: str, height: int = 520) -> go.Figure:
    fig.update_layout(
        title={"text": title, "x": 0.015, "xanchor": "left", "font": {"size": 19, "color": TEXT}},
        paper_bgcolor=DARK,
        plot_bgcolor=DARK,
        font={"color": TEXT, "family": "Arial, sans-serif", "size": 11},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "font": {"size": 10}},
        margin={"l": 60, "r": 30, "t": 90, "b": 60},
        height=height,
        hoverlabel={"bgcolor": "#20262D", "font": {"color": TEXT}},
        bargap=0.16,
    )
    fig.update_xaxes(gridcolor=GRID, zerolinecolor=GRID, tickfont={"color": MUTED}, title_font={"color": MUTED})
    fig.update_yaxes(gridcolor=GRID, zerolinecolor=GRID, tickfont={"color": MUTED}, title_font={"color": MUTED})
    return fig


def add_zone_traces(fig: go.Figure, data: pd.DataFrame, x_col: str, row: int, col: int,
                    scenario: str, orientation: str = "v", name_suffix: str = "") -> None:
    """Add a 100%-stacked zone distribution to an existing subplot."""
    for z in ZONE_ORDER:
        subset = data[data["Zone"] == z]
        if orientation == "h":
            # The caller precomputes percentage columns for horizontal charts.
            fig.add_trace(go.Bar(
                x=subset["Percent"], y=subset[x_col], name=z + name_suffix,
                marker_color=ZONE_COLORS[z], legendgroup=z, showlegend=(row == 1 and col == 1),
                customdata=subset[["BlackPct", "RedBlackPct", "Hours"]] if all(c in subset.columns for c in ["BlackPct", "RedBlackPct", "Hours"]) else None,
                hovertemplate="%{y}<br>" + z + ": %{x:.1f}%<extra></extra>",
            ), row=row, col=col)
        else:
            fig.add_trace(go.Bar(
                x=subset[x_col], y=subset["Percent"], name=z + name_suffix,
                marker_color=ZONE_COLORS[z], legendgroup=z, showlegend=(row == 1 and col == 1),
                hovertemplate="%{x}<br>" + z + ": %{y:.1f}%<extra></extra>",
            ), row=row, col=col)


def zone_distribution(frame: pd.DataFrame, dimension: str, zone_column: str) -> pd.DataFrame:
    temp = frame.dropna(subset=[dimension, zone_column]).copy()
    if temp.empty:
        return pd.DataFrame(columns=[dimension, "Zone", "Count", "Percent"])
    counts = temp.groupby([dimension, zone_column], observed=True).size().rename("Count").reset_index()
    totals = counts.groupby(dimension)["Count"].transform("sum")
    counts["Percent"] = 100.0 * counts["Count"] / totals
    counts = counts.rename(columns={zone_column: "Zone"})
    return counts


def practice_day_metrics(practice: pd.DataFrame, zone_column: str) -> pd.DataFrame:
    """Per-station weekday metrics; only complete 3-hour windows enter day rates."""
    temp = practice[["Id", "Date", "Hour", zone_column]].dropna(subset=[zone_column]).copy()
    temp["_black"] = temp[zone_column].eq("Black").astype("int8")
    temp["_orange_plus"] = temp[zone_column].isin(["Orange", "Red", "Black"]).astype("int8")
    day = temp.groupby(["Id", "Date"], observed=True).agg(
        Hours_Observed=("Hour", "nunique"),
        Any_Black=("_black", "max"),
        Whole_Window_Black=("_black", "min"),
        No_Full_Pads_Hour=("_orange_plus", "min"),
    ).reset_index()
    # An analyzable station-day must have all 3 hourly bins: 3, 4 and 5 p.m.
    return day[day["Hours_Observed"] == 3].copy()


def monthly_metrics(practice: pd.DataFrame, zone_column: str, class_label: str) -> pd.DataFrame:
    if practice.empty:
        return pd.DataFrame()
    p = practice.dropna(subset=[zone_column]).copy()
    p["MonthNum"] = p["Date"].dt.month
    rows = []
    for month, group in p.groupby("MonthNum", sort=True):
        days = practice_day_metrics(group, zone_column)
        n_hours = len(group)
        rows.append({
            "Class_Scenario": class_label,
            "Month": month_label(int(month)),
            "Month_Number": int(month),
            "Practice_Station_Hours": int(n_hours),
            "Black_Hours_Pct": pct(group[zone_column].eq("Black").sum(), n_hours),
            "Red_Or_Black_Hours_Pct": pct(group[zone_column].isin(["Red", "Black"]).sum(), n_hours),
            "Yellow_Or_Worse_Hours_Pct": pct(group[zone_column].isin(["Yellow", "Orange", "Red", "Black"]).sum(), n_hours),
            "Complete_Station_Days": int(len(days)),
            "Days_At_Least_One_Black_Hour_Pct": pct(days["Any_Black"].sum(), len(days)),
            "Days_No_Full_Pads_Eligible_Hour_Pct": pct(days["No_Full_Pads_Hour"].sum(), len(days)),
            "Days_Entire_Window_Black_Pct": pct(days["Whole_Window_Black"].sum(), len(days)),
        })
    return pd.DataFrame(rows)


def schedule_window_summary(base: pd.DataFrame, zone_column: str) -> pd.DataFrame:
    rows = []
    for start, end, label in PRACTICE_WINDOWS:
        w = base[base["Hour"].between(start, end - 1)].copy()
        if w.empty:
            continue
        counts = w.groupby(["Id", "Date"], observed=True)["Hour"].nunique()
        complete_keys = counts[counts == (end - start)].rename("_ok").reset_index()[["Id", "Date"]]
        w = w.merge(complete_keys, on=["Id", "Date"], how="inner")
        w = w.dropna(subset=[zone_column])
        zones = w[zone_column]
        n = len(w)
        row = {
            "Window": label,
            "Start_Hour": start,
            "End_Hour": end,
            "Complete_Station_Days": int(w[["Id", "Date"]].drop_duplicates().shape[0]),
            "Station_Hours": int(n),
            "Black_Pct": pct(zones.eq("Black").sum(), n),
            "Red_Or_Black_Pct": pct(zones.isin(["Red", "Black"]).sum(), n),
            "Yellow_Or_Worse_Pct": pct(zones.isin(["Yellow", "Orange", "Red", "Black"]).sum(), n),
        }
        dist = pct_table(w, zone_column)
        row.update({f"{z}_Pct": dist[z] for z in ZONE_ORDER})
        rows.append(row)
    return pd.DataFrame(rows)


def station_summary(practice: pd.DataFrame, meta: pd.DataFrame, zone_column: str, label: str) -> pd.DataFrame:
    p = practice.dropna(subset=[zone_column]).copy()
    if p.empty:
        return pd.DataFrame()
    p["_black_flag"] = p[zone_column].eq("Black").astype("int8")
    p["_redblack_flag"] = p[zone_column].isin(["Red", "Black"]).astype("int8")
    out = p.groupby("Id", observed=True).agg(
        Practice_Station_Hours=(zone_column, "size"),
        Mean_Practice_WBGT=("WBGT", "mean"),
        Black_Hours=("_black_flag", "sum"),
        Red_Or_Black_Hours=("_redblack_flag", "sum"),
    ).reset_index()
    out["Black_Hours_Pct"] = 100 * out["Black_Hours"] / out["Practice_Station_Hours"]
    out["Red_Or_Black_Hours_Pct"] = 100 * out["Red_Or_Black_Hours"] / out["Practice_Station_Hours"]
    out = out.merge(meta, left_on="Id", right_on="StationID", how="left")
    out["Scenario"] = label
    return out.sort_values(["Black_Hours_Pct", "Red_Or_Black_Hours_Pct"], ascending=False)


def fig_monthly(monthly2: pd.DataFrame, monthly3: pd.DataFrame) -> go.Figure:
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Class 2 thresholds applied to all stations", "Class 3 thresholds applied to all stations"), horizontal_spacing=0.1)
    metrics = [
        ("Black_Hours_Pct", "Practice hours in black", "#6E737A"),
        ("Red_Or_Black_Hours_Pct", "Practice hours in red or black", "#D34A40"),
        ("Days_No_Full_Pads_Eligible_Hour_Pct", "Station-days with no full-pads hour", "#E78935"),
    ]
    for col, data in [(1, monthly2), (2, monthly3)]:
        if data.empty:
            continue
        data = data.sort_values("Month_Number")
        for key, name, color in metrics:
            fig.add_trace(go.Bar(x=data["Month"], y=data[key], name=name, marker_color=color,
                                 showlegend=(col == 1),
                                 customdata=data[["Practice_Station_Hours", "Complete_Station_Days"]],
                                 hovertemplate="%{x}<br>" + name + ": %{y:.1f}%<br>Practice station-hours: %{customdata[0]:,}<br>Complete station-days: %{customdata[1]:,}<extra></extra>"), row=1, col=col)
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text="Share (%)", range=[0, 100], row=1, col=1)
    fig.update_yaxes(title_text="Share (%)", range=[0, 100], row=1, col=2)
    return base_layout(fig, "Heat restrictions during the 3–6 p.m. practice window", 470)


def fig_hourly(hourly: pd.DataFrame) -> go.Figure:
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Class 2 threshold scenario", "Class 3 threshold scenario"), horizontal_spacing=0.1)
    for col, zcol in [(1, "Zone_Class2"), (2, "Zone_Class3")]:
        dist = zone_distribution(hourly, "Hour", zcol)
        for z in ZONE_ORDER:
            part = dist[dist["Zone"] == z]
            fig.add_trace(go.Bar(x=part["Hour"], y=part["Percent"], name=z,
                                 marker_color=ZONE_COLORS[z], legendgroup=z,
                                 showlegend=(col == 1),
                                 customdata=part[["Count"]],
                                 hovertemplate="%{x}:00<br>" + z + ": %{y:.1f}%<br>Station-hours: %{customdata[0]:,}<extra></extra>"), row=1, col=col)
    fig.update_layout(barmode="stack")
    for c in (1, 2):
        fig.update_yaxes(title_text="Share of station-hours (%)", range=[0, 100], row=1, col=c)
        fig.update_xaxes(title_text="Hour of day (Central)", tickmode="array", tickvals=list(range(24)),
                         ticktext=["12a", "1a", "2a", "3a", "4a", "5a", "6a", "7a", "8a", "9a", "10a", "11a", "12p", "1p", "2p", "3p", "4p", "5p", "6p", "7p", "8p", "9p", "10p", "11p"], row=1, col=c)
    return base_layout(fig, "Heat-zone distribution by hour of day", 500)


def fig_windows(win2: pd.DataFrame, win3: pd.DataFrame) -> go.Figure:
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Class 2 threshold scenario", "Class 3 threshold scenario"), horizontal_spacing=0.1)
    for col, data in [(1, win2), (2, win3)]:
        if data.empty:
            continue
        for z in ZONE_ORDER:
            fig.add_trace(go.Bar(x=data[f"{z}_Pct"], y=data["Window"], orientation="h", name=z,
                                 marker_color=ZONE_COLORS[z], legendgroup=z,
                                 showlegend=(col == 1),
                                 customdata=data[["Black_Pct", "Red_Or_Black_Pct", "Complete_Station_Days"]],
                                 hovertemplate="%{y}<br>" + z + ": %{x:.1f}%<br>Black: %{customdata[0]:.1f}%<br>Red or black: %{customdata[1]:.1f}%<br>Complete station-days: %{customdata[2]:,}<extra></extra>"), row=1, col=col)
    fig.update_layout(barmode="stack")
    for c in (1, 2):
        fig.update_xaxes(title_text="Share of station-hours (%)", range=[0, 100], row=1, col=c)
        fig.update_yaxes(autorange="reversed", row=1, col=c)
    return base_layout(fig, "How heat exposure changes across alternative 3-hour practice windows", 510)


def fig_daily(daily2: pd.DataFrame, daily3: pd.DataFrame) -> go.Figure:
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Class 2 threshold scenario", "Class 3 threshold scenario"), horizontal_spacing=0.1)
    for col, data in [(1, daily2), (2, daily3)]:
        if data.empty:
            continue
        for z in ZONE_ORDER:
            part = data[data["Zone"] == z]
            fig.add_trace(go.Bar(x=part["Date"], y=part["Percent"], name=z, marker_color=ZONE_COLORS[z],
                                 legendgroup=z, showlegend=(col == 1),
                                 hovertemplate="%{x|%b %d}<br>" + z + ": %{y:.1f}%<extra></extra>"), row=1, col=col)
    fig.update_layout(barmode="stack")
    for c in (1, 2):
        fig.update_yaxes(title_text="Share of 3–6 p.m. station-hours (%)", range=[0, 100], row=1, col=c)
        fig.update_xaxes(title_text="Date", tickformat="%b %d", tickangle=-35, row=1, col=c)
    return base_layout(fig, "Daily heat zones during the 3–6 p.m. practice window", 540)


def fig_regions(region2: pd.DataFrame, region3: pd.DataFrame) -> go.Figure:
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Class 2 threshold scenario", "Class 3 threshold scenario"), horizontal_spacing=0.14)
    for col, data in [(1, region2), (2, region3)]:
        if data.empty:
            continue
        totals = data.groupby("THSADA_Region")["Count"].sum()
        black = data[data["Zone"] == "Black"].set_index("THSADA_Region")["Percent"]
        order = list(black.reindex(totals.index).sort_values(ascending=True).index)
        for z in ZONE_ORDER:
            part = data[data["Zone"] == z].set_index("THSADA_Region").reindex(order).dropna(subset=["Percent"]).reset_index()
            fig.add_trace(go.Bar(x=part["Percent"], y=[f"THSADA Region {int(v)}" for v in part["THSADA_Region"]],
                                 orientation="h", name=z, marker_color=ZONE_COLORS[z], legendgroup=z,
                                 showlegend=(col == 1),
                                 hovertemplate="%{y}<br>" + z + ": %{x:.1f}%<extra></extra>"), row=1, col=col)
    fig.update_layout(barmode="stack")
    for c in (1, 2):
        fig.update_xaxes(title_text="Share of 3–6 p.m. station-hours (%)", range=[0, 100], row=1, col=c)
        fig.update_yaxes(autorange="reversed", row=1, col=c)
    return base_layout(fig, "Heat-zone distribution by THSADA region", 650)


def fig_class_comparison(class_summary: pd.DataFrame, assigned_summary: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    if not assigned_summary.empty:
        use = assigned_summary.copy()
        for metric, label, color in [
            ("Black_Pct", "Black-zone station-hours", "#202020"),
            ("Red_Or_Black_Pct", "Red-or-black station-hours", "#D34A40"),
        ]:
            fig.add_trace(go.Bar(x=use[metric], y=use["Class_Label"], orientation="h", name=label, marker_color=color,
                                 hovertemplate="%{y}<br>" + label + ": %{x:.1f}%<extra></extra>"))
        title = "Practice-window exposure for stations with a UIL class assignment"
    else:
        for metric, label, color in [
            ("Black_Pct", "Black-zone station-hours", "#202020"),
            ("Red_Or_Black_Pct", "Red-or-black station-hours", "#D34A40"),
        ]:
            fig.add_trace(go.Bar(x=class_summary[metric], y=class_summary["Scenario"], orientation="h", name=label, marker_color=color,
                                 hovertemplate="%{y}<br>" + label + ": %{x:.1f}%<extra></extra>"))
        title = "Class 2 and Class 3 threshold scenarios (not actual mixed-class results)"
    fig.update_layout(barmode="group")
    fig.update_xaxes(title_text="Share of 3–6 p.m. station-hours (%)", range=[0, 100])
    fig.update_yaxes(autorange="reversed")
    return base_layout(fig, title, 390)


def fig_station_map(station_actual: pd.DataFrame, station_c3: pd.DataFrame, classes_complete: bool) -> go.Figure:
    if classes_complete and not station_actual.empty:
        data = station_actual.dropna(subset=["Latitude", "Longitude", "Black_Hours_Pct"])
        title = "Where black-zone practice hours occurred — assigned UIL classes"
        color_col = "Black_Hours_Pct"
        custom_cols = ["Id", "UIL_Class", "THSADA_Region", "Practice_Station_Hours", "Mean_Practice_WBGT", "Black_Hours_Pct"]
        colorbar_title = "Black %"
        scenario = "Assigned UIL class"
    else:
        data = station_c3.dropna(subset=["Latitude", "Longitude", "Black_Hours_Pct"])
        title = "Station locations — Class 3 threshold scenario (reference only)"
        color_col = "Black_Hours_Pct"
        custom_cols = ["Id", "THSADA_Region", "Practice_Station_Hours", "Mean_Practice_WBGT", "Black_Hours_Pct"]
        colorbar_title = "Black %"
        scenario = "Class 3 scenario"
    fig = go.Figure()
    if not data.empty:
        hover_custom = data[custom_cols].to_numpy()
        fig.add_trace(go.Scattergeo(
            lon=data["Longitude"], lat=data["Latitude"], mode="markers",
            marker={"size": 7, "opacity": 0.82, "color": data[color_col], "colorscale": "YlOrRd",
                     "cmin": 0, "cmax": 100, "colorbar": {"title": colorbar_title},
                     "line": {"width": 0.3, "color": "#EEEEEE"}},
            customdata=hover_custom,
            hovertemplate=("Station: %{customdata[0]}<br>" +
                           ("UIL Class: %{customdata[1]}<br>" if classes_complete and not station_actual.empty else "") +
                           "THSADA Region: %{customdata[" + ("2" if classes_complete and not station_actual.empty else "1") + "]}<br>" +
                           ("Black hours: %{customdata[5]:.1f}%<extra></extra>" if classes_complete and not station_actual.empty else "Black hours: %{customdata[4]:.1f}%<extra></extra>")),
            name=scenario,
        ))
    fig.update_layout(
        geo={"scope": "usa", "projection": {"type": "albers usa"}, "fitbounds": "locations",
             "showland": True, "landcolor": "#202831", "showlakes": True, "lakecolor": DARK,
             "showocean": True, "oceancolor": DARK, "showcoastlines": True,
             "coastlinecolor": GRID, "showsubunits": True, "subunitcolor": "#56616C"},
    )
    return base_layout(fig, title, 620)


def fig_month_hour(month_hour: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    if not month_hour.empty:
        month_order = [month_label(m) for m in sorted(month_hour["Month_Number"].unique())]
        for month in month_order:
            part = month_hour[month_hour["Month"] == month]
            fig.add_trace(go.Scatter(x=part["Hour"], y=part["Mean_WBGT"], mode="lines", name=month,
                                     hovertemplate=month + " · %{x}:00<br>Mean WBGT: %{y:.1f}°F<extra></extra>"))
    fig.update_xaxes(title_text="Hour of day (Central)", tickmode="array", tickvals=list(range(24)))
    fig.update_yaxes(title_text="Mean WBGT (°F)")
    return base_layout(fig, "Mean WBGT by hour and month", 430)


def write_html_report(path: Path, figures: list[tuple[str, str, go.Figure]], cards: dict[str, str], notes: list[str],
                      assignment_text: str, policy_links: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cards_html = "".join(
        f'<div class="card"><div class="value">{html.escape(v)}</div><div class="label">{html.escape(k)}</div></div>'
        for k, v in cards.items()
    )
    note_html = "".join(f"<li>{html.escape(n)}</li>" for n in notes)
    link_html = " · ".join(f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{html.escape(label)}</a>' for label, url in policy_links)
    parts = []
    for i, (heading, description, fig) in enumerate(figures):
        plot = pio.to_html(fig, full_html=False, include_plotlyjs=("inline" if i == 0 else False), config={
            "responsive": True, "displaylogo": False, "scrollZoom": True,
        })
        parts.append(f'<section class="panel"><h2>{html.escape(heading)}</h2><p class="desc">{html.escape(description)}</p>{plot}</section>')
    document = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Texas WBGT Analysis</title>
<style>
:root{{--bg:{DARK};--panel:{PANEL};--text:{TEXT};--muted:{MUTED};--line:{GRID};--green:{ZONE_COLORS['Green']};--yellow:{ZONE_COLORS['Yellow']};--orange:{ZONE_COLORS['Orange']};--red:{ZONE_COLORS['Red']};}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--text);font:14px/1.5 Arial,sans-serif}}
.wrap{{max-width:1500px;margin:0 auto;padding:28px 28px 60px}} header{{padding:12px 2px 22px;border-bottom:1px solid var(--line);margin-bottom:20px}}
h1{{font-size:28px;margin:0 0 8px}} .sub{{color:var(--muted);max-width:950px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:20px 0}}
.card{{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:14px 16px}}
.value{{font-size:25px;font-weight:700}} .label{{color:var(--muted);font-size:12px;margin-top:4px}}
.notice{{background:#26251E;border:1px solid #6f632c;border-radius:8px;padding:14px 16px;margin:16px 0;color:#F2E9C9}}
.panel{{background:var(--panel);border:1px solid var(--line);border-radius:10px;margin:18px 0;padding:14px 16px 4px;overflow:hidden}}
h2{{font-size:18px;margin:4px 0;color:var(--text)}} .desc{{color:var(--muted);margin:0 0 4px;font-size:12px}}
li{{margin:5px 0}} .foot{{color:var(--muted);font-size:12px;margin-top:24px;padding-top:16px;border-top:1px solid var(--line)}}
a{{color:#8FC4F2}} code{{background:#20262D;padding:2px 5px;border-radius:4px}}
@media(max-width:700px){{.wrap{{padding:16px 10px}}h1{{font-size:23px}}.panel{{padding:10px 6px}}}}
</style></head><body><div class="wrap">
<header><h1>Texas WBGT: Heat Exposure Patterns</h1><div class="sub">Independent analysis of the cleaned Perry Weather export. Practice-window analyses use hourly averages of the 30-minute readings from 3:00–6:00 p.m. Central on weekdays. The graphs distinguish THSADA Region from UIL WBGT class.</div></header>
<div class="cards">{cards_html}</div>
<div class="notice"><strong>UIL class assignment:</strong> {html.escape(assignment_text)}<br><br><strong>Primary data screen:</strong> values outside the configured {WBGT_MIN_FOR_PRIMARY:g}–{WBGT_MAX_FOR_PRIMARY:g} °F range are flagged and excluded from primary charts. They are not deleted from the source CSV; a raw sensitivity table is also provided.</div>
{''.join(parts)}
<section class="panel"><h2>Reading the analysis</h2><ul>{note_html}</ul></section>
<div class="foot">Policy references: {link_html}<br>Generated locally from the cleaned CSV. Zone classification uses WBGT (not Heat Index). This is an environmental exposure analysis, not a record of actual practice activities, restrictions, heat illness, or school compliance.</div>
</div></body></html>'''
    path.write_text(document, encoding="utf-8")


# ---------------------------------------------------------------------------
# MAIN ANALYSIS
# ---------------------------------------------------------------------------


def run_analysis(input_path: Path, output_dir: Path, class_file: Path) -> None:
    if not input_path.exists():
        raise FileNotFoundError(f"Input CSV not found: {input_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    tables_dir = output_dir / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)

    print(f"Reading: {input_path}")
    wanted = ["Latitude", "Longitude", "Id", "ObservedAt", "AvgWBGT", "AvgHeatIndex", "Region"]
    dtype = {
        "Latitude": "float32", "Longitude": "float32", "Id": "category",
        "AvgWBGT": "float32", "AvgHeatIndex": "float32", "Region": "string",
    }
    raw = pd.read_csv(input_path, compression="infer", usecols=wanted, dtype=dtype, low_memory=False)
    missing_columns = [c for c in wanted if c not in raw.columns]
    if missing_columns:
        raise ValueError(f"Missing required columns: {missing_columns}")
    raw["ObservedAt"] = pd.to_datetime(raw["ObservedAt"], errors="coerce")
    raw["AvgWBGT"] = pd.to_numeric(raw["AvgWBGT"], errors="coerce")
    raw["AvgHeatIndex"] = pd.to_numeric(raw["AvgHeatIndex"], errors="coerce")
    raw["Region"] = pd.to_numeric(raw["Region"], errors="coerce").astype("Int64")

    raw_rows = int(len(raw))
    invalid_timestamp_rows = int(raw["ObservedAt"].isna().sum())
    raw = raw.dropna(subset=["ObservedAt"]).copy()

    bad_coord = (
        np.isclose(raw["Latitude"].astype(float), EXCLUDED_LAT, atol=COORD_TOLERANCE, rtol=0) &
        np.isclose(raw["Longitude"].astype(float), EXCLUDED_LON, atol=COORD_TOLERANCE, rtol=0)
    )
    bad_coordinate_rows_found = int(bad_coord.sum())
    if bad_coordinate_rows_found:
        print(f"Safety filter: removing {bad_coordinate_rows_found:,} residual rows at the previously excluded coordinate.")
        raw = raw.loc[~bad_coord].copy()

    raw_wbgt = raw["AvgWBGT"]
    missing_wbgt = int(raw_wbgt.isna().sum())
    below_screen = int(raw_wbgt.lt(WBGT_MIN_FOR_PRIMARY).sum()) if WBGT_MIN_FOR_PRIMARY is not None else 0
    above_screen = int(raw_wbgt.gt(WBGT_MAX_FOR_PRIMARY).sum()) if WBGT_MAX_FOR_PRIMARY is not None else 0
    if WBGT_MIN_FOR_PRIMARY is not None:
        valid_mask = raw["AvgWBGT"].ge(WBGT_MIN_FOR_PRIMARY)
    else:
        valid_mask = raw["AvgWBGT"].notna()
    if WBGT_MAX_FOR_PRIMARY is not None:
        valid_mask &= raw["AvgWBGT"].le(WBGT_MAX_FOR_PRIMARY)
    raw["WBGT_Primary"] = raw["AvgWBGT"].where(valid_mask)

    # Station inventory and editable UIL class file.
    print("Building station inventory and checking UIL class assignments...")
    meta = raw.groupby("Id", observed=True).agg(
        Latitude=("Latitude", "first"),
        Longitude=("Longitude", "first"),
        THSADA_Region=("Region", "first"),
        Observations=("Id", "size"),
        First_Observed=("ObservedAt", "min"),
        Last_Observed=("ObservedAt", "max"),
    ).reset_index().rename(columns={"Id": "StationID"})
    meta["THSADA_Region"] = meta["THSADA_Region"].astype("Int64")
    classes, assigned_stations = make_template(meta, class_file)
    total_stations = int(meta["StationID"].nunique())
    class_coverage = pct(assigned_stations, total_stations)

    # Create hourly station-level WBGT: average available valid 30-minute samples
    # from the same station and local-clock hour. AvgHeatIndex is retained only
    # as an auxiliary descriptor; UIL zones are assigned using WBGT only.
    print("Aggregating 30-minute readings into hourly station observations...")
    raw["HourStart"] = raw["ObservedAt"].dt.floor("h")
    hourly = raw.groupby(["Id", "HourStart"], observed=True).agg(
        Latitude=("Latitude", "first"),
        Longitude=("Longitude", "first"),
        THSADA_Region=("Region", "first"),
        WBGT=("WBGT_Primary", "mean"),
        WBGT_Raw_Hour_Mean=("AvgWBGT", "mean"),
        Valid_30min_Readings=("WBGT_Primary", "count"),
        Raw_Numeric_30min_Readings=("AvgWBGT", "count"),
        Mean_Heat_Index=("AvgHeatIndex", "mean"),
    ).reset_index()
    hourly = hourly.rename(columns={"Id": "Id"})
    hourly["Date"] = hourly["HourStart"].dt.normalize()
    hourly["Hour"] = hourly["HourStart"].dt.hour.astype("int8")
    hourly["Month_Number"] = hourly["HourStart"].dt.month.astype("int8")
    hourly["Month"] = hourly["Month_Number"].map(month_label)
    hourly["Weekday"] = hourly["HourStart"].dt.dayofweek < 5
    if WEEKDAYS_ONLY:
        analysis = hourly[hourly["Weekday"]].copy()
    else:
        analysis = hourly.copy()
    analysis = analysis.dropna(subset=["WBGT"]).copy()
    analysis["Zone_Class2"] = zone_for_class(analysis["WBGT"], 2)
    analysis["Zone_Class3"] = zone_for_class(analysis["WBGT"], 3)

    # Attach station-level class labels. Blank labels remain unclassified; do not
    # substitute THSADA Region for UIL class.
    analysis, assigned_stations, total_stations = apply_class_assignments(analysis, class_file)
    classes_complete = assigned_stations == total_stations

    # Practice-window station-hours and all-day hourly summaries.
    practice = analysis[analysis["Hour"].between(PRACTICE_START_HOUR, PRACTICE_END_HOUR - 1)].copy()
    print(f"Hourly rows: {len(hourly):,}; weekday valid hourly rows: {len(analysis):,}; practice station-hours: {len(practice):,}")

    # Primary QA / coverage summary.
    date_start = raw["ObservedAt"].min()
    date_end = raw["ObservedAt"].max()
    raw_min = float(raw_wbgt.min()) if raw_wbgt.notna().any() else None
    raw_max = float(raw_wbgt.max()) if raw_wbgt.notna().any() else None
    qa = {
        "source_file": input_path.name,
        "raw_rows_read": raw_rows,
        "rows_after_invalid_timestamp_removal": int(len(raw)),
        "invalid_timestamp_rows": invalid_timestamp_rows,
        "residual_excluded_coordinate_rows_removed": bad_coordinate_rows_found,
        "unique_stations": total_stations,
        "date_start_local": str(date_start),
        "date_end_local": str(date_end),
        "missing_avgwbgt_rows": missing_wbgt,
        "avgwbgt_below_primary_screen_rows": below_screen,
        "avgwbgt_above_primary_screen_rows": above_screen,
        "primary_screen_min_f": WBGT_MIN_FOR_PRIMARY,
        "primary_screen_max_f": WBGT_MAX_FOR_PRIMARY,
        "raw_numeric_wbgt_min_f": raw_min,
        "raw_numeric_wbgt_max_f": raw_max,
        "hourly_station_rows": int(len(hourly)),
        "valid_hourly_rows_used": int(len(analysis)),
        "practice_station_hours_used": int(len(practice)),
        "weekdays_only": WEEKDAYS_ONLY,
        "uil_stations_assigned": assigned_stations,
        "uil_station_assignment_coverage_pct": class_coverage,
        "complete_uil_class_assignment": bool(classes_complete),
        "uil_class_file": str(class_file),
    }
    (output_dir / "quality_summary.json").write_text(json.dumps(qa, indent=2), encoding="utf-8")

    print("Creating monthly, hourly, daily and regional summaries...", flush=True)

    monthly2 = monthly_metrics(practice, "Zone_Class2", "Class 2 thresholds")
    monthly3 = monthly_metrics(practice, "Zone_Class3", "Class 3 thresholds")
    monthly_all = pd.concat([monthly2, monthly3], ignore_index=True)
    write_csv(monthly_all, tables_dir / "monthly_practice_metrics_class_scenarios.csv")

    hourly_distribution2 = zone_distribution(analysis, "Hour", "Zone_Class2")
    hourly_distribution3 = zone_distribution(analysis, "Hour", "Zone_Class3")
    hourly_distribution2["Scenario"] = "Class 2 thresholds"
    hourly_distribution3["Scenario"] = "Class 3 thresholds"
    write_csv(pd.concat([hourly_distribution2, hourly_distribution3], ignore_index=True), tables_dir / "hourly_zone_distribution.csv")

    windows2 = schedule_window_summary(analysis, "Zone_Class2")
    windows3 = schedule_window_summary(analysis, "Zone_Class3")
    windows2["Scenario"] = "Class 2 thresholds"
    windows3["Scenario"] = "Class 3 thresholds"
    write_csv(pd.concat([windows2, windows3], ignore_index=True), tables_dir / "alternative_practice_windows.csv")

    daily2 = zone_distribution(practice.assign(Date_Label=practice["Date"].dt.strftime("%Y-%m-%d")), "Date_Label", "Zone_Class2")
    daily3 = zone_distribution(practice.assign(Date_Label=practice["Date"].dt.strftime("%Y-%m-%d")), "Date_Label", "Zone_Class3")
    daily2 = daily2.rename(columns={"Date_Label": "Date"})
    daily3 = daily3.rename(columns={"Date_Label": "Date"})
    daily2["Date"] = pd.to_datetime(daily2["Date"])
    daily3["Date"] = pd.to_datetime(daily3["Date"])
    write_csv(pd.concat([daily2.assign(Scenario="Class 2 thresholds"), daily3.assign(Scenario="Class 3 thresholds")], ignore_index=True), tables_dir / "daily_practice_zone_distribution.csv")

    region2 = zone_distribution(practice, "THSADA_Region", "Zone_Class2")
    region3 = zone_distribution(practice, "THSADA_Region", "Zone_Class3")
    region2["Scenario"] = "Class 2 thresholds"
    region3["Scenario"] = "Class 3 thresholds"
    write_csv(pd.concat([region2, region3], ignore_index=True), tables_dir / "region_practice_zone_distribution.csv")

    # Station-level rankings under each threshold scenario.
    station2 = station_summary(practice.assign(Zone=practice["Zone_Class2"]), meta, "Zone", "Class 2 thresholds")
    station3 = station_summary(practice.assign(Zone=practice["Zone_Class3"]), meta, "Zone", "Class 3 thresholds")
    write_csv(station2, tables_dir / "station_rankings_class2_scenario.csv")
    write_csv(station3, tables_dir / "station_rankings_class3_scenario.csv")

    # Optional observed mixed-class view. Only stations with a supplied UIL_Class
    # contribute; coverage is printed prominently. Full class-adjusted results
    # should only be quoted when coverage reaches 100%.
    assigned_practice = practice[practice["Zone_Actual"].notna()].copy()
    assigned_summary = pd.DataFrame()
    station_actual = pd.DataFrame()
    if not assigned_practice.empty:
        assigned_practice["Zone_Actual"] = assigned_practice["Zone_Actual"].astype(str)
        assigned_day_metrics = practice_day_metrics(assigned_practice, "Zone_Actual")
        actual_rows = []
        comparison_specs = [
            ("All assigned stations — own UIL class", assigned_practice, "Zone_Actual", "Mixed assigned classes"),
            ("Class 2 stations — Class 2 thresholds", assigned_practice[assigned_practice["UIL_Class"] == 2], "Zone_Class2", "Class 2"),
            ("Class 2 stations — Class 3 thresholds", assigned_practice[assigned_practice["UIL_Class"] == 2], "Zone_Class3", "Class 2 counterfactual"),
            ("Class 3 stations — Class 3 thresholds", assigned_practice[assigned_practice["UIL_Class"] == 3], "Zone_Class3", "Class 3"),
            ("Class 3 stations — Class 2 thresholds", assigned_practice[assigned_practice["UIL_Class"] == 3], "Zone_Class2", "Class 3 counterfactual"),
        ]
        for label, subset, zcol, group_label in comparison_specs:
            subset = subset.dropna(subset=[zcol]).copy()
            n = len(subset)
            days = practice_day_metrics(subset, zcol)
            actual_rows.append({
                "Class_Label": label,
                "Class_Group": group_label,
                "Assigned_Stations": int(subset["Id"].nunique()),
                "Practice_Station_Hours": int(n),
                "Black_Pct": pct(subset[zcol].eq("Black").sum(), n),
                "Red_Or_Black_Pct": pct(subset[zcol].isin(["Red", "Black"]).sum(), n),
                "Yellow_Or_Worse_Pct": pct(subset[zcol].isin(["Yellow", "Orange", "Red", "Black"]).sum(), n),
                "No_Full_Pads_Station_Days_Pct": pct(days["No_Full_Pads_Hour"].sum(), len(days)),
                "Complete_Station_Days": int(len(days)),
            })
        assigned_summary = pd.DataFrame(actual_rows)
        write_csv(assigned_summary, tables_dir / "observed_assigned_uil_class_comparison.csv")
        station_actual = station_summary(assigned_practice.assign(Zone=assigned_practice["Zone_Actual"]), meta, "Zone", "Assigned UIL class")
        station_actual = station_actual.merge(classes[["StationID", "UIL_Class"]], on="StationID", how="left")
        write_csv(station_actual, tables_dir / "station_rankings_assigned_uil_class.csv")

    # Compact class-scenario summary, always available.
    class_scenario_rows = []
    for label, col in [("Class 2 thresholds applied to all stations", "Zone_Class2"), ("Class 3 thresholds applied to all stations", "Zone_Class3")]:
        s = practice[col].dropna()
        class_scenario_rows.append({
            "Scenario": label,
            "Practice_Station_Hours": int(len(s)),
            "Black_Pct": pct(s.eq("Black").sum(), len(s)),
            "Red_Or_Black_Pct": pct(s.isin(["Red", "Black"]).sum(), len(s)),
            "Yellow_Or_Worse_Pct": pct(s.isin(["Yellow", "Orange", "Red", "Black"]).sum(), len(s)),
        })
    class_scenarios = pd.DataFrame(class_scenario_rows)
    write_csv(class_scenarios, tables_dir / "class_threshold_scenario_comparison.csv")

    # Monthly mean WBGT by hour, for detecting seasonal/time-of-day patterns.
    mh = analysis.groupby(["Month_Number", "Month", "Hour"], observed=True).agg(
        Mean_WBGT=("WBGT", "mean"), Station_Hours=("WBGT", "size")
    ).reset_index()
    write_csv(mh, tables_dir / "month_hour_mean_wbgt.csv")

    # Sensitivity comparison: use the raw hourly mean already calculated before
    # applying the primary QA screen. This avoids scanning the 5-million-row file a second time.
    raw_hourly = hourly[["Id", "HourStart", "Hour", "Date", "WBGT_Raw_Hour_Mean"]].copy()
    if WEEKDAYS_ONLY:
        raw_hourly = raw_hourly[raw_hourly["HourStart"].dt.dayofweek < 5]
    raw_practice = raw_hourly[raw_hourly["Hour"].between(PRACTICE_START_HOUR, PRACTICE_END_HOUR - 1)]
    sensitivity = []
    for cls, label in [(2, "Class 2"), (3, "Class 3")]:
        z = zone_for_class(raw_practice["WBGT_Raw_Hour_Mean"], cls)
        n = int(z.notna().sum())
        sensitivity.append({
            "Scenario": label,
            "Method": "All numeric WBGT readings; no 40–110 screening",
            "Practice_Station_Hours": n,
            "Black_Pct": pct(z.eq("Black").sum(), n),
            "Red_Or_Black_Pct": pct(z.isin(["Red", "Black"]).sum(), n),
        })
    write_csv(pd.DataFrame(sensitivity), tables_dir / "raw_vs_screened_sensitivity.csv")

    # QA flags by station (record-level counts aggregated by station).
    qa_raw = raw[["Id", "AvgWBGT"]].copy()
    qa_raw["_missing"] = qa_raw["AvgWBGT"].isna().astype("int8")
    qa_raw["_below"] = qa_raw["AvgWBGT"].lt(40).astype("int8")
    qa_raw["_above"] = qa_raw["AvgWBGT"].gt(110).astype("int8")
    qa_raw["_below0"] = qa_raw["AvgWBGT"].lt(0).astype("int8")
    qa_raw["_below40"] = qa_raw["AvgWBGT"].lt(40).astype("int8")
    qa_station = qa_raw.groupby("Id", observed=True).agg(
        Raw_Observations=("Id", "size"),
        Missing_WBGT=("_missing", "sum"),
        WBGT_Below_0=("_below0", "sum"),
        WBGT_Below_40=("_below40", "sum"),
        WBGT_Above_110=("_above", "sum"),
        Mean_Raw_WBGT=("AvgWBGT", "mean"),
        Max_Raw_WBGT=("AvgWBGT", "max"),
    ).reset_index().rename(columns={"Id": "StationID"})
    qa_station = qa_station.merge(meta, on="StationID", how="left")
    write_csv(qa_station.sort_values(["WBGT_Above_110", "WBGT_Below_40"], ascending=False), tables_dir / "station_quality_flags.csv")

    # Build figures. Monthly charts are split by class scenarios until the
    # station class file is complete. THSADA Regions are never used as UIL class.
    fig1 = fig_monthly(monthly2, monthly3)
    fig2 = fig_hourly(analysis)
    fig3 = fig_windows(windows2, windows3)
    fig4 = fig_daily(daily2, daily3)
    fig5 = fig_regions(region2, region3)
    fig6 = fig_class_comparison(class_scenarios, assigned_summary)
    fig7 = fig_month_hour(mh)
    fig8 = fig_station_map(station_actual, station3, classes_complete)

    assigned_text = (
        f"{assigned_stations:,} of {total_stations:,} stations assigned ({class_coverage:.1f}%). "
        + ("All stations have a Class 2 or Class 3 assignment; the mixed-class panel uses those assignments." if classes_complete
           else "The mixed-class statewide view is not complete yet. Class 2 and Class 3 charts are separate threshold scenarios, not actual statewide class assignments. Edit the UIL_Class column in the station-class CSV.")
    )
    date_text = f"{date_start:%Y-%m-%d}" if pd.notna(date_start) else "unknown"
    date_end_text = f"{date_end:%Y-%m-%d}" if pd.notna(date_end) else "unknown"
    cards = {
        "Rows in cleaned source": f"{raw_rows:,}",
        "Weather stations": f"{total_stations:,}",
        "Date coverage": f"{date_text} to {date_end_text}",
        "Hourly station readings used": f"{len(analysis):,}",
        "3–6 p.m. practice station-hours": f"{len(practice):,}",
        "UIL class assignments": f"{assigned_stations:,}/{total_stations:,}",
    }
    notes = [
        "Each station-hour is the mean of the available valid 30-minute WBGT readings for that station and local-clock hour. A partial hour with one valid 30-minute value is retained; Valid_30min_Readings in the hourly table shows coverage.",
        "The 3–6 p.m. window uses the 3 p.m., 4 p.m. and 5 p.m. hourly bins. School-day summaries are weekday station-days with all three bins present; they are station-day estimates, not confirmed school attendance or practice records.",
        "Green/yellow/orange/red/black zones are assigned from WBGT, not AvgHeatIndex. Thresholds: Class 2 <79.7, 79.7–<84.7, 84.7–<87.7, 87.7–<89.8, ≥89.8°F; Class 3 <82.0, 82.0–<87.0, 87.0–<90.1, 90.1–<92.1, ≥92.1°F.",
        "The policy becomes mandatory August 1, 2026. May–July are included as pre-mandate seasonal context; August onward is the mandatory-policy period. The current cleaned export's date coverage is shown above, and the script does not invent missing months.",
        "The data contain THSADA Region numbers, not UIL WBGT classes. The official UIL map should be used to assign Class 2 or Class 3 in station_classes.csv. Do not use THSADA Region as a substitute for UIL class.",
        "The dataset is environmental measurement data. It cannot establish which sport practiced, whether a team actually practiced, equipment worn, break compliance, illness events, or school policy compliance. UIL practice restrictions do not apply to competitions in the same way; contests have separate guidance, including rapid-cooling-zone requirements at the Class 2/Class 3 yellow thresholds.",
        "UIL requires WBGT checks within 15 minutes before practice and every 30 minutes during activity. The CSV has half-hour observations, but it may not contain an observation exactly within the 15-minute pre-practice interval; that requirement cannot be verified from this dataset alone.",
        "Read raw_vs_screened_sensitivity.csv to see whether the 40–110°F primary QA screen materially changes practice-window percentages. Read station_quality_flags.csv to find sensors contributing unusual readings.",
    ]
    policy_links = [
        ("UIL 2026–2027 Required Plan", "https://www.uiltexas.org/health/info/heat-stress-and-athletic-participation"),
        ("Perry Weather Texas UIL policy guide", "https://perryweather.com/texas-uil-weather-policy-guide/"),
        ("UIL WBGT classification map", "https://www.uiltexas.org/files/health/WBGTMap.jpg"),
        ("UIL WBGT activity chart", "https://www.uiltexas.org/files/athletics/25-26WBGTChart.png"),
    ]
    report_path = output_dir / "wbgt_report.html"
    write_html_report(report_path, [
        ("Monthly practice-window impact", "Three measures are shown: share of hourly practice station-hours in black; share in red or black; and complete weekday station-days with no hour cool enough for full pads (all three hours orange or worse).", fig1),
        ("The black-zone exposure peaks by hour of day", "Share of valid weekday station-hours in each UIL heat zone, grouped by local Central-time hour. Class 2 and Class 3 are shown as separate threshold scenarios.", fig2),
        ("Moving practice time changes exposure", "Zone mix for six candidate 3-hour windows. Only station-days with all three hourly bins present are included in each window.", fig3),
        ("Daily heat-zone pattern during 3–6 p.m.", "Each date is split into the share of valid station-hours in each zone. This shows how heat exposure changes across the season.", fig4),
        ("Heat-zone pattern by THSADA Region", "Regions are displayed using the numeric Region field supplied in the CSV. The order is sorted by black-zone share within each threshold scenario.", fig5),
        ("Class-adjusted comparison", "Actual Class 2 versus Class 3 station groups are shown only when station class assignments are available. Otherwise this chart compares the two all-station threshold scenarios.", fig6),
        ("Mean WBGT by hour and month", "This helps separate the seasonal pattern from the time-of-day pattern. Averages use the primary QA-screened hourly WBGT values.", fig7),
        ("Where station-level black-zone readings occurred", "Dot color shows each station's black-zone share during weekday 3–6 p.m. hours. When station classes are incomplete, this map is explicitly labeled as a Class 3 scenario.", fig8),
    ], cards, notes, assigned_text, policy_links)

    print("\nAnalysis complete.")
    print(f"Report: {report_path}")
    print(f"Station class file: {class_file}")
    print(f"Tables: {tables_dir}")
    print(f"Class assignment coverage: {assigned_stations:,}/{total_stations:,} ({class_coverage:.1f}%)")
    print(f"Rows outside primary WBGT screen: {below_screen + above_screen:,} (below={below_screen:,}; above={above_screen:,})")
    print("Open wbgt_report.html in a browser. No server or internet connection is required for the charts.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a UIL class-aware Texas WBGT analysis report.")
    parser.add_argument("--input", default="data/WBGT+HEAT_cleaned_excluding_32.803272_-96.841213.csv.gz",
                        help="Path to the cleaned .csv or .csv.gz file")
    parser.add_argument("--output", default="outputs", help="Output folder for HTML report and CSV tables")
    parser.add_argument("--class-file", default="data/station_classes.csv",
                        help="Editable station-to-UIL-class assignment CSV")
    args = parser.parse_args()

    run_analysis(Path(args.input).expanduser(), Path(args.output).expanduser(), Path(args.class_file).expanduser())


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
