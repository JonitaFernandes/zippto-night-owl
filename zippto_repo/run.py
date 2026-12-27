"""Run cleaning and the 12 questions. Usage: python run.py (downloads the dataset if data/ is missing)."""
import io, os, urllib.request, zipfile
import duckdb

URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip"
if not os.path.exists("data/orders.csv"):
    zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(URL).read())).extractall("data")

con = duckdb.connect()
con.execute(open("sql/01_clean.sql").read())
for q in duckdb.extract_statements(open("sql/02_questions.sql").read()):
    print("\n" + q.query.strip().splitlines()[0])
    print(con.execute(q).df().to_string(index=False))
