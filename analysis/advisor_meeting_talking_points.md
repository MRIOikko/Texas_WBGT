# Texas WBGT project: talking points for advisor meeting

Prepared 2026-12-02. Every number below comes from a run that was actually done. Nothing here is a projected or proposed result.

## 1. One-sentence summary

"I cleaned five months of WBGT and Heat Index data from about 700 Texas weather stations, described when and where heat stress is worst, built a first XGBoost model that forecasts WBGT one hour ahead much better than a simple baseline, and found several patterns that matter for high school practice safety."

## 2. The data

- Source: Perry Weather stations across Texas with black globe sensors, so WBGT uses a measured globe temperature.
- Each row is a 30-minute average for one station. Period: May 1 to September 30, 2026.
- Columns I use: station ID, latitude, longitude, local time, average WBGT, average Heat Index, and THSADA region (1 to 8).
- Raw file: 5,013,589 rows.
- The "Region" column is THSADA region. It is not the UIL heat class (Class 2 or 3).

## 3. Cleaning

- When I mapped the stations, one station labeled Region 5 sat in the middle of Region 3 (lat 32.803272, lon −96.841213). I removed it: 6,333 rows.
- Cleaned file: 5,007,256 rows, 708 stations. I never overwrite it; any further filtering is done in code and documented.
- Quality issues I found and kept track of:
  - 9,696 rows have no WBGT value.
  - 54 WBGT values are below 0°F (the lowest is −325.8°F) and 608 are above 110°F. One station accounts for 466 of the 608.
  - 1,196 rows have WBGT more than 20°F above the Heat Index, spread over 14 stations.
- For analysis I use a 0 to 110°F WBGT screen. That is my quality screen, not a UIL rule.
- The data is unbalanced: Region 3 has 2,089,217 rows (about 42%), while Region 4 has only 57,020 rows from 8 stations. So I keep station-weighted and observation-weighted averages separate.

## 4. Stage 1 and 2: mapping and exploring

- Mapped all stations by region (this is how I caught the mislabeled station).
- Charts of stations and observations per region, coverage per station, and WBGT and Heat Index distributions.
- First descriptive results (from an earlier screened analysis; I still need to re-run them on the final pipeline):
  - Mean WBGT 78.98°F; 90th percentile 88.63°F; 99th percentile 93.00°F.
  - Hottest month: August (average 81.81°F). Hottest hour: 2 p.m. (average 86.61°F).
  - Hottest region: Region 7 (average 82.27°F, 24 stations).
  - Hottest single day: July 22, 2026 (statewide daily mean 85.23°F).
  - In a hypothetical 3 to 6 p.m. practice window, August was worst (about 88.39°F).

## 5. Stage 3: forecasting WBGT one hour ahead with XGBoost

**Setup**
- Goal: predict a station's WBGT exactly one hour later.
- 18 inputs: current and past WBGT (30 min, 1 h, 1.5 h, 3 h ago), current and previous Heat Index, short rolling averages and max, location, region, and time of day and day of year (as sine and cosine), and weekday.
- Split by time to avoid leakage: train May to July, validate August (early stopping only), test September. No tuning on September.
- Baseline: "persistence", meaning WBGT an hour from now equals WBGT now.

**Results on the full September test set (961,437 forecasts)**

| | Persistence | XGBoost |
|---|---:|---:|
| Mean absolute error | 1.44°F | 0.86°F |
| RMSE | 2.02°F | 1.31°F |
| R² | 0.895 | 0.956 |

- That is about a 40% reduction in error.
- I reproduced the first run independently in Google Colab: MAE 0.855 vs 1.433 for persistence, R² 0.956. The sample row counts differ by about 0.5% from the first run, so it is close but not identical.
- The model mostly relies on current WBGT (58% of feature importance) and the recent 3-step average (31%).

**Where the model is weaker (the important part for safety)**
- At the hottest readings (actual WBGT 92°F or above), the model predicts too low on average by 0.81°F, and it underpredicts by more than 1°F 37% of the time.
- Catching dangerous hours:
  - Class 3 black (92.1°F): it catches 57% of them (persistence: 51%).
  - Class 2 black (89.8°F): it catches 82% (persistence: 67%).
