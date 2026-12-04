# Texas_WBGT

Code folder is analysis before the cleaned data. 

sample_output folder is analysis after cleaning data of the irregularity at:
Latitude: 32.803272
Longitude: -96.841213
Assigned Region: 5
First Excel/CSV Row: 3321264
Total Observations: 6,333

NOTE: all the observations are inside wbgt_report.html 


## Repository layout (added Dec 2026)

- `analysis_code/` – cleaned-data analysis script (`analyze_wbgt.py`); its outputs are in `sample_output/`.
- `notebooks/` – XGBoost 1-hour forecast error analysis (Step 3, with a reference run and its result tables in `step3_reference_tables/`) and the exploratory patterns notebook.
- `analysis/patterns/` – pattern findings (`FINDINGS.md`), charts and tables.
- `analysis/meeting_figures/` – figures for the advisor meeting, built only from the saved tables above (`python analysis/meeting_figures/make_meeting_figures.py`, run from the repo root).
- `analysis/advisor_meeting_talking_points.md` – summary of methods, results and open questions.

The raw and cleaned data (about 57 MB compressed) are not in the repository.
