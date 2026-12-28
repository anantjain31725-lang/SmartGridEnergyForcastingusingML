"""Create summary figures from the saved nested validation outputs."""
import matplotlib
import pandas as pd

from .grid_data import LABELS, ROOT, TARGETS

matplotlib.use("Agg")
from matplotlib import pyplot as plt

REPORTS = ROOT / "reports"


def main() -> None:
    points = pd.read_csv(REPORTS / "v21_point.csv")
    intervals = pd.read_csv(REPORTS / "v21_intervals.csv")
    profiles = pd.read_csv(REPORTS / "v21_profiles.csv")
    selected = points[(points.segment == "all") & (points.lead == "all")]
    selected = selected[selected.model.isin(["v2_recipe", "v21_policy", "fixed_fit"])].copy()
    selected["absolute_error"] = selected.mae * selected.samples
    scores = selected.groupby(["target", "model"])[["absolute_error", "samples"]].sum()
    errors = (scores.absolute_error / scores.samples).unstack().reindex(TARGETS).rename(index=LABELS)
    errors = errors.rename(columns={"v2_recipe": "V2 recipe", "v21_policy": "V2.1 policy", "fixed_fit": "Fixed fit"})
    figure, axes = plt.subplots(1, 3, figsize=(14, 4.4), layout="constrained")
    colors = ["#929ead", "#197e92", "#dc8351"]
    errors[["V2 recipe", "V2.1 policy", "Fixed fit"]].plot.bar(ax=axes[0], color=colors, rot=0, xlabel="")
    axes[0].set(title="Nested 24-hour point accuracy", ylabel="MAE (source units)")
    mask = (intervals.target == TARGETS[-1]) & (intervals.nominal_pct == 90)
    totals = intervals[mask].groupby(["method", "lead"])[["covered", "samples"]].sum()
    coverage = (100 * totals.covered / totals.samples).unstack(0)
    axes[1].axhline(90, color="#737e8c", linestyle=":", label="Nominal 90%")
    for label, key, color in (("V2", "v2_recipe_symmetric", colors[0]), ("V2.1", "nested_choice", colors[1])):
        axes[1].plot(coverage.index, coverage[key], color=color, label=label)
    axes[1].set(title="Total demand interval coverage", xlabel="Lead (hours)", ylabel="Observed coverage (%)")
    axes[1].legend()
    replay = profiles[profiles.target == TARGETS[-1]].copy()
    replay["absolute_error"] = replay.mae * replay.samples
    summary = replay.groupby(["age_days", "profile"])[["absolute_error", "samples"]].sum()
    curves = (summary.absolute_error / summary.samples).unstack()
    for label in curves:
        axes[2].plot(curves.index, curves[label], marker="o", label=label.replace("_", " "))
    axes[2].set(title="Total estimates as input ages", xlabel="Minimum archive age (days)", ylabel="MAE (source units)")
    axes[2].legend(fontsize=7)
    for axis in axes:
        axis.spines[["top", "right"]].set_visible(False)
        axis.grid(axis="y", alpha=.18)
    figure.savefig(REPORTS / "v21_validation.png", dpi=155)
    plt.close(figure)


if __name__ == "__main__":
    main()
