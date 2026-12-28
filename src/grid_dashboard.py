"""Streamlit pages for grid operations, backtests and observed demand."""
from datetime import datetime
import logging
import sqlite3

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from .grid_config import live_configuration, storage_mode
from .grid_data import HOUR, LABELS, ROOT, TARGETS, TIME, WEATHER, WEATHER_LIMITS, load_hourly
from .grid_explain import GROUP_COLUMNS, explain
from .grid_forecast import default_historical_origin, forecast, latest_hour, load_bundle, simulate_weather
from .grid_reliability import error_metrics, monitoring_summary
from .grid_provider import VerifiedCsvProvider
from .grid_intelligence import apply_demand_scenario, assess
from .grid_ingest import parse_demand_csv
from .grid_registry import CHALLENGER, RELEASES
from .grid_session import dashboard_store
from .grid_storage import GridStore
from .scenarios import PRESETS

REPORTS = ROOT / "reports"
LOG = logging.getLogger(__name__)
MODES = {"Historical simulation": "historical", "Live demand forecasting": "live",
         "Estimated demand forecasting": "estimated"}
WEATHER_LABELS = dict(zip(WEATHER, ("Temperature (°C)", "Dew point (°C)", "Humidity (%)",
                                   "Wind direction (°)", "Wind speed (km/h)", "Pressure (hPa)")))


@st.cache_data(show_spinner=False)
def archive_data() -> pd.DataFrame:
    return load_hourly()


@st.cache_resource(show_spinner=False)
def bundle_data() -> dict:
    return load_bundle()


@st.cache_data(show_spinner=False)
def report(name: str) -> pd.DataFrame:
    return pd.read_csv(REPORTS / name)


def existing_store() -> GridStore | None:
    return dashboard_store(st.session_state)


def csv_export(label: str, frame: pd.DataFrame, filename: str, *, index: bool = False) -> None:
    st.download_button(label, frame.to_csv(index=index).encode(), filename, "text/csv")


def select_target(key: str) -> str:
    return st.selectbox("Demand series", TARGETS, index=3, format_func=LABELS.__getitem__, key=key)


def display_stamp(stamp, timezone=None) -> str:
    if stamp is None or pd.isna(stamp):
        return "Unavailable"
    value = pd.Timestamp(stamp)
    if value.tzinfo and timezone and timezone != "archive clock":
        value = value.tz_convert(timezone)
    return value.strftime("%d %b %Y · %H:%M %Z").strip()


def value_text(value: float) -> str:
    return f"{value:,.0f}" if np.isfinite(value) else "Unavailable"


def demand_chart(frame: pd.DataFrame, level: int, clock: str) -> alt.LayerChart:
    """Align forecast, actual, uncertainty and peak on a shared timestamp axis."""
    visible = frame.reset_index(names=TIME)
    if visible[TIME].dt.tz is not None:
        visible[TIME] = visible[TIME].dt.tz_convert(clock).dt.tz_localize(None)
    axis = alt.X(f"{TIME}:T", title=f"Hour ending · {clock}", axis=alt.Axis(
        format="%d %b %H:%M", tickCount=6, labelOverlap="greedy", labelFlush=True
    ))
    base = alt.Chart(visible).encode(x=axis)
    bands = base.mark_area(color="#48c7e9", opacity=.20).encode(
        y=alt.Y("Lower:Q", title="Demand (source units)", scale=alt.Scale(zero=False)), y2="Upper:Q",
        tooltip=[f"{TIME}:T", alt.Tooltip("Lower:Q", title=f"{level}% lower", format=",.1f"),
                 alt.Tooltip("Upper:Q", title=f"{level}% upper", format=",.1f")],
    ).transform_filter("isValid(datum.Lower) && isValid(datum.Upper)")
    lines = base.transform_fold(["Forecast", "Actual"], as_=["Series", "Demand"]).mark_line(
        strokeWidth=2.4, point=alt.OverlayMarkDef(size=14)
    ).encode(
        y=alt.Y("Demand:Q", title="Demand (source units)", scale=alt.Scale(zero=False)),
        color=alt.Color("Series:N", scale=alt.Scale(domain=["Forecast", "Actual"], range=["#52d5e8", "#f1ba78"]),
                        legend=alt.Legend(orient="top", title=None)),
        tooltip=[alt.Tooltip(f"{TIME}:T", format="%d %b %H:%M"), "Series:N",
                 alt.Tooltip("Demand:Q", format=",.1f")],
    )
    peak = base.transform_filter("isValid(datum.Forecast)").transform_window(
        rank="rank()", sort=[alt.SortField("Forecast", order="descending")]
    ).transform_filter("datum.rank == 1").mark_point(filled=True, size=105, color="#97f3ba").encode(
        y=alt.Y("Forecast:Q", title="Demand (source units)", scale=alt.Scale(zero=False)),
        tooltip=[alt.Tooltip(f"{TIME}:T", title="Forecast peak hour", format="%d %b %H:%M"),
                 alt.Tooltip("Forecast:Q", title="Peak demand", format=",.1f")],
    )
    return (bands + lines + peak).properties(height=340).configure_view(stroke=None).interactive()


