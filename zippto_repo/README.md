# Zippto Night Owl

Are late-night (00:00-04:00 IST) orders making or losing money?

**Answer:** losing. A night order loses ₹21.52; a day order makes ₹97.17. See the
[report and CFO memo](report/report.pdf).

## Run
```
pip install -r requirements.txt -r requirements-analysis.txt
playwright install chromium
python run.py                        # downloads data, cleans it, answers the 12 questions
python analysis/analysis.py          # margins, experiment, bonus
python analysis/build_dashboard_data.py
python analysis/build_report.py
streamlit run dashboard/app.py
```

## Files
- `sql/`: cleaning and the 12 queries
- `analysis/`: unit economics, experiment, forecast, report builder
- `dashboard/`: Streamlit app and its compact order file
- `report/report.pdf`: report with CFO memo
- `out/`: result tables

Built with AI assistance (Claude); see section 6 of the report.
