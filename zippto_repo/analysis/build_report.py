"""Build report/report.pdf from the outputs. Usage: python analysis/analysis.py && python analysis/build_report.py"""
import base64, html, io, json, re
import duckdb, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from playwright.sync_api import sync_playwright

R = json.load(open("out/summary.json"))
read = lambda n: pd.read_csv(f"out/{n}.csv", index_col=0)

def table(df, fmt="{:,.2f}", index=True):
    return df.to_html(index=index, border=0, float_format=lambda v: fmt.format(v), justify="left")

def img(fig):
    b = io.BytesIO(); fig.savefig(b, format="png", dpi=170, bbox_inches="tight"); plt.close(fig)
    return f'<img src="data:image/png;base64,{base64.b64encode(b.getvalue()).decode()}">'

# ---- charts
w = read("experiment_weekly")
fig, ax = plt.subplots(figsize=(7, 2.6))
x = range(1, 9)
ax.errorbar(x, w["diff"], yerr=[w["diff"] - w.ci_low, w.ci_high - w["diff"]], marker="o", capsize=3, color="#2b5fab")
ax.axhline(0, color="grey", lw=.8); ax.set_xlabel("Week since launch"); ax.set_ylabel("Extra night orders per user")
ax.set_title("Free delivery effect by week (95% CI)")
c_novelty = img(fig)
cb = read("margin_by_city_band").reset_index()
piv = cb.pivot(index="city", columns="band", values="margin")[["day", "night"]]
ax = piv.plot.bar(figsize=(7, 2.6), rot=0, color=["#9bb8de", "#c0392b"])
ax.axhline(0, color="grey", lw=.8); ax.set_ylabel("₹ per order"); ax.set_xlabel(""); ax.set_title("Contribution margin per order")
c_city = img(ax.figure)

# ---- data quality, counted from the data
con = duckdb.connect(); con.execute(open("sql/01_clean.sql").read())
one = lambda q: con.execute(q).fetchone()[0]
raw, dedup, final = one("select count(*) from raw"), one("select count(*) from dedup"), one("select count(*) from orders")
utc = one("select count(*) from raw where ends_with(created_at,'Z')")
spell = one("select count(*) from raw where city not in ('Bengaluru','Mumbai','Gurugram','Hyderabad')")
test_raw, test = one("select count(*) from raw where is_test"), one("select count(*) from dedup where is_test")
ref_raw, ref = one("select count(*) from raw where status='REFUNDED'"), one("select count(*) from dedup where status='REFUNDED' and not is_test")
canc = one("select count(*) from dedup where status='CANCELLED' and not is_test")
assert dedup - test - ref - canc == final
dq = pd.DataFrame([
    ["City spelled 13 ways (Bombay, BLR, Gurgaon, Hyd, lower case)", spell, "Mapped to 4 names"],
    ["legacy_pos stamps in UTC, app stamps in IST", utc, "UTC + 5:30. Without this, night/day is wrong"],
    ["Duplicate rows (copies differ in time format or city spelling)", raw - dedup, "Standardise first, then keep one per order_id and status"],
    ["Test orders (customer C_TEST_QA, ₹1)", test_raw, f"Removed ({test:,} left after de-duplication)"],
    ["Refunds stored as negative rows, order_id ending -R", ref_raw, "Linked to original order; not counted as orders"],
    ["Cancelled orders (not an error)", canc, "Excluded: delivered orders only"],
], columns=["Issue", "Rows affected", "Fix"])
steps = pd.DataFrame([["Raw rows", raw], ["After removing duplicates", dedup], ["After removing test orders", dedup - test],
                      ["After moving refunds to their orders", dedup - test - ref], ["After removing cancelled: final", final]],
                     columns=["Step", "Rows"])

# ---- 12 questions with their SQL
answers = [
 f"{final:,}",
 "Bengaluru ₹3,21,23,772; Mumbai ₹2,91,64,027; Gurugram ₹1,70,17,373; Hyderabad ₹1,68,15,853",
 "16.89%", "Night ₹475.08; day ₹575.30", "Night 80.31%; day 66.58%", "Night −₹21.52; day ₹97.17",
 "Hyderabad (−₹52.14)", "85.72% (7,687 of 8,968)", "Night 2.719%; day 1.810%", "3,702", "102,224",
 "Free 0.7467; control 0.6501; lift +14.85%"]
sql = open("sql/02_questions.sql").read()
blocks = re.split(r"(?m)^-- Q(\d+).*$", sql)
queries = {int(blocks[i]): blocks[i+1].strip() for i in range(1, len(blocks), 2)}
# check every headline answer against a fresh run of its query
def run(i): return con.execute(queries[i]).df()
assert run(1).iloc[0, 0] == 316981 and run(3).night_share_pct[0] == 16.89 and run(10).iloc[0, 0] == 3702
assert list(run(6).margin_per_order) == [97.17, -21.52] and run(8).repeat_pct[0] == 85.72 and run(11).iloc[0, 0] == 102224
assert list(run(12).per_user) == [0.6501, 0.7467] and list(run(4).aov) == [575.3, 475.08]
assert list(run(5).on_time_pct) == [66.58, 80.31] and run(7).city[0] == "Hyderabad"
qa = "".join(f"<div class='q'><p><b>Q{i}. {html.escape(a)}</b></p><pre>{html.escape(queries[i])}</pre></div>" for i, a in enumerate(answers, 1))

