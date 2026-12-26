import streamlit as st

import analysis
import charts
import tables

CATEGORY_ICONS = {"Hypertension": "🔴", "Elevated": "🟡", "Normal": "🟢"}

PREVIOUS_LABELS = {"Day": "the day before", "Week": "the 7 days before", "Month": "the month before"}
HOURS = list(range(24))


def format_hour(hour):
    return f"{hour:02d}:00"


def format_dates(readings):
    first, last = readings["time"].min(), readings["time"].max()
    if first.date() == last.date():
        return f"{first:%b %d, %Y}"
    if first.year != last.year:
        return f"{first:%b %d, %Y} to {last:%b %d, %Y}"
    return f"{first:%b %d} to {last:%b %d, %Y}"


def show_chart(figure):
    st.plotly_chart(figure, config={"displayModeBar": False})


## page sections


def choose_data():
    default_file = analysis.find_default_file()
    with st.expander("Upload new data", expanded=default_file is None):
        uploaded_file = st.file_uploader("Omron CSV export", type="csv")
        st.caption("Your file is used for this session only and is not saved by the app.")

    file = uploaded_file or default_file
    if file is None:
        st.info("Upload your Omron CSV export to see your insights.")
        st.stop()

    try:
        return analysis.load_readings(file)
    except ValueError as error:
        st.error(str(error))
        st.stop()


def choose_period(readings):
    period = st.segmented_control("Period", ["Day", "Week", "Month", "All time"], default="Month", required=True)
    first_date, last_date = readings["time"].min().date(), readings["time"].max().date()
    end_date = st.date_input("Up to", value=last_date, min_value=first_date, max_value=last_date)
    return period, end_date


def show_recordings(readings, current, period, end_date):
    daily = analysis.get_daily_recordings(readings, period, end_date)
    missing = daily[daily["status"] == "Missing"]
    incomplete = daily[daily["status"] == "Incomplete"]
    label, _ = analysis.label_periods(period, end_date)

    st.subheader("About your recordings")
    if missing.empty and incomplete.empty:
        st.success("Your recordings are complete. Every day has a morning, afternoon, and evening reading.")
    else:
        st.warning(
            f"**{len(missing)} missing and {len(incomplete)} incomplete day(s)** out of {len(daily)}. "
            "A day is incomplete when it has no reading in the morning, afternoon, or evening."
        )

    if len(daily) > 1:
        show_chart(charts.draw_recordings(daily))
    st.table(tables.make_recordings_table(current, daily, label))
    if len(daily) > 1:
        busiest_days, busiest_share = analysis.get_busiest_days_share(current)
        st.write(
            f"Your readings are not evenly spread: the busiest {busiest_days} day(s) hold {busiest_share:.0f}% of them, "
            "so those days count more in your averages. Counting each day once instead gives "
            f"{tables.format_bp(analysis.get_day_weighted_averages(current))} mmHg, "
            f"compared with {tables.format_bp(analysis.get_averages(current))} mmHg."
        )

    with st.expander("See missing and incomplete days"):
        st.dataframe(tables.make_incomplete_days_table(daily), hide_index=True)


def show_overview(current, period, columns):
    averages = analysis.get_averages(current)
    category = averages["category"]

    st.subheader(f"Overview: your average is {tables.format_bp(averages)} mmHg")
    st.write(f"{CATEGORY_ICONS[category]} **{category}**, from {len(current)} readings, {format_dates(current)}")

    show_diastolic(columns)
    show_morning_evening(current)

    with st.container(horizontal=True):
        st.metric("Average pulse", f"{averages['pulse']} bpm", border=True)
        st.metric("Low readings", analysis.count_low(current), border=True)
        st.metric("Irregular heartbeat", int(current["irregular"].sum()), border=True)

    st.markdown("**Trend**")
    show_chart(charts.draw_trend(analysis.get_trend(current, period), period))
    values_shown = "Each point is one reading." if period == "Day" else "Each point is a daily average."
    st.caption(
        f"{values_shown} The gray lines mark where hypertension starts: "
        f"{analysis.HYPERTENSION_SYSTOLIC} systolic and {analysis.HYPERTENSION_DIASTOLIC} diastolic. "
        "They do not apply to heart rate, the dotted line in bpm. Tap a name above the chart to hide or show its line."
    )

    st.markdown("**Readings by category**")
    show_chart(charts.draw_categories(analysis.count_categories(current)))

    st.markdown("**Summary**")
    st.table(tables.make_table(tables.describe_summary, columns))
    st.caption("Blood pressure is in mmHg. Pulse pressure is systolic minus diastolic.")


