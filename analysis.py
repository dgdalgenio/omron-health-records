from pathlib import Path

import pandas as pd
from scipy import stats

## blood pressure categories (mmHg), from the 2020 Philippine hypertension guidelines
HYPERTENSION_SYSTOLIC = 140
HYPERTENSION_DIASTOLIC = 90
ELEVATED_SYSTOLIC = 120
ELEVATED_DIASTOLIC = 80
CATEGORIES = ["Hypertension", "Elevated", "Normal"]

## the usual cutoff for the average of home readings (mmHg), equal to about 140/90 in a clinic
HOME_SYSTOLIC = 135
HOME_DIASTOLIC = 85

LOW_SYSTOLIC = 90
LOW_DIASTOLIC = 60

## averages should be below these (systolic, diastolic)
REFERENCE_AVERAGES = {
    "All": (130, 80), 
    "Daytime": (135, 85), 
    "Nighttime": (120, 70)
    }

## default nighttime hours, on a 24-hour clock
NIGHT_START = 22
NIGHT_END = 6

## hours for the morning and evening averages. The end hour is not included
MORNING_HOURS = (5, 11)
EVENING_HOURS = (18, 24)

## the standard home average uses the first readings of each morning and evening, over the latest days
STANDARD_DAYS = 7
STANDARD_READINGS_EACH_TIME = 2
MIN_STANDARD_READINGS = 12

## below this count, daytime and nighttime results are flagged as unreliable
MIN_READINGS = 10

## days or times with fewer readings than this are too small to rank by percent
MIN_GROUP_READINGS = 5

## a pattern needs this many days, and a difference this many times larger than chance variation
MIN_PATTERN_DAYS = 10
PATTERN_STRENGTH = 3

## a t-test needs this many days in each period, and is flagged as weak below the second number
MIN_TEST_DAYS = 5
WEAK_TEST_DAYS = 10

## p-values below these are called borderline and clear
BORDERLINE_P = 0.05
CLEAR_P = 0.01

TIMES_OF_DAY = ["Overnight (0:00-5:59)", "Morning (6:00-11:59)", "Afternoon (12:00-17:59)", "Evening (18:00-23:59)"]
## a day is complete when each of these has a reading. Overnight is left out, since people are usually asleep
EXPECTED_TIMES = TIMES_OF_DAY[1:]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

MEASURES = ["systolic", "diastolic", "pulse"]

COLUMN_NAMES = {
    "Measurement Date": "time",
    "SYS(mmHg)": "systolic",
    "DIA(mmHg)": "diastolic",
    "Pulse(bpm)": "pulse",
}
IRREGULAR_COLUMN = "Irregular heartbeat detected"


## loading


def find_default_file(folder="data"):
    files = list(Path(folder).glob("*.csv"))
    return max(files, key=lambda file: file.stat().st_mtime, default=None)


def load_readings(file):
    try:
        raw = pd.read_csv(file, encoding="utf-8-sig")
    except ValueError:
        raise ValueError("This file could not be read as a CSV.")

    missing = [column for column in COLUMN_NAMES if column not in raw.columns]
    if missing:
        raise ValueError(f"This file is missing these columns: {', '.join(missing)}")

    readings = raw[list(COLUMN_NAMES)].rename(columns=COLUMN_NAMES)
    readings["time"] = pd.to_datetime(readings["time"], format="%Y/%m/%d %H:%M", errors="coerce")
    for measure in MEASURES:
        readings[measure] = pd.to_numeric(readings[measure], errors="coerce")

    readings["pulse_pressure"] = readings["systolic"] - readings["diastolic"]
    readings["irregular"] = raw[IRREGULAR_COLUMN].eq("Detected") if IRREGULAR_COLUMN in raw else False

    readings = readings.dropna().sort_values("time", ignore_index=True)
    if readings.empty:
        raise ValueError("This file has no valid readings.")

    readings["category"] = [
        classify(systolic, diastolic)
        ## systolic and diastolic are the two values of one reading, like 120 and 80
        for systolic, diastolic in zip(readings["systolic"], readings["diastolic"])
    ]
    return readings


## categories


def classify(systolic, diastolic):
    if systolic >= HYPERTENSION_SYSTOLIC or diastolic >= HYPERTENSION_DIASTOLIC:
        return "Hypertension"
    if systolic >= ELEVATED_SYSTOLIC or diastolic >= ELEVATED_DIASTOLIC:
        return "Elevated"
    return "Normal"


def count_categories(readings):
    counts = readings["category"].value_counts().reindex(CATEGORIES, fill_value=0)
    return pd.DataFrame({
        "category": CATEGORIES,
        "count": counts.values,
        "percent": (counts / len(readings) * 100).values,
    })