def summary(run) -> None:
    meta, points = run.metadata, run.points
    a, b, c, d = st.columns(4)
    total = points[TARGETS[-1]].dropna()
    peak = total.idxmax() if len(total) else None
    a.metric("Peak total demand", value_text(total.max()), help="Hourly average in source units.")
    peak_clock = peak.tz_convert(meta["timezone"]) if peak is not None and peak.tzinfo else peak
    b.metric("Peak hour", peak_clock.strftime("%d %b · %H:%M") if peak_clock is not None else "Unavailable",
             help=display_stamp(peak, meta["timezone"]))
    age = meta["demand_age_hours"]
    c.metric("Demand data age", f"{age:,.1f} h" if age is not None else "Unavailable", help=meta["age_basis"])
    d.metric("System status", "Fallback active" if meta["fallback"] else "Forecast ready")
    st.markdown("#### Zone peaks")
    for column, target in zip(st.columns(3), TARGETS[:3]):
        column.metric(LABELS[target], value_text(points[target].max()), help="Peak in source units.")
    st.caption(f"{meta['mode'].title()} mode · {meta['weather_source']} · "
               f"Model {meta['model_version']} · Uncertainty {meta['uncertainty']}")


def forecast_page(run, archive: pd.DataFrame, *, overview: bool = False) -> None:
    if overview:
        summary(run)
    target = select_target("forecast_target")
    meta = run.metadata
    visible_hours = 24 if overview else st.radio("Display horizon", (1, 6, 12, 24), index=3,
                                                 format_func=lambda hours: f"{hours} h", horizontal=True)
    points = run.points.head(visible_hours)
    data = points[[target, f"{target}_lower", f"{target}_upper"]].copy()
    data.columns = ["Forecast", "Lower", "Upper"]
    if meta["mode"] == "historical":
        data["Actual"] = archive[target].reindex(data.index)
    else:
        store = existing_store()
        if store:
            observed = store.actuals(source=meta["verified_source"], since=points.index.min())
            data["Actual"] = observed.set_index(TIME)[target].reindex(data.index)
        else:
            data["Actual"] = np.nan
    st.altair_chart(demand_chart(data, meta["coverage_level"], meta["timezone"]), width="stretch")
    st.caption(f"{LABELS[target]} · {meta['methods'][target].replace('_', ' ')} · "
               f"{meta['coverage_level']}% nominal interval where available")
    if not overview:
        with st.expander("Hourly demand and weather", expanded=True):
            labels = {**LABELS, **WEATHER_LABELS}
            st.dataframe(points[["lead", *TARGETS, *WEATHER]].rename(columns=labels), width="stretch")
        export = points.assign(mode=meta["mode"], origin=meta["origin"], generated_at=meta["generated_at"],
                               serving_release=meta["serving_release"],
                               model_version=meta["model_version"], nominal_interval_pct=meta["coverage_level"],
                               weather_source=meta["weather_source"], fallback=meta["fallback"])
        csv_export("Export forecast CSV", export, "smartgrid-forecast.csv", index=True)
    elif meta["warnings"]:
        with st.expander("Recent forecast alerts"):
            for warning in meta["warnings"]:
                st.write(warning)