eff = read("experiment_effects").reset_index()
eff["95% CI of difference"] = eff.apply(lambda r: f"{r.ci_low:+.4g} to {r.ci_high:+.4g}", axis=1)
eff["p"] = eff.p.map(lambda v: "<0.001" if v < .001 else f"{v:.3f}")
eff = eff[["metric", "control", "free", "diff", "95% CI of difference", "p"]]
bal = read("balance_check").reset_index()[["metric", "control", "free", "p"]]
sc = read("scenario_fee_for_all").reset_index()
fc = read("forecast").reset_index()
fc["week"] = [i // 7 + 1 for i in range(len(fc))]
fcw = fc.groupby("week").agg(starts=("day", "first"), forecast=("forecast", "sum")).reset_index()
bonus = read("bonus_day_orders").reset_index()

memo = f"""
<h1>CFO memo: night delivery</h1>
<p class="sub">Zippto Night Owl · 28 Sep to 22 Nov 2026 (8 weeks) · delivered orders</p>
<h2>Decision</h2>
<p><b>Do not continue night delivery as it runs today.</b></p>
<ol>
<li><b>End free night delivery now</b> and charge ₹25 to everyone.</li>
<li><b>Keep Bengaluru and Mumbai</b> open at night.</li>
<li><b>Cut Gurugram and Hyderabad from 4 night stores to 2 each</b>, as an 8-week test. Close night delivery there if they still lose.</li>
</ol>
<h2>Evidence</h2>
<p><b>1. Nights lose money.</b> Each night order loses ₹21.52; each day order makes ₹97.17. The night loss was
₹6.3 lakh in 8 weeks, about ₹41 lakh a year at this rate. A night order brings ₹113.71 and costs ₹58 rider,
₹7 packaging and ₹70.23 store.</p>
<p><b>2. Free delivery does not build a lasting habit.</b> Night orders per user rose 14.9%, but the gain fell from
+37% in week 1 to 0% in week 8. It did not bring more users to night ordering (21.5% vs 21.2%). It cost
₹7.47 of margin per user overall (95% CI ₹1.16 to ₹13.77).</p>
<p><b>3. The loss depends on orders per store.</b> With the fee, a store needs about 37 orders a night to break even.
Bengaluru has about 42 and Mumbai 36; Gurugram and Hyderabad have about 21.</p>
<h2>Expected result (per 8 weeks, before refunds)</h2>
<p>Today: −₹6.3 lakh. Fee for all, same stores: −₹3.7 lakh. This plan: about +₹1.5 lakh.</p>
<h2>Risks</h2>
<ul>
<li><b>The plan is not safely profitable.</b> Night refunds (₹12.92 an order) are outside the margin formula. Including
them, the plan still loses about ₹2 lakh per 8 weeks.</li>
<li><b>Demand may not move to the remaining stores.</b> Gurugram needs to keep 88% of orders and Hyderabad 84%.
The data has no store locations, so check delivery distance first.</li>
<li><b>Short history.</b> 8 weeks, no festive or seasonal cycle, and only the fee was tested, not night delivery itself.</li>
<li><b>Speed.</b> Night delivery averages 12.5 minutes against 9.1 by day. It looks more on-time (80% vs 67%)
only because it promises 15 minutes instead of 10.</li>
</ul>
<p><b>Review in 8 weeks:</b> margin per night order after refunds, orders per store-night, and share of orders kept.</p>
"""

body = f"""<div class="memo">{memo}</div>
<h1>1. Data quality (M1)</h1>{table(dq, "{:,.0f}", False)}<h3>Counts before and after</h3>{table(steps, "{:,.0f}", False)}

<h1>2. Unit economics (M2)</h1>
<p>Margin = 22% × (GMV − discount) + delivery fee − rider cost by hour − ₹7 packaging − store cost.
Store cost is ₹2,300 per night-enabled store per night ({R['store_nights']} store-nights), shared over that store-night's orders.
No store-night was empty.</p>
<h3>By hour band (since launch, ₹ per order)</h3>{table(read('margin_by_hour_band').reset_index(), index=False)}
<h3>By city and night/day</h3>{table(read('margin_by_city_band').reset_index(), index=False)}{c_city}
<p><b>Night orders are not margin-positive.</b> Before store cost they make ₹48.71; store cost is ₹70.23.
Deducting refunded GMV in full moves night to −₹{-R['night_margin_after_refunds']:.2f} and day to ₹{R['day_margin_after_refunds']:.2f}.</p>
<h3>Scenario: everyone pays the fee</h3>
<p>Demand is taken from the control group and scaled to all users. Totals are for 8 weeks.</p>{table(sc, index=False)}
<p>The plan's 2-store cities assume all orders move to the remaining stores. This is untested.</p>

<h1>3. The 12 questions (M3)</h1>
<p>Run after <code>sql/01_clean.sql</code>. Night = 00:00–04:00 IST; since launch = from 28 Sep 2026 00:00 IST.</p>{qa}

<h1>4. Experiment readout (M4)</h1>
<h3>Randomisation check</h3>
<p>{R['users_control']:,} control and {R['users_free']:,} free-delivery users. Sample ratio p = {R['srm_p']:.2f};
city mix p = {R['city_balance_p']:.2f}. No significant difference before launch, so the split looks random.</p>{table(bal, "{:,.3f}", False)}
<h3>Effects since launch (8 weeks, every assigned user counted)</h3>{table(eff, "{:,.4f}", False)}
<p>Welch t-tests. Per-order metrics use customer-clustered standard errors. Margins here exclude store cost, which is
fixed per night and shared by both groups.</p>
<h3>Novelty effect</h3>{c_novelty}
<p>The lift shrinks by {-R['novelty_slope']:.4f} orders per user each week (95% CI {-R['novelty_ci'][1]:.4f} to {-R['novelty_ci'][0]:.4f};
linear trend, clustered by user). In week 8 there is no detectable lift.</p>
<h3>Could the result be wrong?</h3>
<p>Both groups share the same stores and riders, so extra free-group orders may affect control users. Eight weeks may miss
a slower habit effect. Several metrics were tested without a multiple-comparison correction; the total-margin result
(p = 0.02) is the weakest of the findings used.</p>

<h1>5. Bonus analyses</h1>
<h3>Do night users order more in the day?</h3>
<p>Day orders per user per week, before and after launch:</p>{table(bonus, "{:,.4f}", False)}
<p>No. Night users' day orders were flat. These groups chose themselves, so this is a comparison, not proof. The
randomised comparison also shows no significant effect of free delivery on day orders (+1.0%, p = 0.28).</p>
<h3>4-week night demand forecast (with the fee, all users)</h3>
<p>Log-linear model with weekday and trend, fitted on control-group days. Error on the last 14 days (MAPE):
{R['forecast_mape']['weekday + trend']:.1f}%, against {R['forecast_mape']['weekday only']:.1f}% without trend.</p>{table(fcw, "{:,.0f}", False)}
<h3>Ask the data</h3><p>The dashboard has a keyword-based question box. It does not use an AI model.</p>

<h1>6. AI judgment (M7)</h1>
<p><b>Where AI helped:</b> Claude (an AI model) wrote the cleaning SQL, the 12 queries, the statistical analysis,
the dashboard and the draft of this report, including the recommendation.</p>
<p><b>Checks run on its work:</b></p>
<ul>
<li>Row counts reconcile from {raw:,} raw to {final:,} final, and final order IDs are unique.</li>
<li>All {ref:,} refunds match a delivered order.</li>
<li>Headline answers are re-run from the SQL when this report is built, and the build stops if they differ.</li>
<li>The dashboard's night figures (29,343 orders, −₹21.52, 85.7% repeat, 80.3% on-time) match the SQL.</li>
<li>Removing only exact duplicate rows finds 1,133; standardising time and city first finds 3,702.</li>
</ul>
<p><b>One place it was wrong:</b> its first reading was that night looked more on-time <i>partly</i> because night promises
15 minutes. Checking actual times showed night is slower (12.5 vs 9.1 minutes). Within 10 minutes, night delivers
{R['within_10_min']['night']:.0f}% of orders and day {R['within_10_min']['day']:.0f}%. The whole on-time advantage comes from the longer promise.</p>
"""
css = """body{font:10.5pt/1.38 'DejaVu Sans',Arial,sans-serif;color:#1c1c1c}h1{font-size:16pt;color:#1f3f73;margin:14px 0 6px}
h2{font-size:12pt;margin:9px 0 3px}h3{font-size:11pt;margin:10px 0 4px}p{margin:4px 0}ul,ol{margin:3px 0;padding-left:20px}
.sub{color:#555}.memo{page-break-after:always;font-size:10pt}table{border-collapse:collapse;width:100%;font-size:8pt;margin:4px 0}
th,td{border:1px solid #bbb;padding:2px 4px;text-align:left;vertical-align:top}th{background:#e8eef7}
pre{font-size:7.5pt;background:#f4f4f4;padding:5px;white-space:pre-wrap;margin:2px 0}.q{page-break-inside:avoid}img{max-width:100%}"""
open("report/report.html", "w").write(f"<!doctype html><meta charset='utf-8'><style>{css}</style>{body}")
with sync_playwright() as p:
    b = p.chromium.launch(); g = b.new_page(); g.set_content(open("report/report.html").read())
    g.pdf(path="report/report.pdf", format="A4", margin=dict(top="14mm", bottom="14mm", left="15mm", right="15mm"), print_background=True)
    b.close()
print("report/report.pdf written")