- Getting the UIL zone exactly right: 87.5% under the Class 3 thresholds and 84.5% under Class 2 (persistence: 79.5% and 73.7%).
- Time of day: errors jump in the morning. At 7 a.m. it predicts too high (+1.07°F on average) and at 8 a.m. too low (−0.89°F). My guess is that September sunrise is later than in the May to July training months. A sun-angle feature should help.
- By region, MAE ranges from 0.71°F (Region 7) to 1.02°F (Region 5).

## 6. New patterns found in the data

All from the cleaned, screened data. "Black afternoon" means a station-day where the 3, 4 or 5 p.m. hourly average reached black.

1. **Warm nights predict black afternoons.** If the overnight low WBGT is under 70°F, a Class 3 black afternoon happens 0.3% of the time. If it stays at 77.5 to 80°F, it is 19.2%. The correlation between the night low and the afternoon high is 0.71 (0.45 even after removing each station's monthly average). The night low is known before school starts, so it could be an early warning.
2. **The heat clears on a fairly fixed clock.** On Class 3 black afternoons, WBGT drops out of black by 4:30 p.m. (median), out of red by 6:00 p.m., and out of orange by 7:00 p.m. Only 6.1% of those days are still red or worse after 7 p.m. This barely changes from June to September.
3. **Heat Index is a poor substitute for WBGT.** They correlate at 0.93, but the gap between them grows from 3.7°F at 7 a.m. to 12.7°F at 6 p.m. The NWS "Danger" band covers orange, red and black readings alike. The gap also differs by region (15.9°F in humid Region 7, 9.2°F in dry Region 4).
4. **Black days come in streaks.** If today is black (Class 3), tomorrow is black 51% of the time, versus 4% if today is not. 21% of black streaks last 3 days or more. The worst day was July 22, when 85% of stations had a black afternoon.
5. **Nearby stations often disagree, and some sensors look faulty.** 25 stations are 3°F or more off their region's typical value; some by −23°F or +9°F, which points to the sensor. For stations within 5 km of each other, when one had a black afternoon, the other did not 62% of the time. Location explains only 24% of the station-to-station differences. This supports UIL's rule of measuring on site.
6. **Peak heat comes later further west.** The median daily peak is 2:30 to 3:00 p.m., and it comes about 7 minutes later per degree of longitude westward. That is more than the 4-minute shift in solar noon.

## 7. Limitations I want to be upfront about

- **UIL Class 2 and Class 3 are threshold scenarios.** I have not assigned real UIL classes to stations, so every class result is shown both ways.
- I have not matched stations to high schools yet.
- The data cannot show whether practices happened, whether schools complied, or whether anyone got sick.
- The same stations are in training and test data, so the model result shows forecasting at known stations, not at new locations.
- Station-days are not independent (stations cluster, especially in Region 3), so the pattern percentages are descriptive, not significance tests.
- The UIL thresholds I used still need to be checked against the official UIL document.
- Dataset mismatch: a supervisor document mentions 696 stations and August to October. My data is 708 stations and May to September, so I can't reproduce those numbers from my file.

## 8. Questions for my advisor

1. Is there an official source for which UIL class each school or station is in? Should I do the station-to-school matching next?
2. Which dataset should be the main one for the paper: my May to September file, or the newer August to October export?
3. How should I handle the 25 suspect stations: drop them, flag them, or ask Perry Weather?
4. Which ML direction matters most next: more forecast horizons, testing on unseen stations, or comparing other models (Random Forest, LSTM, GRU)?
5. Is the "warm night predicts black afternoon" finding worth developing into its own section of the paper?
6. What venue or format are we aiming for?

## 9. Next steps (planned, not done)

- Add sun angle and the overnight low as model features and see if the morning errors and hot-end underprediction shrink.
- Test the model on stations it has never seen (hold out whole stations).
- Try longer horizons: 30 minutes, 2, 3 and 6 hours.
- Compare XGBoost with Random Forest, LSTM and GRU on the same splits.
- Build a neighbor-consistency check for sensor quality.
- Later: match stations to schools and assign UIL classes (waiting on direction), then build the dashboard.
