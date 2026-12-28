# Demonstration and viva

## Five-minute demonstration

1. Open the public site when available and identify forecast mode, archive cutoff and uncertainty status.
2. Select a historical origin and show its actual overlay. Change the displayed horizon and download the corresponding rows.
3. In Grid Intelligence, provide an illustrative threshold and explain the distinction between point and upper-bound exposures.
4. Compare a weather scenario against its fixed reference, then show local grouped contributions.
5. Upload an observation template in the public sandbox and export its validated rows. Explain why the sandbox does not attest a live feed.
6. Present the nested results beside the served-model coverage and unavailable live provenance.

## Interview questions

**Why are the traffic light indicators not probabilities?** The model has calibrated demand intervals and deterministic threshold checks. The input does not include verified asset ratings or network conditions.

**How is temporal leakage prevented?** Label hours by their closing time, require prior lags to be aligned on the hourly grid, split chronologically, and use only already matured residuals for changing calibration.

**What happens when the live reading is stale?** The mode changes to estimated and displays the archival method and data age.

**Why does the better research model not serve?** It was compared retrospectively on the same archive. The packed champion remains active until independently observed prospective demand meets the promotion criteria.

**What is an interval score?** It charges for the interval's width and adds a larger penalty proportional to the distance of outcomes outside it, scaled by nominal miscoverage.

**Why can public users upload and still avoid sharing SQLite records?** Public mode keeps a private database per app session. Operator mode uses a separate persistent database on a protected host.
