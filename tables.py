import html
import math

import pandas as pd

import analysis

## rows of the day and night table that are shown under Advanced
ADVANCED_ROWS = [
    "Systolic variation, SD (CV)", "Diastolic variation, SD (CV)", "Pulse variation, SD (CV)",
]

DISCLAIMER = (
    "Health information is for reference only and shouldn't be used as basis for diagnosis or treatment."
)

## every table has a plain description on the left, and one column per period or time of day


## text for one cell


def format_bp(values):
    return f"{values['systolic']:.0f}/{values['diastolic']:.0f}"


def format_share(count, total):
    if total == 0:
        return "n/a"
    return f"{count} of {total} ({count / total * 100:.0f}%)"


def format_spread(sd, cv):
    ## a single reading has no spread
    return "n/a" if pd.isna(sd) else f"±{sd:.0f} ({cv:.0f}%)"


def format_most_frequent(counts, format_group):
    if counts["high"].sum() == 0:
        return "None"
    top = analysis.get_most_frequent(counts)
    if top is None:
        return "Too few readings"
    return f"{format_group(top['group'])}: {format_share(top['high'], top['total'])}"


def format_extreme(readings, measure, find):
    reading = readings.loc[find(readings[measure])]
    return f"{format_bp(reading)} on {reading['time']:%b %d, %H:%M}"


def format_gap(gap):
    if gap is None:
        return "n/a"
    hours = gap["length"].total_seconds() / 3600
    length = f"{hours / 24:.1f} days" if hours >= 48 else f"{hours:.0f} hours"
    return f"{length}, from {gap['start']:%b %d, %H:%M}"


def shorten_time_of_day(name):
    ## "Morning (6:00-11:59)" becomes "Morning"
    return name.split(" (")[0]


def format_p(p):
    if pd.isna(p):
        return "n/a"
    if p < 0.00001:
        return "p < 0.00001"
    ## small values keep one digit that is not zero, like 0.004
    decimals = max(2, -math.floor(math.log10(p)))
    return f"p = {p:.{decimals}f}"


def format_change_range(low, high):
    """Describe a range of changes, like "1 lower to 8 higher" or "3 to 4 higher"."""
    low, high = round(low), round(high)
    if low == high == 0:
        return "no change"
    if low >= 0:
        return f"{low} to {high} mmHg higher"
    if high <= 0:
        return f"{-high} to {-low} mmHg lower"
    return f"{-low} mmHg lower to {high} mmHg higher"


def format_difference(first, second):
    """Combine the differences from both tests, like "about 4 mmHg higher"."""
    low, high = sorted([round(first), round(second)])
    if low == high and low != 0:
        return f"about {abs(low)} mmHg {'higher' if low > 0 else 'lower'}"
    return format_change_range(low, high)


def format_hours(hours):
    ## (5, 11) becomes "5:00-10:59"
    start, end = hours
    return f"{start}:00-{end - 1}:59"


def format_average_with_count(readings):
    if readings.empty:
        return "No readings"
    days = analysis.get_dates(readings).nunique()
    return f"{format_bp(analysis.get_averages(readings))}, from {len(readings)} reading(s) over {days} day(s)"


## one column of each table


def describe_recordings(readings, daily):
    days = len(daily)
    statuses = daily["status"].value_counts()
    counts = daily.loc[daily["count"] > 0, "count"]
    return {
        "Days with complete data": format_share(statuses.get("Complete", 0), days),
        "Days with incomplete data": format_share(statuses.get("Incomplete", 0), days),
        "Days with no readings": format_share(statuses.get("Missing", 0), days),
        "Readings on a typical day": f"{counts.median():.0f} (from {counts.min()} to {counts.max()})",
        "Longest gap between readings": format_gap(analysis.get_longest_gap(readings)),
        "Average BP, all readings": format_bp(analysis.get_averages(readings)),
        "Average BP, each day counted once": format_bp(analysis.get_day_weighted_averages(readings)),
    }


def describe_hypertension(readings):
    by_date = analysis.count_hypertension(readings, analysis.get_dates(readings))
    by_time = analysis.count_hypertension(readings, analysis.get_time_of_day(readings))
    return {
        "Hypertension readings": format_share(by_date["high"].sum(), len(readings)),
        "Days with hypertension readings": f"{(by_date['high'] > 0).sum()} of {len(by_date)}",
        "Most frequent date": format_most_frequent(by_date, "{:%b %d}".format),
        "Most frequent time of day": format_most_frequent(by_time, shorten_time_of_day),
    }


