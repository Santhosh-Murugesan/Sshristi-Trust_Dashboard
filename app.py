
"""
Centre, Location & Programme Performance Dashboard (simple view for Trust Admins)
Shows: New admissions, Dropouts and Mainstreamed students.

Run:  streamlit run app_simple.py
"""
import re

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_gsheets import GSheetsConnection

# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------
# Leave as "" if the sheet link is already in .streamlit/secrets.toml
SHEET_URL = "https://docs.google.com/spreadsheets/d/1BTljvMyFoV_vs8VoNF_ntOS1neCYgoinWSPMWaCjrws/edit?usp=sharing"

GREEN, RED, AMBER = "#16A34A", "#DC2626", "#F59E0B"
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

st.set_page_config(page_title="Performance Dashboard", page_icon="📊", layout="wide")
st.markdown(
    """
    <style>
    .block-container {padding-top: 1.5rem;}
    div[data-testid="stMetric"] {
        background: #F8FAFC; border: 1px solid #E2E8F0;
        border-radius: 14px; padding: 16px 18px;
    }
    div[data-testid="stMetricValue"] {font-size: 2.2rem;}
    .stTabs [data-baseweb="tab"] {font-size: 1.05rem; font-weight: 600;}
    </style>
    """,
    unsafe_allow_html=True,
)

# Sheet column title (letters/numbers only, lowercase) -> internal name
COLMAP = {
    "timestamp": "timestamp",
    "centername": "center",
    "centrename": "center",
    "centerlocation": "location",
    "centrelocation": "location",
    "programmename": "programme",
    "programname": "programme",
    "class": "class",
    "month": "month", "year": "year",
    "noofgirlsdropouts": "drop_girls", "noofboysdropouts": "drop_boys",
    "noofgirlsmainstream": "ms_girls", "noofboysmainstream": "ms_boys",
    "newadmissionofgirls": "new_girls", "newadmissionofboys": "new_boys",
    "noofgirls": "girls", "noofboys": "boys",
    "bfgirls": "bf_girls", "bfboys": "bf_boys",
}
NUMERIC = ["drop_girls", "drop_boys", "ms_girls", "ms_boys", "new_girls",
           "new_boys", "girls", "boys", "bf_girls", "bf_boys"]
KEYS = ["programme", "center", "location", "class"]


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


# ----------------------------------------------------------------------------
# Load data
# ----------------------------------------------------------------------------
@st.cache_data(ttl=300, show_spinner="Loading latest data…")
def load_data():
    conn = st.connection("gsheets", type=GSheetsConnection)
    raw = conn.read(spreadsheet=SHEET_URL, ttl=0) if SHEET_URL else conn.read(ttl=0)
    raw = raw.dropna(how="all")
    df = raw.rename(columns={c: COLMAP.get(norm(c), c) for c in raw.columns})

    for c in NUMERIC:
        if c not in df.columns:
            df[c] = 0
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    for c in ["programme", "center", "location", "class", "month"]:
        if c not in df.columns:
            df[c] = "Unknown"
        df[c] = df[c].astype(str).str.strip().replace({"": "Unknown", "nan": "Unknown"})

    df["timestamp"] = pd.to_datetime(df.get("timestamp"), errors="coerce")
    if "year" not in df.columns:
        df["year"] = df["timestamp"].dt.year
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    df["year"] = df["year"].fillna(df["timestamp"].dt.year).fillna(pd.Timestamp.today().year).astype(int)

    df["month"] = df["month"].str.title()
    df["month_num"] = df["month"].map({m: i + 1 for i, m in enumerate(MONTHS)})
    df = df.dropna(subset=["month_num"])
    df["period"] = pd.to_datetime(dict(year=df["year"], month=df["month_num"].astype(int), day=1))

    # If a class was reported twice for a month, keep the latest report
    df = df.sort_values("timestamp").drop_duplicates(subset=KEYS + ["period"], keep="last")

    df["admissions"] = df["new_girls"] + df["new_boys"]
    df["dropouts"] = df["drop_girls"] + df["drop_boys"]
    df["mainstream"] = df["ms_girls"] + df["ms_boys"]
    df["students"] = df["girls"] + df["boys"]
    df["start_students"] = df["bf_girls"] + df["bf_boys"]
    return df.reset_index(drop=True)