def scenario_page(archive: pd.DataFrame, bundle: dict) -> None:
    origin = default_historical_origin(archive, bundle)
    target = select_target("scenario_target")
    date = st.date_input("Reference date", value=origin.date(), min_value=bundle["selected_at"].date(),
                         max_value=(archive.index.max() - 24 * HOUR).date())
    hour = st.slider("Reference hour", 0, 23, origin.hour)
    origin = pd.Timestamp(date) + hour * HOUR
    option = st.selectbox("Weather scenario", ["Normal weather", "Heatwave", "Cold weather", "Custom"])
    reference = archive.reindex([origin]).iloc[0][list(WEATHER)].to_dict()
    if option == "Custom":
        defaults = PRESETS["Typical Day"]
        weather = {}
        for slot, field in zip(st.columns(3) * 2, WEATHER):
            low, high = WEATHER_LIMITS[field]
            weather[field] = slot.number_input(WEATHER_LABELS[field], float(low), float(high), float(defaults[field]))
    else:
        weather = {
            "Normal weather": reference,
            "Heatwave": PRESETS["Extreme Summer Heatwave"],
            "Cold weather": PRESETS["Winter Morning Peak"],
        }[option]
    st.caption("Reference weather is the observed origin-hour weather held constant. Both predictions share the same demand history and model. Differences indicate model sensitivity.")
    try:
        results, warnings = simulate_weather(archive, bundle, origin, target, weather)
    except ValueError as exc:
        st.info(str(exc))
        return
    for warning in warnings:
        st.warning(warning)
    adjustment = st.number_input("Additional demand assumption (%)", min_value=-100., max_value=200.,
                                 step=5., value=0., help="Applies a uniform multiplier to the weather scenario.")
    curves = ["Reference", "Scenario"]
    if adjustment:
        adjusted = apply_demand_scenario(results["Scenario"], adjustment)
        results["Demand adjustment"] = adjusted
        results["Adjusted difference"] = adjusted - results["Reference"]
        curves.append("Demand adjustment")
    st.line_chart(results[curves], y_label="Demand (source units)", color=["#a3b0c5", "#52d5e8", "#f1ba78"][:len(curves)])
    st.dataframe(results, width="stretch")
    csv_export("Export scenario CSV", results, "smartgrid-scenario.csv", index=True)


def historical_page(archive: pd.DataFrame) -> None:
    minimum, maximum = archive.index.min().date(), archive.index.max().date()
    dates = st.date_input("Date range", (minimum, maximum), min_value=minimum, max_value=maximum)
    if len(dates) != 2:
        return
    period = st.selectbox("Aggregation", ["Daily", "Weekly", "Monthly"])
    freq = {"Daily": "D", "Weekly": "W", "Monthly": "ME"}[period]
    target = select_target("analytics_target")
    view = archive.loc[str(dates[0]):str(dates[1])]
    st.line_chart(view[list(TARGETS)].resample(freq).mean().rename(columns=LABELS), y_label="Mean demand (source units)")
    st.caption("Period averages use complete observed hours. Rows excluded from hourly demand: "
               f"{view[list(TARGETS)].isna().any(axis=1).sum():,} of {len(view):,}.")
    peaks = view[target].nlargest(8).rename("Demand (source units)")
    season = view.groupby(view.index.month)[target].mean().rename("Mean demand")
    a, b = st.columns(2)
    with a:
        st.markdown("#### Highest observed hours")
        st.dataframe(peaks, width="stretch")
    with b:
        st.markdown("#### Mean by calendar month")
        st.bar_chart(season, x_label="Calendar month", y_label="Mean demand (source units)")
    st.markdown("#### Temperature and demand")
    relationship = view[["temp", target]].dropna().iloc[::6].rename(
        columns={"temp": "Temperature (°C)", target: "Demand (source units)"})
    st.scatter_chart(relationship, x="Temperature (°C)", y="Demand (source units)")


