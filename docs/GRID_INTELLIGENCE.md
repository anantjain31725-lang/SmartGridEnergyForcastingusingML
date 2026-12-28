# Grid Intelligence

Choose a series and generate a forecast before opening Grid Intelligence. The workspace shows a point peak and its local or archive-clock hour, interval bounds when available, consecutive-hour ramps, and threshold exposure.

| Indicator | Calculation |
|---|---|
| Peak and peak hour | Highest finite point forecast and its earliest matching timestamp. |
| Ramp | This hour's point forecast minus the previous point forecast, only when both points exist one hour apart. |
| Advisory headroom | User-supplied threshold minus the point forecast. |
| Threshold reached | Point prediction equals or exceeds the supplied threshold. The display also shows when the interval's lower bound reaches it. |
| Interval exposure | Point remains below the threshold and the upper bound reaches it. It is unavailable where calibrated bounds are missing. |
| Demand scenario | The selected weather forecast path scaled by a user-supplied percentage. The comparison holds the chosen origin and model fixed. |

Inspect the first threshold hour and the ramp chart when deciding which windows warrant attention. Demand anomaly messages in Reliability Centre come from observed archive or verified live history. Forecast ramp warnings are model-based planning signals. Physical capacity, line ratings, outage probabilities and actual grid control are outside the archive's evidence. An advisory threshold uses the same source units as the forecast and does not establish utilization against a verified asset rating.
