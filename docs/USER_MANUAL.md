# Browser user manual

Open the SmartGrid AI site in a browser and use **Workspace** in the sidebar. On a smaller screen, open the sidebar using the header arrow.

1. **Overview** shows the peak, zone snapshots, demand age, model and recent alerts.
2. **24-Hour Forecast** runs Historical simulation, Estimated demand forecasting or the verified live workflow. Choose a series, set the display to 1, 6, 12 or 24 hours, and download the matching CSV.
3. **Grid Intelligence** accepts a planning threshold and a ramp-change limit. The table shows the first threshold crossing and distinguishes point crossings from upper-bound exposure.
4. **Scenario Simulator** compares heat, cold, normal or custom weather with a fixed reference at a historical origin. An optional percentage scales scenario demand mechanically.
5. **Historical Analytics** presents observed demand trends, seasonal comparisons and relationships with archived weather.
6. **Model Performance** shows accuracy, interval scores, nested comparisons and global/local forecast explanations.
7. **Reliability Centre** shows the forecast mode, data availability, fallback, weather and saved-run error monitoring.
8. **Actual Demand Tracking** validates manual entries and CSV uploads, with export and exact timestamp matching to current forecasts. Download the template for the four required series. Use an ISO 8601 timestamp with a timezone offset. In the public session, export your work before disconnecting.
9. **Settings and Documentation** shows the data scope, storage mode, model history and guidance.

Historical simulation uses only information available by the selected archive origin. Estimated mode uses archival profiles when current verified observations are unavailable. Live mode requires compatible observations confirmed by the deployment operator. Interval bounds are shown only when the forecast method has applicable calibration.
