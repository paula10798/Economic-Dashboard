## Clean and validate data into the tidy format used by the dashboard.

## Tidy format: date, country, indicator, value.

## Each indicator in config.yaml can set:
##  frequency: daily | monthly | quarterly | annual  (default monthly)
##  max_jump: flag changes larger than this between observations (optional)
##  value_range: [low, high] plausible range (optional)

## Input handled here: a spreadsheet (.xlsx/.xls) or CSV whose rows look like
## - date,value
## - 2015-01-01,-0.6
## - 2015-02-01,-0.3
## stored either as ONE coumn of text ("2015-01-01,-0.6") or as TWO columns (date,value). 

## Run from the project root, for example:
## python src/clean.py                      (loads everything listed in config.yaml)
## python src/clean.py FILE --country DE    (loads a single file)

import argparse
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

TIDY_COLUMNS = ["date", "country", "indicator", "value"]

# pandas period codes used to snap dates to the start of their period
PERIOD_CODE = {"daily": None, "monthly": "M", "quarterly": "Q", "annual": "Y"}
# pandas date_range codes used to look for missing periods (daily is skipped)
RANGE_CODE = {"monthly": "MS", "quarterly": "QS", "annual": "YS"}

def check_frequency(frequency):
    if frequency not in PERIOD_CODE:
        raise ValueError(f"Unknown '{frequency}', Use one of {list(PERIOD_CODE)}.")

def snap_to_period_start(dates, frequency):
    # Move dates to the first day of their month / quarter/ year (daily: just drop the time).

    code = PERIOD_CODE[frequency]
    if code is None: 
        return dates.dt.normalize()
    return dates.dt.to_period(code).dt.to_timestamp()



# ------------------------------------------------------------------------ reading
def read_raw(path):
    # Read the file with no header, everything as text
    path = Path(path)
    if path.suffix.lower() in {".xlsx", ".xlsm", ".xls"}:
        raw = pd.read_excel(path, header=None, dtype=str)
    else:
        raw = pd.read_csv(path, header=None, dtype=str, skip_blank_lines=True)
    return raw.dropna(how="all")  # drop empty rows

def split_columns(raw):
    # Returns a two-column text table (date, value) whatever the layout.
    if raw.shape[1] == 1:
        # Single column holding text like "2015-01-01,-0.6"
        parts = raw.iloc[:, 0].astype(str).str.split(",", n=1, expand=True)
        if parts.shape[1] < 2:
            raise ValueError("Expected rows like 'YYYY-MM-DD,value' but found no commas.")
    else:
        parts = raw.iloc[:, :2].astype(str)
    
    parts.columns = ["date", "value"]
    for col in parts.columns:
        parts[col] = parts[col].str.strip().str.strip('"\'').str.strip()
    
    # Drop the header row ("date,value") if present
    parts = parts[parts["date"].str.lower() != "date"]
    return parts.reset_index(drop=True)

def to_tidy(parts, country, indicator):
    # Convert text columns to real dates and numbers and add labels.
    # Bad dates become NaT and bad numbers become NaN, so validate() can report them. 
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(parts["date"], format="%Y-%m-%d", errors="coerce"),
            "value": pd.to_numeric(parts["value"], errors="coerce"),
        }
    )
    df["country"] = country
    df["indicator"] = indicator
    return df[TIDY_COLUMNS].reset_index(drop=True)


# ------------------------------------------------------------------------ validating
def validate(df, frequency="monthly", max_jump=None, value_range=None):
    # Check a tidy DataFrame and return a table of issues (empty = all clear)

    # frequency: daily, monthly, quarterly or annual
    # max_jump: flag month-to-month changes larger than this many percentage points
    #           (None = skip the check)
    # value_range: (low, high) plausible range (None = skip check)

    check_frequency(frequency)
    issues = []

    def add(country, indicator, date, check, detail):
        issues.append(
            {
                "country": country,
                "indicator": indicator,
                "date": date,
                "check": check,
                "detail": detail,
            }
        )
    
    for (country, indicator), g in df.groupby(["country", "indicator"]):
        g = g.sort_values("date")

        # 1. Unparseable dates
        for _ in range(int(g["date"].isnull().sum())):
            add(country, indicator, pd.NaT, "bad_date", "Date could not be read")

        valid = g.dropna(subset=["date"])

        # 2. Missing or unreadable values
        for d in valid.loc[valid["value"].isna(), "date"]:
            add(country, indicator, d, "missing_value", "Value is blank or not a number")
        
        # 3. Duplicate dates
        dup = valid[valid.duplicated("date", keep=False)]
        for d in dup["date"].drop_duplicates():
            add(country, indicator, d, "duplicate_date", "Date appears more than once")
        
        # 4. Dates not on the first day of the month
        snapped = snap_to_period_start(valid["date"], frequency)
        for d in valid.loc[valid["date"] != snapped, "date"]:
            add(country, indicator, d, "not_period_start", f"{frequency.capitalize()} data should use the first day of the period")
        
        # 5. Missing months in the middle of the series (not checked for the daily data)
        if frequency in RANGE_CODE and not valid.empty:
            expected = pd.date_range(snapped.min(), snapped.max(), freq=RANGE_CODE[frequency])
            for d in expected.difference(pd.DatetimeIndex(snapped)):
                add(country, indicator, d, "missing_period", "No row for this period")
        
        # 6. Values outside a plausible range
        if value_range is not None:
            low, high = value_range
            out = valid[(valid["value"] < low) | (valid["value"] > high)]
            for d, v in zip(out["date"], out["value"]):
                add(country, indicator, d, "out_of_range", f"Value {v} outside {low} to {high}")

        
        # 7. Large month-to-month jumps
        if max_jump is not None:
            series = valid.drop_duplicates("date").sort_values("date")
            change = series["value"].diff().abs()
            flagged = change > max_jump
            for d, c in zip(series.loc[flagged, "date"], change[flagged]):
                add(country, indicator, d, "large_jump", f"Changed by {c:.2f} vs previous observation")
        
    return pd.DataFrame(
        issues, columns=["country", "indicator", "date", "check", "detail"]
    )


