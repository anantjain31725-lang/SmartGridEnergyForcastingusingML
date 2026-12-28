# Chronological evaluation of multi-series electricity demand forecasting under incomplete provenance

## Abstract

We compare rolling-origin hourly demand forecasting policies and uncertainty methods on a five-minute archive from 2021–2024. A public research export provides partial provenance for the Total series, while zone identity, physical units and timezone remain unresolved. A nested lead-specific policy reduced pooled Total MAE from 413.03 to 393.97 source units. The retrospective nested 90% interval policy covered 90.39% of Total observations. The separately evaluated deployed model's 90% intervals covered 81.75%, including 73.90% during peak-demand hours. These findings support prototype comparison on the available archive and motivate prospective evaluation before model promotion.

## Introduction and objectives

Demand forecasts for grid operations need credible history, timestamp-aligned outcomes and uncertainty that can be evaluated by lead and demand regime. This project separates model accuracy from data availability by offering historical simulation, archival estimation and operator-verified forecasting. The objectives are to compare forecasting strategies using chronological assessment, document uncertainty under different conditions, and design a field-testable decision-support interface.

## Related work

Rolling-origin validation evaluates predictions at progressively later forecast origins. Split conformal prediction motivates held-out residual quantiles, and adaptive conformal inference adjusts an error target as observations arrive. The explanation interface uses the Shapley principle to decompose a forecast into groups rather than attributing value to each correlated input separately. [Forecasting: Principles and Practice, time series cross-validation](https://otexts.com/fpp3/tscv.html), [Angelopoulos and Bates, conformal prediction](https://arxiv.org/abs/2107.07511), [Gibbs and Candès, adaptive conformal inference](https://proceedings.neurips.cc/paper/2021/hash/0d441de75945e5acbc865406fc9a2559-Abstract.html), [Lundberg and Lee, model explanations](https://proceedings.neurips.cc/paper/2017/hash/8a20a8621978632d76c43dfd28b67767-Abstract.html)

## Dataset and measurement

The local five-minute input has 393,152 readings. An interval-end hourly mean uses twelve readings. Lower completeness produces missing observations. The 34,561 hourly bins include 1,511 empty bins and 2,652 with fewer than twelve readings. A one-to-one comparison of the public research export found 3,000 exact matches to Total. Unit and time-of-day claims beyond the observed archive clock are avoided. The independently supplied total and three zones are evaluated separately, with no reconciliation. [Data derivation and source comparison](DATASET_PROVENANCE.md)

## Methods and architecture

Let `o` be the last admissible observation time and `h` the forecast lead. The direct model predicts `y(o+h)` from calendar features, demand through `o`, seasonally aligned lag features and optional origin weather. Recursive models replace missing future lags with earlier predictions. Persistence forecasts provide operational baselines. Median and weighted calendar profiles supply estimates without recent actual readings. A split interval of nominal coverage `p` uses the absolute residual order statistic at rank `ceil((n+1)p)`. The asymmetric variant calibrates tails separately. The adaptive variant uses only observations that have matured at assessment time. [System and data flows](ARCHITECTURE.md)

## Experiments and results

The nested experiment separates the training, selection, calibration and assessment partitions across three rolling folds. The V2 recipe, V2.1 lead-specific policy, direct and recursive competitors, and fixed-fit and expanding methods share evaluation origins inside each fold. Total MAE for the fixed-fit comparator, V2 recipe and V2.1 policy was 438.46, 413.03 and 393.97 respectively. The Total nominal 90% nested interval score improved from 2,872.88 to 2,766.08. At a 730-day age threshold, weighted historical profiles reduced Total estimation MAE from 1,208.19 to 1,033.29 on common cases. [Validation figure](../reports/v21_validation.png), [Full results](MODEL_EVALUATION.md)

The origin-weather ablation gave mixed results. For direct HGB it improved holdout MAE by 2.61 in Zone 3 and worsened Total MAE by 6.28. Results measure archival origin-weather persistence and cannot establish the value of issued weather forecasts. The grouped explanation gives the largest mean absolute contribution to the demand-history group for Total, which is a predictive association. [Weather comparison and explanation tables](MODEL_EVALUATION.md)

## Reliability, limitations and future work

The V3 operational prototype retains the compact point champion. Its original-holdout mean Total peak time error was 5.13 hours across 23 complete windows. Undercoverage at peak and low demand restricts operational interpretation. Split-conformal exchangeability is not established for these series. The data source match does not establish enough provenance to map public live demand feeds onto the four trained targets. A prospective study needs verified demand series, issue-time weather and instrumented availability, followed by frozen promotion criteria and a second independent calibration check.

## Conclusion

The archive supports reproducible comparison of forecasting methods, but gains from nested validation alone do not establish prospective operational superiority. Mode separation, measured coverage, clear alerts and rollback make the prototype suitable for a controlled field evaluation once compatible data are available.