def show_diastolic(columns):
    ## label is the column title, like "December so far"
    ## readings is a DataFrame of the readings in that group
    sentences = [tables.describe_diastolic(readings, label) for label, readings in columns.items()]
    if any(tables.is_mostly_diastolic(readings) for readings in columns.values()):
        sentences.insert(0, "**Your high readings are mostly diastolic.**")
    st.info("\n\n".join(sentences))


def show_morning_evening(current):
    morning = analysis.select_hours(current, analysis.MORNING_HOURS)
    evening = analysis.select_hours(current, analysis.EVENING_HOURS)
    st.markdown("**Morning against evening**")
    st.write(tables.describe_morning_evening(morning, evening))
    st.table(tables.make_morning_evening_table(morning, evening))


def show_hypertension(current, columns):
    high_readings = analysis.list_hypertension(current)
    st.subheader(f"{len(high_readings)} hypertension reading(s)")
    if high_readings.empty:
        st.write("There are no hypertension readings in this period.")
        return

    st.table(tables.make_table(tables.describe_hypertension, columns))
    show_hypertension_times(current)

    with st.expander(f"See all hypertension readings ({len(high_readings)})"):
        time_column = st.column_config.DatetimeColumn(format="MMM DD, YYYY HH:mm")
        st.dataframe(high_readings, hide_index=True, column_config={"Time": time_column})
        st.caption("That day is how many of the day's readings were hypertension.")


def show_hypertension_times(current):
    by_date = analysis.count_hypertension(current, analysis.get_dates(current))
    by_time = analysis.count_hypertension(current, analysis.get_time_of_day(current))

    if len(by_date) > 1:
        st.markdown("**How often, by date**")
        show_chart(charts.draw_hypertension_dates(by_date))
        st.caption(
            "Tap a bar for the counts. "
            "A gap means no hypertension readings, or no readings at all, that day."
        )
    st.markdown("**How often, by time of day**")
    show_chart(charts.draw_hypertension_times(by_time))
    st.caption(
        f"Faded bars have fewer than {analysis.MIN_GROUP_READINGS} readings, so their percent says little. "
        "These describe this period only. See Hypertension patterns below for what holds up over time."
    )


def show_highlights(readings, current):
    latest_date = current["time"].max().date()
    latest_day, _ = analysis.split_periods(readings, "Day", latest_date)
    latest_week, _ = analysis.split_periods(readings, "Week", latest_date)
    highest = analysis.get_highest(latest_day)

    st.subheader("Highlights")
    st.write(
        f"On {latest_date:%b %d}, you took {len(latest_day)} reading(s). "
        f"The highest was **{tables.format_bp(highest)} mmHg** ({highest['category']}) at {highest['time']:%H:%M}."
    )
    st.write(
        f"Your average over the 7 days up to then was **{tables.format_bp(analysis.get_averages(latest_week))} mmHg**. "
        f"That day's average was **{tables.format_bp(analysis.get_averages(latest_day))} mmHg**."
    )