def performance_page() -> None:
    target = select_target("performance_target")
    metrics = report("v2_metrics.csv")
    test = metrics[(metrics["period"] == "test") & (metrics["target"] == target)]
    selected = test[test["selected"]]
    overall = selected[selected["lead"] == "all"].iloc[0]
    a, b, c = st.columns(3)
    a.metric("Selected holdout MAE", f"{overall['mae']:,.1f}")
    b.metric("MAE change vs previous day", f"{overall['mae_gain_vs_day_pct']:+.1f}%", help="Positive means lower error.")
    c.metric("Holdout points scored", f"{int(overall['samples']):,}")
    st.caption(f"{overall['model'].replace('_', ' ').title()} · MAE in source units · fixed fits and rolling forecast origins")
    st.dataframe(test[test["lead"] == "all"].sort_values("mae").drop(columns=["period", "target", "lead"]),
                 width="stretch", hide_index=True)
    st.markdown("#### Horizon and peak error")
    st.dataframe(selected[selected["lead"] != "all"].drop(columns=["period", "target", "model", "selected"]),
                 hide_index=True, width="stretch")
    st.image(str(REPORTS / "v2_horizon_mae.png"), width="stretch")
    st.markdown("#### Prediction interval coverage")
    coverage = report("v2_coverage.csv")
    band = coverage[(coverage["target"] == target) & (coverage["model"] == overall["model"])]
    st.line_chart(band.pivot(index="lead", columns="nominal_pct", values="coverage_pct").rename(
        columns=lambda level: f"{level}% nominal"), y_label="Observed coverage (%)", x_label="Lead (hours)")
    residual = report("v2_residuals.csv.gz")
    residual = residual[residual["target"] == target].assign(error=lambda rows: rows["prediction"] - rows["actual"])
    st.markdown("#### Holdout residuals")
    st.altair_chart(alt.Chart(residual).mark_bar(color="#52d5e8").encode(
        x=alt.X("error:Q", bin=alt.Bin(maxbins=40), title="Forecast minus actual (source units)"),
        y=alt.Y("count():Q", title="Forecast points")
    ), width="stretch")
    csv_export("Export experiment metrics", metrics, "smartgrid-model-metrics.csv")
    st.markdown("#### Nested validation")
    point = report("v21_point.csv")
    comparison = point[(point["target"] == target) & (point["lead"] == "all") & (point["segment"] == "all")
                       & point["model"].isin(("v2_recipe", "v21_policy", "fixed_fit"))]
    st.dataframe(comparison[["fold", "model", "samples", "mae", "rmse", "bias"]], hide_index=True, width="stretch")
    intervals = report("v21_serving_intervals.csv")
    bands = intervals[(intervals["target"] == target) & (intervals["nominal_pct"] == 90)
                      & intervals["method"].isin(("v2_fixed", "v21_serving"))]
    st.line_chart(bands.pivot(index="lead", columns="method", values="coverage_pct"),
                  x_label="Lead (hours)", y_label="Observed 90% coverage (%)")
    with st.expander("Serving coverage by season and demand regime"):
        strata = report("v3_interval_regimes.csv")
        level = st.selectbox("Coverage level for evaluation", (80, 90, 95), index=1, format_func=lambda value: f"{value}%")
        window = strata[(strata["target"] == target) & (strata["nominal_pct"] == level) & (strata["lead"] == "all")]
        st.dataframe(window[["segment", "samples", "coverage_pct", "mean_width", "interval_score"]],
                     hide_index=True, width="stretch")
    st.markdown("#### Model explanations")
    impact = report("v21_explainability.csv")
    lead = st.selectbox("Explanation lead", [1, 6, 12, 24])
    values = impact[(impact["target"] == target) & (impact["lead"] == lead)]
    st.bar_chart(values, x="group", y="mean_absolute_effect", x_label="Feature group",
                 y_label="Mean absolute contribution (source units)")
    st.caption("Global values average grouped Shapley effects over sampled holdout origins. "
               "The effects describe predictive associations relative to the model’s training medians.")
    base = default_historical_origin(archive_data(), bundle_data())
    stamp = st.text_input("Local explanation origin (archive clock)", value=str(base))
    if st.button("Explain this forecast"):
        try:
            from threadpoolctl import threadpool_limits

            with st.spinner("Evaluating feature groups…"), threadpool_limits(limits=2, user_api="openmp"):
                local = explain(archive_data(), bundle_data(), target, pd.DatetimeIndex([pd.Timestamp(stamp)]))
            row = local.loc[local["lead"] == lead].iloc[0]
            st.caption(f"Reference {row['Reference']:,.1f} · Forecast {row['Forecast']:,.1f} source units")
            st.bar_chart(pd.DataFrame({"Contribution": {group: row[group] for group in GROUP_COLUMNS if group in row}}))
        except (ValueError, TypeError) as exc:
            st.warning(str(exc))