def count_low(readings):
    low_systolic = readings["systolic"] <= LOW_SYSTOLIC
    low_diastolic = (readings["diastolic"] <= LOW_DIASTOLIC) & (readings["systolic"] < HYPERTENSION_SYSTOLIC)
    return int((low_systolic | low_diastolic).sum())


def count_hypertension(readings, groups):
    """Count hypertension and total readings in each group, such as each date."""
    is_high = readings["category"] == "Hypertension"
    counts = is_high.groupby(groups.rename("group")).agg(["sum", "size"]).reset_index()
    counts.columns = ["group", "high", "total"]
    counts["percent"] = counts["high"] / counts["total"] * 100
    ## high and total are the counts for one group, like 5 and 14
    counts["label"] = [f"{high} of {total}" for high, total in zip(counts["high"], counts["total"])]
    counts["enough"] = counts["total"] >= MIN_GROUP_READINGS
    return counts


def get_most_frequent(counts):
    """Return the group with the highest percent, or None when no group has enough readings."""
    ranked = counts[counts["enough"] & (counts["high"] > 0)].sort_values(["percent", "total"])
    return None if ranked.empty else ranked.iloc[-1]


def get_dates(readings):
    return readings["time"].dt.normalize()


def list_hypertension(readings):
    """Return the hypertension readings, newest first."""
    high = readings[readings["category"] == "Hypertension"].sort_values("time", ascending=False)
    by_date = count_hypertension(readings, get_dates(readings)).set_index("group")
    return pd.DataFrame({
        "Time": high["time"],
        "BP": [f"{systolic:.0f}/{diastolic:.0f}" for systolic, diastolic in zip(high["systolic"], high["diastolic"])],
        "That day": get_dates(high).map(by_date["label"]),
        "Pulse": high["pulse"],
    })


## periods


def select_dates(readings, start, end):
    dates = readings["time"].dt.normalize()
    return readings[(dates >= start) & (dates <= end)]


def get_period_start(readings, period, end):
    if period == "Day":
        return end
    if period == "Week":
        return end - pd.Timedelta(days=6)
    if period == "Month":
        return end.replace(day=1)
    return readings["time"].min().normalize()


def split_periods(readings, period, end_date):
    """Return the readings for the chosen period and for the one before it."""
    end = pd.Timestamp(end_date)
    start = get_period_start(readings, period, end)
    ## all time has no period before it
    previous_starts = {
        "Day": start - pd.Timedelta(days=1),
        "Week": start - pd.Timedelta(days=7),
        "Month": start - pd.DateOffset(months=1),
        "All time": start,
    }
    previous_end = start - pd.Timedelta(days=1)
    return select_dates(readings, start, end), select_dates(readings, previous_starts[period], previous_end)


def label_periods(period, end_date):
    """Return short names for the chosen period and the one before it."""
    end = pd.Timestamp(end_date)
    if period == "Day":
        return f"{end:%b %d}", f"{end - pd.Timedelta(days=1):%b %d}"
    if period == "Week":
        ## days holds how far back each date is from the end date
        days = [end - pd.Timedelta(days=number) for number in (6, 0, 13, 7)]
        return f"{days[0]:%b %d} to {days[1]:%b %d}", f"{days[2]:%b %d} to {days[3]:%b %d}"
    if period == "Month":
        so_far = "" if end.is_month_end else " so far"
        return f"{end:%B}{so_far}", f"{end - pd.DateOffset(months=1):%B}"
    return "All time", None


def get_trend(readings, period):
    """Return single readings for a day, or daily averages for longer periods."""
    trend = readings[["time", "systolic", "diastolic"]]
    if period != "Day":
        trend = trend.groupby(trend["time"].dt.normalize())[["systolic", "diastolic"]].mean().round().reset_index()
    return trend


## recordings


def get_daily_recordings(readings, period, end_date):
    """Return the reading count and status of every day in the period, including days with none."""
    end = pd.Timestamp(end_date)
    ## days before the first reading in the file are not counted as missing
    start = max(get_period_start(readings, period, end), readings["time"].min().normalize())
    dates = pd.date_range(start, end)

    counts = pd.crosstab(get_dates(readings), get_time_of_day(readings))
    counts = counts.reindex(index=dates, columns=TIMES_OF_DAY, fill_value=0)
    ## row holds one day's counts, like row["Morning (6:00-11:59)"] = 4
    missing_times = [
        ", ".join(time.split(" (")[0].lower() for time in EXPECTED_TIMES if row[time] == 0)
        for _, row in counts.iterrows()
    ]
    daily = pd.DataFrame({"date": dates, "count": counts.sum(axis=1).values, "missing_times": missing_times})
    daily["status"] = "Complete"
    daily.loc[daily["missing_times"] != "", "status"] = "Incomplete"
    daily.loc[daily["count"] == 0, "status"] = "Missing"
    return daily


