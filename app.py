# EU Economies dashboard: Overview page.

# Run from the project root:
#   streamlit run app.py

# Reads data/processed/all_series_YYYY-MM-DD.csv created by 'python src/clean.py')

from pathlib import Path

import pandas as pd
import streamlit as st
import yaml 

from src import charts

###NEED TO MODIFY PATH BELOW SO THAT IT CAPTURES THE LATEST FILE FROM THE FOLDER WITH THE LATEST DATE (NOT TODAY)
DATA_FILE = Path("data/processed/all_series.csv")
CONFIG_FILE = Path("config.yaml")

st.set_page_config(page_title="EU Economies Dashboard", layout="wide")


@st.cache_data
def load_config():
    with open(CONFIG_FILE, encoding="utf-8") as f:
        return yaml.safe_load()


@st.cache_data
def load_data():
    return pd.read_csv(DATA_FILE, parse_dates=["date"])

def show(fig):
    # Display a Plotly figure full-width (works across Streamlit versions)
    
    try: 
        st.plotly_chart(fig, width="stretch")
    except TypeError:
        st.plotly_chart(fig, use_container_width=True)


# ------------------------------------------------------------ load
if not DATA_FILE.exists():
    st.error(f"{DATA_FILE} not found. Run 'python src/clean.py' first.")
    st.stop()

config = load_config()
names = {c["code"]: c["name"] for c in config["cuntries"]}
indicators = config["indicators"]
data = load_data()

# ------------------------------------------------------------ sidebar
st.sidebar.header("Filters")

available = [k for k in indicators if k in data["indicator"].unique()]
indicator = st.sidebar.selectbox(
    "Indicator", available, format_func=lambda k: indicators[k]["label"]
)
spec = indicators[indicator]
unit = spec.get("unit", "")
frequency = spec.get("frequency", "monthly")
period_word = charts.PERIOD_WORD[frequency]
slider_format = "DD MMM YYYY" if frequency == "daily" else "MMM YYYY"

d = data[data["indicator"] == indicator]

countries = st.sidebar.multiselect(
    "Countries",
    options=sorted(d["country"].unique(), key=lambda c: names,get(c, c)),
    default=sorted(d["country"].unique(), key=lambda c: names.get(c, c)),
    format_func=lambda c: names.get(c, c)
)

min_date = d["date"].min().to_pydatetime()
max_date = d["date"].max().to_pydatetime()
start, end = st.sidebar.slider(
    "Date Range",
    min_value=min_date,
    max_value=max_date,
    value=(min_date, max_date),
    format=slider_format
)

filtered = d[
    d["country"].isin(countries) & (d["date"] >= start) & (d["date"] <= end)
]


# ---------------------------------------------------------------------- page
st.title("EU Economies Overview")
st.caption(spec["label"])

if filtered.empty:
    st.warning("No data for this selection")
    st.stop()

# Latest readings (full history, so they ignore the date slides)
latest = charts.latest_values(d[d["country"].isin(countries)])
order = {code: i for i, code in enumerate(names)}
latest = latest.sort_values("country", key=lambda s: s.map(order)).reset_index(drop=True)

cols = st.columns(len(latest))
for col, in (_, row) in zip(cols, latest.iterrows()):
    col.metric(
        label=names.get(row["country"], row["country"]),
        value=f"{row['value']:.1f}",
        delta=f"{row['change']:.1f} vs prior {period_word}",
        delta_color="off"
    )
    col.caption(f"Latest: {charts.format_period(row['date'], frequency)}")

show(charts.line_chart(filtered, names, f"{spec['label']} over time", unit))

left, right = st.columns(2)
with left:
    show(charts.latest_bar(latest, names, "Latest reading by country", unit))
with right:
    show(
        charts.heatmap(
            filtered, 
            names,
            "Most recent periods",
            periods=12 if frequency in ("daily", "monthly") else 8, 
            frequency=frequency,
            midpoint=spec.get("midpoint")
        )
    )

st.caption(
    "Source: ECB Data Portal. Values are as downloaded and cleaned by this project;"
    "see the README for the validation checks applied."
)