def show_comparison(current, previous, period, end_date):
    if period == "All time":
        st.info("All time has no earlier period to compare with. Choose Day, Week, or Month.")
        return

    label, previous_label = analysis.label_periods(period, end_date)
    st.subheader(f"Compared with {PREVIOUS_LABELS[period]}")
    if previous.empty:
        st.info(f"There are no readings from {PREVIOUS_LABELS[period]} to compare with.")
        return

    now, before = analysis.get_averages(current), analysis.get_averages(previous)
    for measure, unit in [("systolic", "mmHg"), ("diastolic", "mmHg"), ("pulse", "bpm")]:
        st.write(analysis.describe_change(measure, now[measure], before[measure], unit, PREVIOUS_LABELS[period]))

    st.table(tables.make_table(tables.describe_period, {previous_label: previous, label: current}))
    st.caption(f"Readings run from {format_dates(previous)}, and from {format_dates(current)}.")

    if period != "Day":
        show_t_tests(current, previous, previous_label)


def show_t_tests(current, previous, previous_label):
    st.subheader("Is the change real?")
    fewest_days = analysis.get_fewest_days(current, previous)
    if fewest_days < analysis.MIN_TEST_DAYS:
        st.info(f"This needs at least {analysis.MIN_TEST_DAYS} days with readings in both periods.")
        return

    tests = analysis.get_t_tests(current, previous)
    ## measure is "systolic" or "diastolic"
    ## test holds the results for every reading and for daily averages, like test["days"]["p"] = 0.12
    for measure, test in tests.items():
        st.write(tables.describe_verdict(measure, test["days"], previous_label))
    if fewest_days < analysis.WEAK_TEST_DAYS:
        st.warning(f"One of the periods has only {fewest_days} days, so a real change could easily be missed.")

    with st.expander("Advanced: p-values"):
        show_p_values(tests)


def show_p_values(tests):
    st.table(tables.make_t_test_table(tests))
    st.caption(
        "**How to read the p-values** (Welch's t-test)\n"
        "- **What p means:** how often a difference at least this big would appear by chance "
        "if your blood pressure had not really changed. For example, p = 0.12 means about 12 times in 100. "
        "It is not the chance that the change is real.\n"
        f"- **Smaller means stronger evidence.** Here, below {analysis.CLEAR_P} is called probably real, "
        f"below {analysis.BORDERLINE_P} is borderline, and anything else is no clear change.\n"
        "- **Trust the daily averages column.** The verdicts use it. Readings taken on the same day are alike, "
        "so testing every reading makes the evidence look much stronger than it is.\n"
        "- **Be careful with borderline results.** Neighboring days are also alike, "
        "so even the daily p-values are somewhat too small.\n"
        "- **What p cannot tell you:** why your blood pressure changed, or whether the change matters for your health. "
        "Measuring at different times of day can also cause a difference."
    )


def choose_night_hours():
    with st.expander("Change nighttime hours"):
        night_start = st.selectbox("Night starts", HOURS, index=analysis.NIGHT_START, format_func=format_hour)
        night_end = st.selectbox("Night ends", HOURS, index=analysis.NIGHT_END, format_func=format_hour)
    return night_start, night_end


def show_day_night(current):
    st.subheader("Day and night")
    night_start, night_end = choose_night_hours()
    if night_start == night_end:
        st.warning("Choose different start and end hours for nighttime.")
        return
    st.caption(f"Nighttime is {format_hour(night_start)} to {format_hour(night_end)}.")

    show_dipping(analysis.get_dipping(current, night_start, night_end))

    report = analysis.get_day_night_report(current, night_start, night_end)
    for name in ["Daytime", "Nighttime"]:
        if report[name]["count"] < analysis.MIN_READINGS:
            st.warning(f"{name} has only {report[name]['count']} reading(s), too few for a reliable result.")

    table = tables.make_day_night_table(report)
    st.table(table.drop(index=tables.ADVANCED_ROWS))
    st.caption("The references are meant for 24-hour monitors, so treat them as a rough guide.")
    with st.expander("Advanced: how much your readings vary"):
        st.table(table.loc[tables.ADVANCED_ROWS])
        st.caption("SD and CV show how much your readings vary. A smaller number means steadier readings.")