def describe_summary(readings):
    averages = analysis.get_averages(readings)
    pulse, pulse_pressure = readings["pulse"], readings["pulse_pressure"]
    return {
        "Average BP": f"{format_bp(averages)} ({averages['category']})",
        "Highest systolic": format_extreme(readings, "systolic", pd.Series.idxmax),
        "Lowest systolic": format_extreme(readings, "systolic", pd.Series.idxmin),
        "Highest diastolic": format_extreme(readings, "diastolic", pd.Series.idxmax),
        "Lowest diastolic": format_extreme(readings, "diastolic", pd.Series.idxmin),
        "Average pulse": f"{averages['pulse']} bpm (from {pulse.min():.0f} to {pulse.max():.0f})",
        "Average pulse pressure": (
            f"{pulse_pressure.mean():.0f} mmHg (from {pulse_pressure.min():.0f} to {pulse_pressure.max():.0f})"
        ),
    }


def describe_period(readings):
    averages = analysis.get_averages(readings)
    high_count = len(analysis.list_hypertension(readings))
    return {
        "Average BP": f"{format_bp(averages)} ({averages['category']})",
        "Average pulse": f"{averages['pulse']} bpm",
        "Hypertension readings": format_share(high_count, len(readings)),
        "Low readings": format_share(analysis.count_low(readings), len(readings)),
        "Days measured": str(analysis.get_dates(readings).nunique()),
    }


def describe_day_night_part(name, part, total):
    systolic_limit, diastolic_limit = analysis.REFERENCE_AVERAGES[name]
    count = part["count"]
    description = {
        "Readings": format_share(count, total),
        "Average BP": "n/a",
        "Reference for the average": f"Below {systolic_limit}/{diastolic_limit}",
        "Result": "n/a",
    }
    if count == 0:
        return description

    median, sd, cv = part["median"], part["sd"], part["cv"]
    systolic_high, diastolic_high = part["above_reference"]
    description.update({
        "Average BP": format_bp(part["averages"]),
        "Result": "🔴 High" if part["high"] else "🟢 Within reference",
        "Middle reading (median)": format_bp(median),
        "Systolic range": f"{part['min']['systolic']:.0f} to {part['max']['systolic']:.0f}",
        "Diastolic range": f"{part['min']['diastolic']:.0f} to {part['max']['diastolic']:.0f}",
        "Systolic variation, SD (CV)": format_spread(sd["systolic"], cv["systolic"]),
        "Diastolic variation, SD (CV)": format_spread(sd["diastolic"], cv["diastolic"]),
        "Systolic at or above reference": format_share(systolic_high, count),
        "Diastolic at or above reference": format_share(diastolic_high, count),
        "Average pulse": f"{part['averages']['pulse']} bpm",
        "Middle pulse (median)": f"{median['pulse']:.0f} bpm",
        "Pulse range": f"{part['min']['pulse']:.0f} to {part['max']['pulse']:.0f}",
        "Pulse variation, SD (CV)": format_spread(sd["pulse"], cv["pulse"]),
    })
    return description


def describe_for_doctor(readings, standard):
    """Return the rows of the doctor summary. Standard holds the readings for the standard home average."""
    total = len(readings)
    high_count = len(analysis.list_hypertension(readings))
    standard_average = "Too few morning and evening readings"
    if len(standard) >= analysis.MIN_STANDARD_READINGS:
        first, last = standard["time"].min(), standard["time"].max()
        standard_average = f"{format_average_with_count(standard)}, {first:%b %d} to {last:%b %d}"
    return {
        "Standard home average": standard_average,
        "Average, all readings": format_average_with_count(readings),
        f"Morning average ({format_hours(analysis.MORNING_HOURS)})": format_average_with_count(
            analysis.select_hours(readings, analysis.MORNING_HOURS)
        ),
        f"Evening average ({format_hours(analysis.EVENING_HOURS)})": format_average_with_count(
            analysis.select_hours(readings, analysis.EVENING_HOURS)
        ),
        f"At or above {analysis.HOME_SYSTOLIC}/{analysis.HOME_DIASTOLIC} (home cutoff)": format_share(
            analysis.count_above_home_cutoff(readings), total
        ),
        f"At or above {analysis.HYPERTENSION_SYSTOLIC}/{analysis.HYPERTENSION_DIASTOLIC}": format_share(
            high_count, total
        ),
        "Of those, only diastolic was high": format_share(analysis.count_diastolic_only(readings), high_count),
        "Average pulse": f"{analysis.get_averages(readings)['pulse']} bpm",
    }


## insights in sentences


def describe_diastolic(readings, label):
    """Return how many hypertension readings have only a high diastolic value."""
    high_count = len(analysis.list_hypertension(readings))
    if high_count == 0:
        return f"**{label}:** there are no hypertension readings."
    count = analysis.count_diastolic_only(readings)
    return (
        f"**{label}:** in {format_share(count, high_count)} hypertension readings, "
        "only the diastolic (bottom) value was high."
    )


def is_mostly_diastolic(readings):
    high_count = len(analysis.list_hypertension(readings))
    enough = high_count >= analysis.MIN_GROUP_READINGS
    return enough and analysis.count_diastolic_only(readings) > high_count / 2


