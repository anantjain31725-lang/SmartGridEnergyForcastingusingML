# SmartGrid AI 2.1 walkthrough

1. Run `python -m streamlit run app.py`. Review demand age, total peak and zone peaks on **Overview**. The default run uses historical demand from the dataset clock.
2. Open **24-Hour Forecast**. Select a demand series and review actual observations, hourly point predictions, the peak marker and available calibrated bounds. Download the forecast and weather inputs.
3. Change **Forecast mode** to **Estimated demand forecasting**. Review the source date and available hours on **Reliability Centre**. The estimate uses weekday and hour profiles from earlier years.
4. Open **Scenario Simulator**. Compare a heatwave or custom weather path with origin-hour weather held constant. The difference reflects sensitivity of the fitted model.
5. Inspect calendar trends on **Historical Analytics**. In **Model Performance**, compare nested validation folds and coverage, then select a lead and explain a historical prediction.
6. Save a current forecast run and enter a matching actual after its target hour closes. Review the matched error on **Actual Demand Tracking**. You can also load observations with the CSV schema in the deployment guide.