def show_dipping(dipping):
    if dipping is None:
        st.info(
            f"The nighttime drop needs at least {analysis.MIN_READINGS} daytime "
            f"and {analysis.MIN_READINGS} nighttime readings."
        )
        return
    ## measure is "systolic" or "diastolic"
    ## percent is the nighttime drop, like 12.5, and is negative when the average rises at night
    for measure, percent in dipping.items():
        st.write(analysis.describe_dipping(measure, percent))
    st.caption("A drop of 10 to 20% at night is typical (dipper).")


def show_patterns(readings):
    st.subheader("Hypertension patterns")
    st.caption(f"Based on all {len(readings)} readings in your data, {format_dates(readings)}.")

    peak = analysis.get_peak_date(readings)
    if peak is None:
        st.write("There are no hypertension readings in your data.")
        return

    st.write(
        f"**{peak['date']:%A, %b %d}** had the most hypertension readings: "
        f"{peak['high']} of the {peak['total']} taken that day."
    )

    by_time = analysis.find_patterns(readings, analysis.get_time_of_day(readings), analysis.TIMES_OF_DAY)
    by_weekday = analysis.find_patterns(readings, analysis.get_weekday(readings), analysis.WEEKDAYS)
    for sentence in analysis.describe_patterns(by_time, "time of day"):
        st.write(sentence)
    for sentence in analysis.describe_patterns(by_weekday, "weekday"):
        st.write(sentence)

    with st.expander("See the numbers"):
        st.table(tables.make_patterns_table(by_time))
        st.table(tables.make_patterns_table(by_weekday))
        st.caption(
            "Hypertension share is the percent of a day's readings that are hypertension, averaged over the days. "
            f"A pattern is reported only with at least {analysis.MIN_PATTERN_DAYS} days of readings "
            "and a difference much larger than the usual day-to-day variation. "
            "It shows when high readings happen, not why."
        )


def show_numbers_summary(current, readings, end_date, label):
    st.subheader("Summary of numbers")
    standard = analysis.get_standard_readings(readings, end_date)
    table = tables.make_numbers_table(current, standard, label)
    st.table(table)
    st.caption(
        f"{tables.describe_standard_average()} The other rows cover the period chosen above. "
        f"{analysis.HOME_SYSTOLIC}/{analysis.HOME_DIASTOLIC} is the usual cutoff for an average of home readings."
    )


## page


st.set_page_config(page_title="Blood pressure insights", page_icon="🩺")
st.title("Blood pressure insights")

readings = choose_data()
period, end_date = choose_period(readings)
current, previous = analysis.split_periods(readings, period, end_date)

if current.empty:
    st.info("There are no readings for this period. Choose another date.")
else:
    all_time, _ = analysis.split_periods(readings, "All time", end_date)
    label, _ = analysis.label_periods(period, end_date)
    ## the columns of the summary tables. For all time, both names are the same, so there is one column
    columns = {"All time": all_time, label: current}

    recordings_tab, overview_tab, hypertension_tab, compare_tab, day_night_tab, doctor_tab = st.tabs(
        ["Recordings", "Overview", "Hypertension", "Compare", "Day and night", "Summary of numbers"]
    )
    with recordings_tab:
        show_recordings(readings, current, period, end_date)
    with overview_tab:
        show_overview(current, period, columns)
        show_highlights(readings, current)
    with hypertension_tab:
        show_hypertension(current, columns)
        show_patterns(readings)
    with compare_tab:
        show_comparison(current, previous, period, end_date)
    with day_night_tab:
        show_day_night(current)
    with doctor_tab:
        show_numbers_summary(current, readings, end_date, label)

st.divider()
# st.caption(tables.DISCLAIMER)
st.caption(
    "Categories follow the 2020 Clinical Practice Guidelines for the Management of Hypertension in the Philippines."
)