def get_longest_gap(readings):
    """Return the longest time between two readings, or None when there is only one reading."""
    if len(readings) < 2:
        return None
    gaps = readings["time"].diff()
    position = gaps.argmax()
    return {"length": gaps.iloc[position], "start": readings["time"].iloc[position - 1]}


def get_day_weighted_averages(readings):
    """Return averages where each day counts once, however many readings it has."""
    return get_averages(get_daily_averages(readings))


def get_busiest_days_share(readings):
    """Return the percent of readings that come from the busiest quarter of days, and how many days that is."""
    counts = get_dates(readings).value_counts()
    days = max(1, round(len(counts) / 4))
    return days, counts.head(days).sum() / len(readings) * 100


## summaries


def get_averages(readings):
    ## averages are rounded first, so the category and differences match the numbers shown
    averages = {measure: round(readings[measure].mean()) for measure in MEASURES}
    averages["category"] = classify(averages["systolic"], averages["diastolic"])
    return averages


def get_highest(readings):
    return readings.sort_values(["systolic", "diastolic"]).iloc[-1]


def describe_change(name, current, previous, unit, previous_label):
    difference = current - previous
    if difference == 0:
        return f"Your average {name} is the same as {previous_label}, at {current} {unit}."
    direction = "higher" if difference > 0 else "lower"
    return f"Your average {name} is {abs(difference)} {unit} {direction} than {previous_label}."


## morning and evening


def select_hours(readings, hours):
    start, end = hours
    return readings[(readings["time"].dt.hour >= start) & (readings["time"].dt.hour < end)]


def get_standard_readings(readings, end_date):
    """Return the first two readings of each morning and evening in the latest 7 days, without the first day."""
    end = pd.Timestamp(end_date)
    ## the first of the 7 days is left out, as is usual for home monitoring
    start = end - pd.Timedelta(days=STANDARD_DAYS - 2)
    latest = select_dates(readings, start, end)
    parts = [select_hours(latest, hours) for hours in (MORNING_HOURS, EVENING_HOURS)]
    return pd.concat([part.groupby(get_dates(part)).head(STANDARD_READINGS_EACH_TIME) for part in parts])


def count_above_home_cutoff(readings):
    return int(((readings["systolic"] >= HOME_SYSTOLIC) | (readings["diastolic"] >= HOME_DIASTOLIC)).sum())


## t-tests


def get_daily_averages(readings):
    return readings.groupby(get_dates(readings))[MEASURES].mean()


def get_fewest_days(current, previous):
    return min(get_dates(current).nunique(), get_dates(previous).nunique())


def compare_with_t_test(current, previous):
    """Run Welch's t-test, which allows for periods of different length and variation."""
    test = stats.ttest_ind(current, previous, equal_var=False)
    likely_range = test.confidence_interval(0.95)
    return {
        "difference": current.mean() - previous.mean(),
        "p": test.pvalue,
        "low": likely_range.low,
        "high": likely_range.high,
    }


def get_t_tests(current, previous):
    """Test every reading, and then daily averages, for systolic and diastolic."""
    current_days, previous_days = get_daily_averages(current), get_daily_averages(previous)
    return {
        measure: {
            "readings": compare_with_t_test(current[measure], previous[measure]),
            "days": compare_with_t_test(current_days[measure], previous_days[measure]),
        }
        for measure in ["systolic", "diastolic"]
    }


## day and night


def is_night(readings, night_start, night_end):
    hours = readings["time"].dt.hour
    if night_start < night_end:
        return (hours >= night_start) & (hours < night_end)
    ## the night crosses midnight
    return (hours >= night_start) | (hours < night_end)


def is_above_reference(systolic, diastolic, part):
    systolic_limit, diastolic_limit = REFERENCE_AVERAGES[part]
    return systolic >= systolic_limit or diastolic >= diastolic_limit


def count_above_reference(day, night):
    """Count the readings at or above the reference for their time of day, as [systolic, diastolic]."""
    counts = []
    ## position is 0 for systolic and 1 for diastolic, matching the order in REFERENCE_AVERAGES
    ## measure is the column name, "systolic" or "diastolic"
    for position, measure in enumerate(["systolic", "diastolic"]):
        high_day = (day[measure] >= REFERENCE_AVERAGES["Daytime"][position]).sum()
        high_night = (night[measure] >= REFERENCE_AVERAGES["Nighttime"][position]).sum()
        counts.append(high_day + high_night)
    return counts


def format_percent(value):
    return "n/a" if pd.isna(value) else f"{value:.0f}%"