def reliability_page(run) -> None:
    meta = run.metadata
    a, b, c = st.columns(3)
    a.metric("Uncertainty", meta["uncertainty"].title())
    b.metric("Missing recent hours", meta["missing_recent_hours"])
    c.metric("Fallback", "Active" if meta["fallback"] else "Standby")
    st.markdown("#### Data and model checks")
    for warning in meta["warnings"]:
        st.warning(warning)
    st.caption(meta["weather_source"])
    with st.expander("Forecast metadata"):
        st.json(meta)
    st.markdown("#### Tracked forecast error")
    store = existing_store()
    pairs = store.comparisons() if store else pd.DataFrame()
    metrics = monitoring_summary(pairs) if not pairs.empty else pd.DataFrame()
    if metrics.empty:
        st.info("Error monitoring starts once saved current forecasts have matching actual demand readings.")
    else:
        st.dataframe(metrics, width="stretch", hide_index=True)
        st.caption("A drift alert compares consecutive sets of 48 errors, balancing lead buckets with enough observations in both sets.")


def actuals_page(grid) -> None:
    mode = storage_mode()
    writable = mode != "readonly"
    if mode == "session":
        st.info("Uploads and saved forecasts are private to this browser session. Export them before leaving. "
                "These uploads are observations for analysis and do not enable verified live mode.")
    clock = grid.timezone if grid else "UTC"
    if writable:
        csv_export("Download observation template", pd.DataFrame(columns=[TIME, *TARGETS]), "smartgrid-template.csv")
        with st.form("actual_entry"):
            stamp = st.text_input("Hour ending (ISO 8601 with offset)",
                                  value=latest_hour(pd.Timestamp.now(tz="UTC"), clock).tz_convert(clock).isoformat())
            values = {target: col.number_input(f"{LABELS[target]} (source units)", min_value=0., value=None)
                      for col, target in zip(st.columns(4), TARGETS)}
            verified = grid and st.checkbox("I verified these readings against the configured grid source")
            replace = st.checkbox("Replace an existing reading at this timestamp")
            if st.form_submit_button("Save actual demand", type="primary"):
                write_actuals(pd.DataFrame([{TIME: stamp, **values}]), clock, grid.provenance if verified else None, replace)
        with st.expander("Upload actual demand CSV"):
            st.caption("Columns · " + ", ".join([TIME, *TARGETS]))
            upload = st.file_uploader("Observed demand CSV", type="csv")
            replace_csv = st.checkbox("Replace duplicates already stored", key="replace_csv")
            verify_csv = grid and st.checkbox("I verified every CSV reading against the configured grid source")
            if st.button("Import observed demand", disabled=upload is None):
                try:
                    write_actuals(parse_demand_csv(upload.getvalue()), clock, grid.provenance if verify_csv else None, replace_csv)
                except ValueError as exc:
                    st.error(str(exc))
    else:
        st.info("This deployment uses read-only storage.")
    store = existing_store()
    if not store:
        st.info("No demand observations or forecast runs have been recorded.")
        return
    observations = store.actuals()
    if not observations.empty:
        st.dataframe(observations.rename(columns=LABELS), width="stretch", hide_index=True)
        csv_export("Export actual readings", observations, "smartgrid-actuals.csv")
    runs = store.runs()
    if not runs.empty:
        st.markdown("#### Forecast history")
        st.dataframe(runs.drop(columns="metadata"), width="stretch", hide_index=True)
        csv_export("Export forecast run history", runs, "smartgrid-runs.csv")
    pairs = store.comparisons()
    if not pairs.empty:
        st.markdown("#### Forecast versus actual")
        target = select_target("actual_target")
        versions = pairs[["mode", "model_version"]].drop_duplicates().itertuples(index=False, name=None)
        mode, version = st.selectbox("Forecast series", list(versions), format_func=lambda row: " · ".join(row))
        matched = pairs[(pairs["target"] == target) & (pairs["mode"] == mode) & (pairs["model_version"] == version)]
        if not matched.empty:
            score = error_metrics(matched["actual"].to_numpy(), matched["point"].to_numpy())
            st.metric("Matched MAE (source units)", f"{score['mae']:,.1f}")
            st.line_chart(matched.set_index("timestamp")[["point", "actual"]].rename(columns={"point": "Forecast", "actual": "Actual"}),
                          y_label="Demand (source units)")
            st.line_chart(matched.set_index("timestamp")["error"], y_label="Forecast error (source units)")
        csv_export("Export matched errors", pairs, "smartgrid-errors.csv")


def write_actuals(rows: pd.DataFrame, clock: str, source: str | None, replace: bool) -> None:
    try:
        store = dashboard_store(st.session_state, write=True)
        count = store.enter_actuals(rows, timezone=clock, source=source, replace=replace)
        if count:
            st.session_state.pop("forecast_key", None)
        st.success(f"{count:,} readings saved. {len(rows) - count:,} existing timestamps skipped.")
    except ValueError as exc:
        st.error(f"Unable to save observations. {exc}")
    except (sqlite3.Error, OSError, PermissionError) as exc:
        LOG.warning("observation_save_failed error_type=%s", type(exc).__name__)
        st.error("Observation storage is temporarily unavailable or full. Export existing readings if needed.")


