import plotly.graph_objects as go

import analysis

CATEGORY_COLORS = {"Hypertension": "#dc3c3d", "Elevated": "#fbb315", "Normal": "#0aac23"}
STATUS_COLORS = {"Complete": "#338ced", "Incomplete": "#fbb315", "Missing": "#dc3c3d"}
LINE_COLORS = {"Systolic": "#e76624", "Diastolic": "#338ced"}
HEART_RATE_COLOR = "#9b59b6"
LIMIT_COLOR = "#888888"


def set_layout(figure, height):
    ## dragging is off, so swiping over a chart on a phone scrolls the page
    figure.update_layout(
        height=height,
        dragmode=False,
        margin=dict(l=0, r=10, t=10, b=0),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
        bargap=0.15,
    )
    return figure


def draw_trend(trend, period):
    figure = go.Figure()
    ## name is "Systolic" or "Diastolic"
    ## color is the line color for that name
    for name, color in LINE_COLORS.items():
        figure.add_scatter(
            x=trend["time"], y=trend[name.lower()], name=name,
            mode="lines+markers", line=dict(color=color, width=2), marker=dict(size=7),
            hovertemplate="%{y:.0f} mmHg",
        )

    ## heart rate shares the axis, since its numbers fall in a similar range. It is dotted because its unit is bpm
    figure.add_scatter(
        x=trend["time"], y=trend["pulse"], name="Heart rate",
        mode="lines+markers", line=dict(color=HEART_RATE_COLOR, width=2, dash="dot"), marker=dict(size=5),
        hovertemplate="%{y:.0f} bpm",
    )

    ## thin lines mark where hypertension starts for each measure
    for limit in [analysis.HYPERTENSION_SYSTOLIC, analysis.HYPERTENSION_DIASTOLIC]:
        figure.add_hline(y=limit, line=dict(color=LIMIT_COLOR, width=1))

    ## tapping a date shows all the values together
    figure.update_layout(hovermode="x unified")
    figure.update_xaxes(tickformat="%H:%M" if period == "Day" else "%b %d", nticks=6, showgrid=False)
    figure.update_yaxes(title="mmHg or bpm")
    return set_layout(figure, height=300)


def draw_share_bars(names, percents, labels, colors, opacities, height):
    """Draw horizontal bars, with the count and percent written beside each one."""
    figure = go.Figure(go.Bar(
        x=percents, y=names, orientation="h", text=labels, textposition="outside", cliponaxis=False,
        marker=dict(color=colors, opacity=opacities, cornerradius=4),
        hovertemplate="%{y}: %{text}<extra></extra>",
    ))
    ## the range is wider than the longest bar, to leave room for its label
    figure.update_xaxes(visible=False, range=[0, max(percents) * 2 + 1])
    figure.update_yaxes(autorange="reversed", showgrid=False, ticksuffix="  ")
    figure = set_layout(figure, height)
    return figure.update_layout(bargap=0.4)


def draw_categories(counts):
    ## row is one category, like (category="Elevated", count=67, percent=42.7)
    labels = [f"{row.count} ({row.percent:.0f}%)" for row in counts.itertuples(index=False)]
    colors = list(counts["category"].map(CATEGORY_COLORS))
    return draw_share_bars(counts["category"], counts["percent"], labels, colors, 1, height=130)


def draw_hypertension_times(counts):
    counts = counts.set_index("group").reindex(analysis.TIMES_OF_DAY).dropna().reset_index()
    ## row is one time of day, like (group="Morning (6:00-11:59)", label="24 of 55", percent=43.6)
    labels = [f"{row.label} ({row.percent:.0f}%)" for row in counts.itertuples(index=False)]
    return draw_share_bars(
        counts["group"], counts["percent"], labels, CATEGORY_COLORS["Hypertension"], get_opacities(counts), height=170
    )


def get_opacities(counts):
    ## bars with too few readings are faded
    return [1 if enough else 0.4 for enough in counts["enough"]]


def draw_hypertension_dates(counts):
    figure = go.Figure(go.Bar(
        x=counts["group"], y=counts["percent"], customdata=counts["label"],
        marker=dict(color=CATEGORY_COLORS["Hypertension"], opacity=get_opacities(counts)),
        hovertemplate="%{x|%a, %b %d, %Y}<br>%{customdata} readings (%{y:.0f}%)<extra></extra>",
    ))
    ## tapping above or near a thin bar still finds it
    figure.update_layout(hovermode="x")
    figure.update_xaxes(tickformat="%b %d", nticks=6, showgrid=False)
    figure.update_yaxes(title="% of day's readings", range=[0, 100])
    return set_layout(figure, height=240)


def draw_recordings(daily):
    figure = go.Figure()
    ## status is "Complete", "Incomplete", or "Missing"
    ## color is the color for that status
    for status, color in STATUS_COLORS.items():
        days = daily[daily["status"] == status]
        details = days["missing_times"].map(lambda times: f"<br>No reading in: {times}" if times else "")
        style = dict(
            x=days["date"], y=days["count"], name=status, customdata=details, marker=dict(color=color),
            hovertemplate="%{x|%a, %b %d, %Y}<br>%{y} readings%{customdata}<extra></extra>",
        )
        if status == "Missing":
            ## a day with no readings has no bar, so it is marked with a cross
            style["marker"] = dict(color=color, symbol="x", size=8)
            figure.add_scatter(mode="markers", **style)
        else:
            figure.add_bar(**style)

    figure.update_layout(barmode="overlay", hovermode="x")
    figure.update_xaxes(tickformat="%b %d", nticks=6, showgrid=False)
    figure.update_yaxes(title="Readings per day", rangemode="tozero")
    return set_layout(figure, height=260)