def get_day_night_report(readings, night_start, night_end):
    """Return the results for all, daytime, and nighttime readings."""
    night_rows = is_night(readings, night_start, night_end)
    day, night = readings[~night_rows], readings[night_rows]
    no_readings = readings.iloc[0:0]

    parts = {
        "All": (readings, day, night),
        "Daytime": (day, day, no_readings),
        "Nighttime": (night, no_readings, night),
    }
    report = {}
    ## name is "All", "Daytime", or "Nighttime"
    ## part is a DataFrame of the readings in that group
    ## part_day and part_night are the daytime and nighttime rows of part, and one can be empty
    for name, (part, part_day, part_night) in parts.items():
        if part.empty:
            report[name] = {"count": 0}
            continue
        averages = get_averages(part)
        values = part[MEASURES]
        report[name] = {
            "count": len(part),
            "averages": averages,
            "high": is_above_reference(averages["systolic"], averages["diastolic"], name),
            "median": values.median(),
            "min": values.min(),
            "max": values.max(),
            "sd": values.std(),
            "cv": values.std() / values.mean() * 100,
            "above_reference": count_above_reference(part_day, part_night),
        }
    return report


def get_dipping(readings, night_start, night_end):
    """Return the nighttime drop in percent, or None when there are too few readings."""
    night_rows = is_night(readings, night_start, night_end)
    day, night = readings[~night_rows], readings[night_rows]
    if min(len(day), len(night)) < MIN_READINGS:
        return None
    return {
        measure: (1 - night[measure].mean() / day[measure].mean()) * 100
        for measure in ["systolic", "diastolic"]
    }


def describe_dipping(measure, percent):
    if percent < 0:
        pattern = "no drop"
    elif percent < 10:
        pattern = "non-dipper"
    elif percent <= 20:
        pattern = "dipper"
    else:
        pattern = "extreme dipper"
    direction = "higher" if percent < 0 else "lower"
    return f"Your average {measure} is {abs(percent):.0f}% {direction} at night than in the day ({pattern})."


## patterns


def get_time_of_day(readings):
    return readings["time"].dt.hour.floordiv(6).map(dict(enumerate(TIMES_OF_DAY)))


def get_weekday(readings):
    return readings["time"].dt.day_name()


def get_daily_shares(readings):
    """Return the percent of hypertension readings on each day."""
    is_high = readings["category"] == "Hypertension"
    return is_high.groupby(readings["time"].dt.normalize()).mean() * 100


def compare_shares(shares, other_shares):
    """Return whether one group of days is clearly higher or lower than the others."""
    if min(len(shares), len(other_shares)) < MIN_PATTERN_DAYS:
        return "Too few days"
    difference = shares.mean() - other_shares.mean()
    chance_variation = (shares.var() / len(shares) + other_shares.var() / len(other_shares)) ** 0.5
    if abs(difference) <= PATTERN_STRENGTH * chance_variation:
        return "No clear pattern"
    return "Higher" if difference > 0 else "Lower"


def find_patterns(readings, groups, names):
    """Compare hypertension in each group, such as each weekday, with all the other groups."""
    rows = []
    for name in names:
        in_group = groups == name
        if not in_group.any():
            continue
        ## each day counts once, so many readings in a row on one day do not dominate
        shares = get_daily_shares(readings[in_group])
        other_shares = get_daily_shares(readings[~in_group])
        rows.append({
            "Group": name,
            "Days": len(shares),
            "Hypertension": format_percent(shares.mean()),
            "Others": format_percent(other_shares.mean()),
            "Result": compare_shares(shares, other_shares),
        })
    return pd.DataFrame(rows).set_index("Group")


def describe_patterns(patterns, kind):
    found = patterns[patterns["Result"].isin(["Higher", "Lower"])]
    if not found.empty:
        ## name is the group, like "Evening (18:00-23:59)"
        ## row holds that group's columns, like row["Hypertension"] = "12%"
        return [
            f"**{name}:** hypertension readings are {'more' if row['Result'] == 'Higher' else 'less'} common than at other times, "
            f"at {row['Hypertension']} of readings on an average day compared with {row['Others']}."
            for name, row in found.iterrows()
        ]
    if (patterns["Result"] == "Too few days").all():
        return [f"There are not enough days yet to look for a pattern by {kind}."]
    return [f"There is no clear pattern by {kind}."]


def get_peak_date(readings):
    """Return the date with the most hypertension readings, or None when there are none."""
    is_high = readings["category"] == "Hypertension"
    if not is_high.any():
        return None
    counts = is_high.groupby(readings["time"].dt.normalize()).agg(["sum", "size"])
    date = counts["sum"].idxmax()
    return {"date": date, "high": counts.loc[date, "sum"], "total": counts.loc[date, "size"]}


def count_diastolic_only(readings):
    """Count hypertension readings where only the diastolic value is high."""
    high_diastolic = readings["diastolic"] >= HYPERTENSION_DIASTOLIC
    return int((high_diastolic & (readings["systolic"] < HYPERTENSION_SYSTOLIC)).sum())