def grid_page(run) -> None:
    """Show threshold exposure and ramp rates for the selected forecast series."""
    target = select_target("grid_target")
    cap, ramp = st.columns(2)
    threshold = cap.number_input("Demand threshold (source units)", min_value=0.01, value=None, step=50.,
                                 help="A planning threshold you supply. Verified asset ratings are unavailable.")
    ramp_limit = ramp.number_input("Ramp alert limit (source units/hour)", min_value=0.01, value=None, step=10.)
    assessment = assess(run.points, target, threshold=threshold, ramp_limit=ramp_limit)
    a, b, c, d = st.columns(4)
    a.metric("Forecast peak", value_text(assessment.peak) if assessment.peak is not None else "Unavailable")
    peak = assessment.peak_at
    local_peak = peak.tz_convert(run.metadata["timezone"]) if peak is not None and peak.tzinfo else peak
    b.metric("Peak hour", local_peak.strftime("%d %b · %H:%M") if local_peak is not None else "Unavailable",
             help=display_stamp(peak, run.metadata["timezone"]))
    c.metric("Largest hourly rise", value_text(assessment.max_rise) if assessment.max_rise is not None else "Unavailable")
    d.metric("Hours reaching threshold", assessment.exceedance_hours if assessment.exceedance_hours is not None else "—")
    if assessment.first_exceedance is not None:
        st.warning(f"First point at or above your threshold · {display_stamp(assessment.first_exceedance, run.metadata['timezone'])}")
    if assessment.uncertain_hours:
        st.info(f"{assessment.uncertain_hours} additional hours reach your threshold only at the upper interval bound.")
    if ramp_limit and assessment.timeline["Ramp alert"].fillna(False).any():
        count = int(assessment.timeline["Ramp alert"].fillna(False).sum())
        st.warning(f"{count} hourly changes meet or exceed your selected ramp alert limit.")
    with st.expander("Demand and model alerts"):
        for warning in run.metadata["warnings"]:
            st.write(warning)
        if not run.metadata["warnings"]:
            st.caption("No demand or model alerts for this run.")
    plot = assessment.timeline.rename(columns={"Demand": "Forecast"}).assign(Actual=np.nan)
    st.altair_chart(demand_chart(plot, run.metadata["coverage_level"], run.metadata["timezone"]), width="stretch")
    st.bar_chart(assessment.timeline["Ramp"], y_label="Demand change per hour (source units)")
    st.caption("Ramps use consecutive forecast hours. Thresholds are advisory in source units. Historical uncertainty bounds support interval exposure analysis.")
    st.dataframe(assessment.timeline, width="stretch")
    csv_export("Export grid assessment", assessment.timeline, "smartgrid-grid-assessment.csv", index=True)


def settings_page(grid) -> None:
    st.markdown("#### Data and storage")
    st.write("Archive · 2021–2024 hourly aggregates. The Total series matches a published Delhi research export. "
             "Zone definitions, physical units and archive timezone remain unverified.")
    st.write(f"Storage · {storage_mode()}")
    st.write("Operator-verified live source configured." if grid else "No compatible verified live provider is configured.")
    st.markdown("#### Model releases")
    active = bundle_data()
    history = [*RELEASES.values(), CHALLENGER]
    st.dataframe(pd.DataFrame([{"Release": item.identifier, "Point model": item.point_model, "Intervals": item.intervals,
                               "Status": "Active" if item.identifier == active["release"] else item.status}
                              for item in history]), hide_index=True)
    st.caption(f"Point artifact {active['version']} · horizons through 24 hours")
    st.markdown("#### Using the dashboard")
    st.write("Select an origin for Historical simulation or use Estimated demand forecasting without recent observations. "
             "Open Grid Intelligence to apply a planning threshold, or Actual Demand Tracking to validate and export readings.")
    st.link_button("Open the user manual", "https://github.com/anantjain31725-lang/SmartGridEnergyForcastingusingML/blob/smartgrid-v2/docs/USER_MANUAL.md")


