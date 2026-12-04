@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    py -3 -m venv .venv
    if errorlevel 1 (
        echo Could not create the virtual environment. Install Python 3.11+ and try again.
        pause
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

if not exist "data\WBGT+HEAT_cleaned_excluding_32.803272_-96.841213.csv.gz" (
    echo.
    echo Missing cleaned CSV.
    echo Copy WBGT+HEAT_cleaned_excluding_32.803272_-96.841213.csv.gz into the data folder.
    pause
    exit /b 1
)

python analyze_wbgt.py --input "data\WBGT+HEAT_cleaned_excluding_32.803272_-96.841213.csv.gz" --output "outputs" --class-file "data\station_classes.csv"
if errorlevel 1 (
    echo.
    echo Analysis ended with an error. Read the message above.
    pause
    exit /b 1
)

start "" "%CD%\outputs\wbgt_report.html"
echo.
echo Done. The report is in outputs\wbgt_report.html
pause
