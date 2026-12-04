# Texas WBGT analysis — run locally

This project reads the cleaned Perry Weather CSV and creates an interactive, self-contained HTML report modeled on the reference image.

## What it produces

A sample report from the current cleaned dataset is included at `sample_output/wbgt_report.html`. That sample uses separate Class 2 and Class 3 threshold scenarios because the editable station-class file is intentionally unassigned.

- `outputs/wbgt_report.html` — the complete interactive report
- `outputs/quality_summary.json` — input coverage and QA counts
- `outputs/tables/monthly_practice_metrics_class_scenarios.csv` — includes black, red-or-black, and yellow-or-worse practice-hour shares, plus weekday station-day measures
- `outputs/tables/hourly_zone_distribution.csv`
- `outputs/tables/alternative_practice_windows.csv`
- `outputs/tables/daily_practice_zone_distribution.csv`
- `outputs/tables/region_practice_zone_distribution.csv`
- `outputs/tables/class_threshold_scenario_comparison.csv` — includes the yellow-or-worse (rapid-cooling threshold) share
- `outputs/tables/observed_assigned_uil_class_comparison.csv` — generated when any UIL class assignments exist
- `outputs/tables/station_rankings_class2_scenario.csv`
- `outputs/tables/station_rankings_class3_scenario.csv`
- `outputs/tables/station_rankings_assigned_uil_class.csv` — generated when any UIL class assignments exist
- `outputs/tables/station_quality_flags.csv`
- `outputs/tables/raw_vs_screened_sensitivity.csv`

## 1. Put the cleaned CSV in the data folder

Copy your cleaned file into this folder:

`data/WBGT+HEAT_cleaned_excluding_32.803272_-96.841213.csv.gz`

The script also accepts a normal `.csv` file if you pass its path with `--input`. A 708-station blank assignment template is included at `data/station_classes_template.csv`; the program creates the working `data/station_classes.csv` file on its first run.

## 2. Run it on Windows

Install Python 3.11 or newer. Then double-click `run_windows.bat`. It creates a virtual environment, installs the required packages, runs the analysis, and opens the HTML report.

Or run these commands from this project folder:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python analyze_wbgt.py --input "data\WBGT+HEAT_cleaned_excluding_32.803272_-96.841213.csv.gz" --output "outputs" --class-file "data\station_classes.csv"
```

Open `outputs/wbgt_report.html` in a browser. The charts are embedded in the HTML file; no Streamlit server is needed. The analysis was tested against the current 5-million-row file; allow about 2 GB of available RAM.

## 3. Assign each station to UIL Class 2 or Class 3

On the first run, the program creates `data/station_classes.csv`. It contains one row per station, its coordinates, its THSADA Region, and an empty `UIL_Class` column.

Fill `UIL_Class` with `2` or `3` for every station, using the official UIL WBGT Classification Map. Save the file and rerun the script. The report then adds the observed mixed-class comparison for the stations assigned.

**Important:** THSADA Region and UIL WBGT Class are different classifications. The script does not assume that Region 1, 2, etc. correspond to UIL Class 2 or 3. It will not silently guess a station's UIL class. Do not quote a full statewide mixed-class result until all stations have a verified class assignment (the report displays assignment coverage).

Reference map: https://www.uiltexas.org/files/health/WBGTMap.jpg

## Analysis definitions

The current cleaned export contains 5,007,256 observations from May 1 through September 30, 2026, at 708 station IDs. The generated report will therefore show May–September, not October.

- The source field `ObservedAt` is treated as the local time field, and all time-of-day charts use that clock. `ObservedAtUtc` is not used to derive the local time again.
- Each hourly station reading is the mean of the valid 30-minute WBGT observations for that station and clock hour.
- The practice window is 3:00–6:00 p.m. Central, consisting of the 3 p.m., 4 p.m., and 5 p.m. hourly bins.
- The default practice analysis uses Monday–Friday as a proxy for school days. It does not have a school holiday calendar.
- Complete practice station-days require all three hourly bins. Days with missing practice-hour data are not included in the day-level percentages.
- Primary charts exclude numeric WBGT readings below 0°F or above 110°F. These are configurable screening bounds, not UIL policy thresholds. Readings below 40°F are retained unless they are negative; cooler overnight readings may be legitimate. The source file is never edited. `raw_vs_screened_sensitivity.csv` compares practice-window percentages using all numeric WBGT readings without this screen.
- UIL policy becomes mandatory August 1, 2026. The script displays all available months, and does not invent a month if the source data do not contain it.
- UIL activity zones are based on WBGT, not Heat Index. The five zones are Green, Yellow, Orange, Red, and Black. Yellow or worse is reported as a proxy for reaching the mandatory rapid-cooling-zone threshold: 79.7°F for Class 2 and 82.0°F for Class 3.

## UIL thresholds used

Class 2:
- Green: WBGT < 79.7°F
- Yellow: 79.7°F to < 84.7°F
- Orange: 84.7°F to < 87.7°F
- Red: 87.7°F to < 89.8°F
- Black: ≥ 89.8°F

Class 3:
- Green: WBGT < 82.0°F
- Yellow: 82.0°F to < 87.0°F
- Orange: 87.0°F to < 90.1°F
- Red: 90.1°F to < 92.1°F
- Black: ≥ 92.1°F

## Limitations to keep in mind

This dataset contains environmental readings, not practice logs. It cannot tell us whether a specific team practiced, whether a coach shortened a practice, what equipment athletes wore, whether rest breaks were taken, or whether a contest was modified. UIL practice restrictions do not apply to competitions in the same way; contests have separate guidance, including rapid-cooling-zone requirements at the yellow thresholds. The official UIL plan also calls for a WBGT reading within 15 minutes before practice; a half-hourly export cannot necessarily verify that specific pre-practice timing requirement.

Official policy references:
- UIL 2026–2027 Required Plan: https://www.uiltexas.org/health/info/heat-stress-and-athletic-participation
- Perry Weather Texas UIL policy guide: https://perryweather.com/texas-uil-weather-policy-guide/
- UIL WBGT classification map: https://www.uiltexas.org/files/health/WBGTMap.jpg
- UIL WBGT activity chart: https://www.uiltexas.org/files/athletics/25-26WBGTChart.png