def main() -> None:
    """Load only the active dashboard page and share the trusted model bundle."""
    st.set_page_config(page_title="SmartGrid AI 3.0", page_icon="⚡", layout="wide")
    st.html("""<style>
      .stMainBlockContainer {max-width: 1350px; padding-top: 2.35rem;}
      [data-testid="stMetric"] {border: 1px solid #26374b; background: #111c2b;
        border-radius: 12px; padding: .75rem .9rem;}
      [data-testid="stMetricValue"] {font-size: clamp(1.05rem, 2.05vw, 1.65rem);}
      [data-testid="stSidebar"] {border-right: 1px solid #253348;}
      h1, h2, h3 {letter-spacing: -.035em;}
      @media (max-width: 620px) {
        [data-testid="stMetricValue"] {font-size: 1.15rem;}
        .stMainBlockContainer {padding-top: 1.5rem;}
      }
    </style>""")
    with st.sidebar:
        st.title("SmartGrid AI 3.0")
        page = st.radio("Workspace", ("Overview", "24-Hour Forecast", "Grid Intelligence", "Scenario Simulator",
                                      "Historical Analytics", "Model Performance", "Reliability Centre",
                                      "Actual Demand Tracking", "Settings and Documentation"), key="workspace")
    st.title(page)
    try:
        grid = live_configuration() if storage_mode() != "session" else None
        if page == "Settings and Documentation":
            settings_page(grid)
            return
        if page == "Actual Demand Tracking":
            actuals_page(grid)
            return
        if page == "Model Performance":
            performance_page()
            return
        archive = archive_data()
        if page == "Historical Analytics":
            historical_page(archive)
            return
        bundle = bundle_data()
        if page == "Scenario Simulator":
            scenario_page(archive, bundle)
            return
        with st.sidebar:
            st.markdown("#### Forecast settings")
            mode = MODES[st.selectbox("Forecast mode", list(MODES))]
            origin = None
            if mode == "historical":
                default = default_historical_origin(archive, bundle)
                date = st.date_input("Forecast origin date", default.date(), min_value=archive.index.min().date(),
                                     max_value=(archive.index.max() - 24 * HOUR).date())
                hour = st.slider("Forecast origin hour", 0, 23, default.hour)
                origin = pd.Timestamp(datetime.combine(date, datetime.min.time())) + hour * HOUR
            level = st.selectbox("Nominal interval", (80, 90, 95), index=1, format_func=lambda value: f"{value}%")
            generate = st.button("Generate forecast", type="primary", width="stretch")
            st.caption("Total matches a Delhi research export. Zone geography, timezone and demand units are unverified.")
        now = pd.Timestamp.now(tz="UTC")
        current_hour = latest_hour(now, grid.timezone if grid else "UTC") if mode != "historical" else None
        fresh = (now - current_hour).total_seconds() / 60 <= grid.max_demand_age_minutes if grid and current_hour else None
        run_key = (mode, origin, level, current_hour, fresh, grid)
        if generate or st.session_state.get("forecast_key") != run_key:
            store = existing_store() if mode == "live" and grid else None
            observations = VerifiedCsvProvider(store).recent(grid, as_of=now) if store else None
            with st.spinner("Generating 24-hour demand forecast…"):
                run = forecast(archive, bundle, mode=mode, origin=origin, observed=observations, grid=grid,
                               coverage=level, now=now)
            st.session_state.forecast_key = run_key
            st.session_state.forecast_run = run
        run = st.session_state.forecast_run
        meta = run.metadata
        st.caption(f"{meta['mode'].title()} · Origin {display_stamp(meta['origin'], meta['timezone'])} · Demand in source units")
        if meta["mode"] != meta["requested_mode"]:
            st.warning(meta["warnings"][0])
        if page == "Reliability Centre":
            reliability_page(run)
        elif page == "Grid Intelligence":
            grid_page(run)
        else:
            forecast_page(run, archive, overview=page == "Overview")
        if storage_mode() != "readonly" and st.button("Save this forecast run"):
            dashboard_store(st.session_state, write=True).record(run)
            st.success("Forecast run saved.")
    except ValueError as exc:
        LOG.warning("dashboard_unavailable page=%s error_type=%s", page, type(exc).__name__)
        st.error(str(exc))
    except (OSError, sqlite3.Error) as exc:
        LOG.warning("dashboard_unavailable page=%s error_type=%s", page, type(exc).__name__)
        st.error("A required archive, report or storage service is unavailable. Contact the deployment operator.")