def summarize(df, by):
    """One row per centre / location / programme with simple totals."""
    latest = df.loc[df.groupby(KEYS)["period"].idxmax()]
    now = latest.groupby(by)["students"].sum().rename("students")
    flows = df.groupby(by).agg(
        admissions=("admissions", "sum"), dropouts=("dropouts", "sum"),
        mainstream=("mainstream", "sum"), start=("start_students", "sum"))
    out = flows.join(now, how="outer").fillna(0).reset_index()
    out["dropout_rate"] = np.where(out["start"] > 0, out["dropouts"] / out["start"] * 100, 0).round(1)
    return out


def grouped_chart(t, name_col, title):
    t = t.sort_values("admissions", ascending=False)
    long = t.melt(id_vars=name_col, value_vars=["admissions", "dropouts", "mainstream"],
                  var_name="What", value_name="Students")
    long["What"] = long["What"].map({"admissions": "New admissions",
                                     "dropouts": "Dropouts", "mainstream": "Mainstreamed"})
    fig = px.bar(long, x=name_col, y="Students", color="What", barmode="group", text="Students",
                 color_discrete_map={"New admissions": GREEN, "Dropouts": RED, "Mainstreamed": AMBER},
                 title=title)
    fig.update_traces(textposition="outside")
    fig.update_layout(template="plotly_white", height=430, xaxis_title=None, yaxis_title="Number of students",
                      legend_title=None, legend=dict(orientation="h", y=1.12, x=0),
                      margin=dict(l=10, r=10, t=70, b=10))
    return fig


def show_table(t, name_col, label):
    cols = [name_col, "students", "admissions", "dropouts", "mainstream", "dropout_rate"]
    nice = t[cols].sort_values("admissions", ascending=False).rename(columns={
        name_col: label, "students": "Students now", "admissions": "New admissions",
        "dropouts": "Dropouts", "mainstream": "Mainstreamed", "dropout_rate": "Dropout %"})
    for c in ["Students now", "New admissions", "Dropouts", "Mainstreamed"]:
        nice[c] = nice[c].astype(int)
    st.dataframe(nice, hide_index=True, use_container_width=True,
                 column_config={"Dropout %": st.column_config.NumberColumn(
                     format="%.1f%%", help="Dropouts as a share of students at the start of the month")})


def highlights(t, name_col):
    """Three plain-language call-outs."""
    c1, c2, c3 = st.columns(3)
    if t["admissions"].max() > 0:
        r = t.loc[t["admissions"].idxmax()]
        c1.success(f"**Most new admissions**\n\n{r[name_col]}: {int(r['admissions'])} students")
    else:
        c1.info("**No new admissions reported**")
    if t["dropouts"].max() > 0:
        r = t.loc[t["dropouts"].idxmax()]
        c2.error(f"**Most dropouts (needs attention)**\n\n{r[name_col]}: {int(r['dropouts'])} students")
    else:
        c2.success("**No dropouts reported** 🎉")
    if t["mainstream"].max() > 0:
        r = t.loc[t["mainstream"].idxmax()]
        c3.warning(f"**Most moved to regular school**\n\n{r[name_col]}: {int(r['mainstream'])} students")
    else:
        c3.info("**No students moved to regular school**")


def section(d, by, label, chart_title, inner_by, inner_label, pick_label, key):
    """A full tab: call-outs, chart, table and a 'look inside' drill-down."""
    t = summarize(d, by)
    highlights(t, by)
    st.plotly_chart(grouped_chart(t, by, chart_title), use_container_width=True)
    show_table(t, by, label)

    st.markdown(f"#### Look inside one {pick_label}")
    pick = st.selectbox(f"Choose a {pick_label}", sorted(d[by].unique()), key=key)
    inner = summarize(d[d[by] == pick], inner_by)
    show_table(inner, inner_by, inner_label)


# ----------------------------------------------------------------------------
# Page
# ----------------------------------------------------------------------------
st.title("📊 Sshristi Trust Dashboard")
st.caption("How many students joined, left, or moved to regular school. Numbers come from the monthly class reports.")

try:
    data = load_data()
except Exception as e:  # noqa: BLE001
    st.error(f"Could not load the data. Please check the Google Sheet link and sharing settings.\n\nDetails: {e}")
    st.stop()
if data.empty:
    st.warning("No reports have been submitted yet.")
    st.stop()

# Simple filters at the top
f1, f2, f3 = st.columns([1, 1, 1])
year_opts = ["All years"] + [str(y) for y in sorted(data["year"].unique(), reverse=True)]
year_sel = f1.selectbox("Year", year_opts)
d = data if year_sel == "All years" else data[data["year"] == int(year_sel)]
month_opts = ["All months"] + [m for m in MONTHS if m in d["month"].unique()]
month_sel = f2.selectbox("Month", month_opts)
if month_sel != "All months":
    d = d[d["month"] == month_sel]
