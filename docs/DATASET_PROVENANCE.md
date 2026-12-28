# Dataset provenance

V2 was prepared from the local `data/df_3_zones_final.csv` with SHA-256 `dfc350ec5671135d3a9adb9838f63e1779c9ff92c961338619ee576d221ffa5b`. It contains 393,152 rows dated from 2 January 2021 to 12 December 2024, with naive timestamps at five-minute boundaries, four demand fields, six meteorological fields and legacy derived columns. The supplied material offered no verifiable data dictionary, station identifier, geographic mapping, timezone, demand-unit definition or upstream redistribution terms for this file.

Repository history contains an earlier Morocco demonstration based on the UCI Tetouan City dataset. The UCI source has 52,417 ten-minute records, three target columns and diffuse-flow weather features. The current input has a different cadence, schema and length. [UCI dataset record](https://archive.ics.uci.edu/dataset/849/power%2Bconsumption%2B)

## V2.1 source trace

The PowerCast research project describes its dataset as five-minute electricity demand and weather observations from Delhi, India, covering 2021–2024. Its pinned evaluation export contains 3,000 unique timestamps. An exact, one-to-one join on the timestamp found 3,000 matches and zero differences between the exported `Actual` and local `Power demand` fields. This traces the sampled **Total** subset to the same reported Delhi series. The public export lacks the three zones and raw weather values, and its documentation does not establish the meter, timezone, original collector, processing lineage or units of this local archive. [PowerCast project](https://huggingface.co/spaces/agrimjain015/powercast/blob/main/README.md), [pinned evaluation export](https://huggingface.co/spaces/agrimjain015/powercast/blob/b91eaee79b1bc2fe2b7ef61ba9d37415a068c9d4/outputs/csv%20files/test_predictions.csv), [match results](../reports/v21_provenance.json)

The local project reports repeat the input filename but do not identify a primary collection record. All zone values have more than two decimal places at the investigated tolerance. The public Total export has values with two decimal places. The zone values' precision and disagreement with the total justify treating them as separately defined series, but do not prove synthetic generation or an incompatible-source merge. Original parent files and a transformation script would be required to establish whether the archive combines incompatible inputs.

### Candidate public feeds for future training

| Source | Coverage and frequency | Use and compatibility |
|---|---|---|
| Delhi State Load Despatch Centre load curves | The IICA-hosted study identifies state-level Delhi load curves available from 1 January 2019 and shows a within-day profile. | Promising for a separately verified Delhi aggregate model. A compatible public four-series API, precise update cadence, endpoint availability and reuse terms were not verified. |
| Central Electricity Authority power supply position | Official national and regional/state aggregates, including peak demand and demand met in MW and energy statistics in separate units. It publishes summary periods. | Suitable as a plausibility and planning reference. Aggregated peak or energy records lack four aligned hourly demand series. |
| MoSPI eSankhyiki Energy Statistics API | The official portal documents an energy statistics API and metadata. No mapping to aligned, recent measurements for these four targets was established. | Suitable for exploring official energy context. Confirm the exact table, temporal resolution, usage rights and update process before reuse. |

[Delhi load curve study](https://iica.nic.in/images/FoirNews/DAILY_LOAD_CURVES_OF_DELHI.pdf), [CEA Load Generation Balance Report](https://www.cea.nic.in/api/dashboardReports/download-pdf/en/1c4a60d4-c95e-4d9b-9b68-7dc5284fee8d), [MoSPI Energy Statistics API](https://esankhyiki.mospi.gov.in/macroindicators?product=esi&tab=api)

The three zone fields have an `_mw` suffix in the input and API schema. That suffix and numerical scale do not verify MW. The display uses **source units** without conversion or inferred end-use categories. Weather uses the input fields' conventional metric labels and plausibility bounds. The original sensor metadata remains unavailable.

## Prepared hourly data

- Each label marks the end of the preceding hour of readings. Each usable hourly value averages twelve distinct five-minute readings. Wind direction uses a circular mean.
- The archive contains 34,561 hourly bins, including 1,511 empty bins and 2,652 bins with fewer than twelve source readings. These counts include partial hours at the beginning and end of the file.
- Across 31,909 jointly usable hours, the mean absolute gap between total and zone sum was 434.65 source units. Mean signed total minus zone sum was −119.69. The geographic, accounting and metering explanation is unresolved. The models keep all four series independent.
- The raw file already includes engineered columns. V2 only reads timestamps, four demand fields and six weather fields. It excludes all supplied lag and moving-average columns.

The compact hourly file allows reproduction from the format used by the model. Verify the original provider, terms, timezone, collector and zone mapping before operational use or extending publication. [Machine-readable data audit](../reports/v2_data_quality.json)