def describe_morning_evening(morning, evening):
    """Return sentences comparing the morning and evening averages."""
    if min(len(morning), len(evening)) < analysis.MIN_READINGS:
        return (
            f"Comparing morning with evening needs at least {analysis.MIN_READINGS} readings in each. "
            f"This period has {len(morning)} in the morning and {len(evening)} in the evening."
        )
    morning_average, evening_average = analysis.get_averages(morning), analysis.get_averages(evening)
    return " ".join(
        analysis.describe_change(
            f"morning {measure}", morning_average[measure], evening_average[measure], "mmHg", "in the evening"
        )
        for measure in ["systolic", "diastolic"]
    )


## t-tests


def describe_verdict(measure, test, previous_label):
    """Return a plain verdict from the t-test on daily averages."""
    if pd.isna(test["p"]):
        return f"**{measure.capitalize()}:** this could not be tested, because the daily averages do not vary."
    ## rounded first, so the verdict matches the p-value shown
    p = round(test["p"], 2)
    direction = "higher" if test["difference"] > 0 else "lower"
    if p < analysis.CLEAR_P:
        verdict = f"probably a real change. It is {direction} than in {previous_label}"
    elif p < analysis.BORDERLINE_P:
        verdict = f"borderline. It may be {direction} than in {previous_label}, but the evidence is weak"
    else:
        verdict = "no clear change. The difference could be normal day-to-day variation"
    likely_range = format_change_range(test["low"], test["high"])
    return f"**{measure.capitalize()}:** {verdict}. The likely range is {likely_range}."


def make_t_test_table(tests):
    ## measure is "systolic" or "diastolic"
    ## test holds the results for every reading and for daily averages, like test["days"]["p"] = 0.12
    rows = {
        measure.capitalize(): {
            "Difference": format_difference(test["readings"]["difference"], test["days"]["difference"]),
            "t-test on every reading": format_p(test["readings"]["p"]),
            "t-test on daily averages": format_p(test["days"]["p"]),
        }
        for measure, test in tests.items()
    }
    return pd.DataFrame(rows).T


## whole tables


def make_table(describe, groups):
    """Return a table with one column per group, using one of the describe functions above."""
    ## label is the column title, like "December so far"
    ## readings is a DataFrame of the readings in that group
    return pd.DataFrame({label: describe(readings) for label, readings in groups.items()})


def make_recordings_table(readings, daily, label):
    return pd.DataFrame({label: describe_recordings(readings, daily)})


def make_morning_evening_table(morning, evening):
    ## one row for each time of day
    return pd.DataFrame({"Average BP": {
        f"Morning ({format_hours(analysis.MORNING_HOURS)})": format_average_with_count(morning),
        f"Evening ({format_hours(analysis.EVENING_HOURS)})": format_average_with_count(evening),
    }})


def make_numbers_table(readings, standard, label):
    return pd.DataFrame({label: describe_for_doctor(readings, standard)})


def make_doctor_page(table, dates, notes):
    """Return the doctor summary as a web page that prints on one sheet."""
    ## the notes are escaped, so typed symbols like < show as they are
    notes = html.escape(notes.strip()) or "None"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Blood pressure summary</title>
<style>
body {{ font-family: sans-serif; max-width: 700px; margin: 24px auto; padding: 0 16px; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 1px solid #cccccc; padding: 8px; text-align: left; }}
.notes {{ white-space: pre-wrap; }}
</style>
</head>
<body>
<h1>Blood pressure summary</h1>
<p>Home readings, {dates}. Blood pressure is in mmHg.</p>
{table.to_html(border=0)}
<h2>Notes</h2>
<p class="notes">{notes}</p>
<p><small>{describe_standard_average()} {DISCLAIMER}</small></p>
</body>
</html>"""


def describe_standard_average():
    return (
        f"The standard home average uses the first {analysis.STANDARD_READINGS_EACH_TIME} readings of each morning "
        f"and evening in the latest {analysis.STANDARD_DAYS} days, leaving out the first day."
    )


def make_day_night_table(report):
    total = report["All"]["count"]
    ## name is "All", "Daytime", or "Nighttime"
    ## part is a dictionary of results, or {"count": 0} if there are no readings
    columns = {name: describe_day_night_part(name, part, total) for name, part in report.items()}
    return pd.DataFrame(columns).reindex(list(columns["All"])).fillna("n/a")


def make_patterns_table(patterns):
    return pd.DataFrame({
        "Hypertension share": patterns["Hypertension"] + " over " + patterns["Days"].astype(str) + " days",
        "Rest of the time": patterns["Others"],
        "Result": patterns["Result"],
    }).rename_axis(None)


def make_incomplete_days_table(daily):
    gaps = daily[daily["status"] != "Complete"].sort_values("date", ascending=False)
    return pd.DataFrame({
        "Date": gaps["date"].dt.strftime("%b %d, %Y"),
        "Readings": gaps["count"],
        "No reading in": gaps["missing_times"],
    })
