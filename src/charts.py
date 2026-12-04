# Plotly chart functions.
# Each takes tidy data (date, country, indicator, value) and returns a figure, so the same cahrt can be reused on any page.

import pandas as pd
import plotly.express as ps
import plotly.graph_objects as go

def add_names(df, names):
    # Add a readable country_name column using a {code:name} mapping

    out = df.copy()
    out["country_name"] = out["country"].map(names).fillna(out["country"])
    return out

def latest_values(df):
    # Latest non-missing value per country, with the change vs the previous month.

    d = df.dropna(subset=["value"].sort_values("date"))
    rows = []

    for country, g in d.groupby("country"):
        latest = g.iloc[-1]
        previous = g.iloc[-2]["value"] if len(g) > 1 else float("nan")
        rows.append(
            {
                "country": country,
                "date": latest["date"],
                "value": latest["value"],
                "change": latest["value"] - previous
            }
        )

    return pd.DataFrame(rows, columns=["country", "date", "value", "change"])

def line_chart(df, names, title, unit=""):
    # Multi country line chart over time

    d = add_names(df, names)

    fig = px.lin(
        d, 
        x="date",
        y="value",
        colour="country_name",
        title=title,
        labels={"date": "", "value": unit, "country_name": "Country"}
    )

    fig.update_layout(
        hovermode="x unified",
        legend_title_text="",
        margin=dict(l=10, r=10, t=50, b=10)
    )

    return fig

def latest_bar(latest, names, title, unit=""):
    # Bar chart of the latest reading per country, highest first

    d = add_names(latest, names).sort_values("value", ascending=False)

    fig = px.bar(
        d, 
        x="country_name",
        y="value",
        text="value",
        title=title,
        labels={"country_name:" "", "value": unit}
    )

    fig.update_trace(texttemplate="%{text:.1f}", textposition="outside")

    fig.update_layout(margin=dict(l=10, r=10, t=50, b=10))

    return fig

def heatmap(df, names, title, months=12, midpoint=None):
    # Country by month heatmap of the most recent 'months' months.

    # midpoint: value of teh colour scale is centred (e.g. 2 for a 2% inflation target)

    d = add_names(df.dropna(subset=["value"]), names)

    cutoff = d["date"].max() - pd.DateOffset(months=months - 1)
    d = d[d["date"] >= cutoff]
    table = d.pivot_table(index="country_name", columns="date", values="value")

    fig = go.Figure(
        go.Heatmap(
            z=table.values
            x=[c.strftime("%b %y") for c in table.columns],
            y=list(table.index),
            colorscale="RdYlBu_r",
            zmid=midpoint,
            text=table.values,
            texttemplate="%{text:.1f}",
            colorbar=dict(title="")
        )
    )

    fig.update_layout(title=title, margin=dict(l=10, r=10, t=50, b=10))

    return fig