f3.write("")
if f3.button("🔄 Get latest data", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

if d.empty:
    st.info("No reports for this selection.")
    st.stop()

scope = f"{month_sel}, {year_sel}".replace("All months", "all months").replace("All years", "all years")
st.caption(f"Showing: **{scope}** · {len(d)} class reports from {d['center'].nunique()} centres "
           f"in {d['location'].nunique()} locations")

# Big numbers
tot = summarize(d.assign(_a="All"), "_a").iloc[0]
m1, m2, m3, m4 = st.columns(4)
m1.metric("👩‍🎓 Students now", f"{int(tot.students):,}")
m2.metric("🟢 New admissions", f"{int(tot.admissions):,}")
m3.metric("🔴 Dropouts", f"{int(tot.dropouts):,}")
m4.metric("🟡 Moved to regular school", f"{int(tot.mainstream):,}")

st.write("")
tab_l, tab_c, tab_p, tab_t = st.tabs(["🗺️ Summary", "📍 By Centre", "🎓 By Programme", "📅 Month by Month"])

with tab_l:
    section(d, "location", "Location", "New admissions, dropouts and mainstreamed students by location",
            "center", "Centre", "location", "pick_location")

with tab_c:
    section(d, "center", "Centre", "New admissions, dropouts and mainstreamed students by centre",
            "programme", "Programme", "centre", "pick_center")

with tab_p:
    section(d, "programme", "Programme", "New admissions, dropouts and mainstreamed students by programme",
            "center", "Centre", "programme", "pick_prog")

with tab_t:
    st.write("See how things change from month to month. Use the boxes to focus on one centre, location or programme.")
    t1, t2, t3 = st.columns(3)
    c_sel = t1.selectbox("Centre", ["All centres"] + sorted(data["center"].unique()))
    l_sel = t2.selectbox("Location", ["All locations"] + sorted(data["location"].unique()))
    p_sel = t3.selectbox("Programme", ["All programmes"] + sorted(data["programme"].unique()))
    td = data if year_sel == "All years" else data[data["year"] == int(year_sel)]
    if c_sel != "All centres":
        td = td[td["center"] == c_sel]
    if l_sel != "All locations":
        td = td[td["location"] == l_sel]
    if p_sel != "All programmes":
        td = td[td["programme"] == p_sel]

    if td.empty:
        st.info("No reports for this selection.")
    else:
        mt = td.groupby("period").agg(admissions=("admissions", "sum"), dropouts=("dropouts", "sum"),
                                      mainstream=("mainstream", "sum")).reset_index()
        mt["Month"] = mt["period"].dt.strftime("%b %Y")
        long = mt.melt(id_vars=["period", "Month"], value_vars=["admissions", "dropouts", "mainstream"],
                       var_name="What", value_name="Students")
        long["What"] = long["What"].map({"admissions": "New admissions", "dropouts": "Dropouts",
                                         "mainstream": "Mainstreamed"})
        fig = px.line(long, x="Month", y="Students", color="What", markers=True, text="Students",
                      color_discrete_map={"New admissions": GREEN, "Dropouts": RED, "Mainstreamed": AMBER},
                      category_orders={"Month": mt["Month"].tolist()},
                      title="Monthly new admissions, dropouts and mainstreamed students")
        fig.update_traces(textposition="top center")
        fig.update_layout(template="plotly_white", height=420, xaxis_title=None,
                          yaxis_title="Number of students", legend_title=None,
                          legend=dict(orientation="h", y=1.12, x=0), margin=dict(l=10, r=10, t=70, b=10))
        st.plotly_chart(fig, use_container_width=True)

with st.expander("ℹ️ How to read this dashboard"):
    st.markdown(
        """
- **Centre:** the centre name (for example SLC or Ladli).
- **Location:** the place where the centre runs (for example Kishangarh).
- **Programme:** the programme being run (for example Foundational Learning).
- **Students now:** students in each class as of its latest monthly report.
- **New admissions:** students who joined during the selected period.
- **Dropouts:** students who left.
- **Mainstreamed / Moved to regular school:** students who moved on to regular formal schooling. This is a positive outcome.
- **Dropout %:** dropouts compared with the students at the start of the month. Lower is better.
        """
    )