# ------------------------------------------------------------------------ cleaning
def clean(df, frequency="monthly"):
    # Return a sorted, de-duplicated copy with all dates set to the start of their period.
    
    # Rows with unreadable dates are dropped. Missing values are kept (as NaN)
    # so gaps stay visible in charts instead of being siliently filled.

    check_frequency(frequency)

    out  = df.dropna(subset=["date"]).copy()
    out["date"] = snap_to_period_start(out["date"], frequency)
    out = out.sort_values(["country", "indicator", "date"])
    out = out.drop_duplicates(subset=["country", "indicator", "date"], keep="last")
    return out.reset_index(drop=True)

def load_and_clean(path, country, indicator, frequency="monthly", **validate_kwargs):
    # Full pipeline for one file. Returns (clean_df, issues_df).

    parts = split_columns(read_raw(path))
    tidy = to_tidy(parts, country, indicator)
    issues = validate(tidy, frequency=frequency, **validate_kwargs) # VALIDATE BEFORE CLEANING
    return clean(tidy, frequency=frequency), issues

def find_file(folder, dataset, key):
    # Latest dated file (<dataset>_<key>_YYYY-MM-DD.csv), else the undated name

    folder = Path(folder)

    dated = sorted(folder.glob(f"{dataset}_{key}_????-??-??.csv"))
    if dated:
        return dated[-1]     # ISO dates sort correctly, so last = most recent
    plain = folder / f"{dataset}_{key}.csv"
    return plain if plain.exists() else None

def load_all(folder="data/raw", config_path="config.yaml", **validate_kwargs):
    # Load every file that config.yaml expects, named <dataset>_<key>.csv.

    # Example: HCIP_M.DE.000000.4D0.ANR.csv for Germany
    # Frequency and validation settings are taken from each indaictor's entry.
    # Returns (clean_df, issues_df) covering all countries and indicators.

    with open(config_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    
    frames, issue_tables, missing = [], [], []

    for indicator, spec in config["indicators"].items():
        key_template = spec["key"]
        settings = {
            "frequency": spec.get("frequency", "monthly"),
            "max_jump": spec.get("max_jump"),
            "value_range": tuple(spec["value_range"]) if "value_range" in spec else None
        }

        if "{country}" in key_template:
            countries = [c["code"] for c in config["countries"]]
        else:
            countries = ["U2"]

        for country in countries:
            key = key_template.format(country=country) 
            path = find_file(folder, spec["dataset"], key)
            if path is None:
                missing.append(f"{spec['dataset']}_{key}_<date>.csv")
                continue
            cleaned, issues = load_and_clean(path, country, indicator, **settings)
            frames.append(cleaned)
            issue_tables.append(issues)
    
    if missing:
        print("\nFiles not found in", folder)
        for name in missing:
            print("  ", name)

    if not frames:
        raise FileNotFoundError(f"No expected files found in {folder}.")
    
    return(
        pd.concat(frames, ignore_index=True),
        pd.concat(issue_tables, ignore_index=True)
    )


# ---------------------------------------------------------------------------------------- main
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Clean and validate raw data files.")
    parser.add_argument(
        "path", nargs="?", default=None,
        help="One .xlsx/.xls/.xlsm/.csv file. Leave out to load every file listed in config.yaml."
    )
    parser.add_argument("--country", help="Code for a single file e.g. U2, DE, FR")
    parser.add_argument("--indicator", default="hicp_inflation")
    parser.add_argument("--frequency", default="monthly", choices=list(PERIOD_CODE))
    parser.add_argument("--folder", default="data/raw", help="Folder used when no file is given")
    args = parser.parse_args()

    if args.path is None:
        cleaned, issues = load_all(args.folder)
    else:
        if not args.country:
            parser.error("--country is required when a single file is given.")
        cleaned, issues = load_and_clean(args.path, args.country, args.indicator, frequency=args.frequency)

    print(f"\nRows after cleaning: {len(cleaned)}")
    print(cleaned.head())
    print("\nLatest rows:")
    print(cleaned.tail())

    if issues.empty:
        print("\nValidation: no issues found")
    else:
        print(f"\nValidation: {len(issues)} issues found")
        print(issues.groupby("check").size().to_string())
        print("\nDetails:")
        print(issues.to_string(index=False))

    out_dir = Path("data/processed")
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.path is None:
        out_file = out_dir / f"all_series_{date.today().isoformat()}.csv"
    else:
        out_file = out_dir / f"{args.indicator}_{args.country}_{date.today().isoformat()}.csv"
    cleaned.to_csv(out_file, index=False)
    print(f"\nSaved cleaned data to {out_file}")