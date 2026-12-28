# Dataset provenance

V2 was prepared from the local `data/df_3_zones_final.csv` with SHA-256 `dfc350ec5671135d3a9adb9838f63e1779c9ff92c961338619ee576d221ffa5b`. It contains 393,152 rows dated from 2 January 2021 to 12 December 2024, with naive timestamps at five-minute boundaries, four demand fields, six meteorological fields and legacy derived columns. The supplied material offered no verifiable data dictionary, station identifier, geographic mapping, timezone, demand-unit definition or upstream redistribution terms for this file.

Repository history contains an earlier Morocco demonstration based on the UCI Tetouan City dataset. The UCI source has 52,417 ten-minute records, three target columns and diffuse-flow weather features. The current input has a different cadence, schema and length. Legacy filenames and an API default of Delhi do not establish the source of the current archive. [UCI dataset record](https://archive.ics.uci.edu/dataset/849/power%2Bconsumption%2B)

The three zone fields have an `_mw` suffix in the input and API schema. That suffix and numerical scale do not verify MW. The display uses **source units** without conversion or inferred end-use categories. Weather uses the input fields' conventional metric labels and plausibility bounds. The original sensor metadata remains unavailable.

## Prepared hourly data

- Each label marks the end of the preceding hour of readings. Each usable hourly value averages twelve distinct five-minute readings. Wind direction uses a circular mean.
- The archive contains 34,561 hourly bins, including 1,511 empty bins and 2,652 bins with fewer than twelve source readings. These counts include partial hours at the beginning and end of the file.
- Across 31,909 jointly usable hours, the mean absolute gap between total and zone sum was 434.65 source units. Mean signed total minus zone sum was −119.69. The geographic, accounting and metering explanation is unresolved. The models keep all four series independent.
- The raw file already includes engineered columns. V2 only reads timestamps, four demand fields and six weather fields. It excludes all supplied lag and moving-average columns.

The compact hourly file allows reproduction from the format used by the model. Verify the original provider, terms, timezone, collector and zone mapping before operational use or extending publication. [Machine-readable data audit](../reports/v2_data_quality.json)
