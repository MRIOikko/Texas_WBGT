# Texas WBGT: exploratory patterns (May–Sep 2026)

All numbers below were computed on 2026-12-02 from the cleaned file (5,007,256 rows, 708 stations), screened to 0–110°F WBGT (10,358 rows dropped). Reproduce with `notebooks/TexasWBGT_Patterns.ipynb`. Tables are in `tables/` and charts in `charts/`.

The reference dashboard (Aug–Oct, 696 stations) already covers monthly, hourly, window and area zone shares. `analyze_wbgt.py` already computed those for May–Sep, so this pass looks for patterns that neither one shows. UIL Class 2 and Class 3 are threshold scenarios here, not station assignments. "Black afternoon" means a station-day where at least one of the 3, 4 or 5 p.m. hourly means is in black, with all three hours present.

## 1. Warm nights foreshadow black afternoons
This uses 100,821 station-days that have a complete night (midnight–6 a.m.) and a complete practice window.

| Overnight min WBGT | Station-days | Black afternoon, Class 3 | Black afternoon, Class 2 |
|---|---:|---:|---:|
| <70°F | 23,964 | 0.3% | 2.1% |
| 70–72.5 | 13,295 | 2.9% | 14.8% |
| 72.5–75 | 24,208 | 6.7% | 27.2% |
| 75–77.5 | 25,607 | 11.4% | 41.0% |
| 77.5–80 | 11,348 | 19.2% | 53.8% |
| ≥80°F | 2,399 | 23.3% | 51.5% |

Correlation between night minimum and afternoon max is 0.71 overall. It is still 0.45 after removing each station-month's mean, so the link is not only "hot places and hot months". Nights stay warm (min ≥75°F) on 79% of station-nights in Region 7 and 63% in Region 5, but on under 1% in Regions 1 and 4. **Why it matters:** the night minimum is known before the school day starts, so it could serve as an early warning and as an ML feature (the XGBoost model has no explicit one).

## 2. On black afternoons, the heat clears on a predictable clock
This uses 7,387 black-afternoon station-days (Class 3) with complete evening data, excluding the 25 anomalous stations in section 5. For each threshold, the time shown is when WBGT drops below it and stays below for the rest of the day.

| Threshold (Class 3) | Median | 75th pct | 90th pct |
|---|---|---|---|
| below black 92.1 | 4:30 p.m. | 5:30 p.m. | 6:00 p.m. |
| below red 90.1 | 6:00 p.m. | 6:30 p.m. | 7:00 p.m. |
| below orange 87.0 | 7:00 p.m. | 7:30 p.m. | 8:00 p.m. |

The median barely moves between June and September (red clears at 6:00 p.m. in every month except September, 5:30 p.m.). Only 6.1% of these days were still red or worse after 7 p.m.

## 3. Heat Index is a poor stand-in for WBGT at the thresholds that matter
- Overall correlation is 0.934. But Heat Index minus WBGT changes with time of day: 3.7°F at 7 a.m. and 12.7°F at 6 p.m. The gap keeps growing through practice time because WBGT includes sun (black globe) while HI does not.
- Across 3–6 p.m. readings, the NWS "Danger" band (HI 103–125) holds 46% of orange, 92% of red and 95% of black readings (Class 3). It cannot tell these zones apart.
- At a fixed HI of 100–102°F, WBGT ranged from 85.2 to 89.8°F (5th–95th pct, n = 71,906).
- The gap depends on region. It is largest in humid Region 7 (15.9°F) and smallest in the dry west (Region 4: 9.2°F). A single HI→WBGT conversion would be biased by region.

## 4. Black afternoons cluster in time
- Class 3: P(black tomorrow | black today) = 0.51, against 0.04 when today is not black (base rate 0.077). Excluding anomalous stations and comparing against the same station-month base rate, the chance is 0.48 against 0.30, so persistence is real beyond seasonality.
- 58% of black runs last one day, 21% last 3 or more days, and 7% last 5 or more (Class 3).
- The statewide daily share of stations with a black afternoon has a lag-1 autocorrelation of 0.68. The worst days were **July 22 (85% of stations)** and July 21 (60%), then Aug 20–23 (46–53%).
- Regions 2, 3, 5, 6 and 8 move together (daily black-share correlations 0.5–0.84). Region 1 (Panhandle) is uncorrelated with all of them (|r| < 0.1), and Region 4 never had a Class 3 black afternoon.

## 5. Station-to-station differences rival regional differences (and expose sensor problems)
- Each station's mean 3–6 p.m. WBGT was compared with the median of its region on the same day. 25 stations are off by 3°F or more and 74 by 2°F or more. Some are clearly faulty: offsets of −23, −18 and −18°F. One station runs +9.4°F hot and is black on 88% of days, while its Heat Index runs about 6°F *below* its neighbors. That points to the sensor, not the climate.
- After removing those 25, there are 539 station pairs within 5 km of each other. The median systematic offset between the two stations in a pair is 0.8°F, 43% of pairs differ by 1°F or more, and 16% by 2°F or more. The offset does not grow with distance (r = −0.01), which points to siting (turf, shade, pavement) rather than climate.
- On days when either station in a nearby pair had a black afternoon, **only one of the two did 62% of the time**.
- Latitude and longitude explain only 24% of the variation in station mean June–August 3–6 p.m. WBGT. Within-region standard deviation is about 1°F.

**Why it matters:** this supports UIL's on-site measurement rule. It also means rankings of individual stations need a neighbor-consistency QA screen before publication.

## 6. Peak heat arrives later in the west
The daily WBGT peak falls in the 2:30–3:00 p.m. period at the median (IQR 1:30–3:00 p.m.). Across 677 stations, the peak comes about 7 minutes later per degree of longitude westward (r = −0.55). That is more than the 4 min/degree shift in solar noon, which fits drier western air. The daily range is also larger in the west (Region 4: 18.3°F, Region 7: 14.3°F).

## Caveats
- These are descriptive patterns, not causal claims. Station-days are not independent (stations sit in clusters, especially in Region 3), so treat the percentages as descriptive, not as significance-tested.
- The 25-station anomaly exclusion is a choice, documented in `t5_station_anomaly.csv` and the notebook. It applies only to sections 2, 4 (re-check) and 5.
- The data cannot show actual practices, compliance, or heat illness.
