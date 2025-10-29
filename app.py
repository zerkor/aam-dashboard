# dashboard_kpi.py — v2.2 (strict CdC) : jamais 0h
import streamlit as st
import pandas as pd
import plotly.express as px
import re, sys, csv
from io import StringIO
from pathlib import Path
from datetime import datetime, date

st.set_page_config(page_title="AAM — Dashboard Temps & KPI", layout="wide")

# ----- UI/Theme
st.markdown("""
<style>
.kpi-card{border-radius:16px;padding:18px 20px;box-shadow:0 8px 24px rgba(0,0,0,0.08);
background:linear-gradient(135deg, rgba(137,92,241,0.10), rgba(255,255,255,0.9));backdrop-filter:blur(6px)}
.kpi-title{font-size:.9rem;color:#6b7280;margin-bottom:6px}.kpi-value{font-size:1.6rem;font-weight:700}
.stProgress>div>div>div>div{border-radius:999px}
.small{color:#6b7280;font-size:.85rem}
</style>
""", unsafe_allow_html=True)

st.title("⚡ AAM — Dashboard Temps & KPI (v2.2)")

# ----- Helpers
def find_col(df, candidates):
    m = {c.lower().strip(): c for c in df.columns}
    for cand in candidates:
        if cand in m: return m[cand]
    for c in df.columns:
        lc = c.lower()
        if any(cand in lc for cand in candidates): return c
    return None

def parse_duration_to_hours(x):
    if pd.isna(x): return 0.0
    s = str(x).strip().lower().replace(",", ".")
    m = re.match(r"^(\d+):(\d{1,2})(?::(\d{1,2}))?$", s)
    if m:
        h = int(m.group(1)); mn = int(m.group(2)); sec = int(m.group(3) or 0)
        return h + mn/60 + sec/3600
    m = re.match(r"^(\d+)\s*h(?:\s*(\d+)\s*m?)?$", s)
    if m: return int(m.group(1)) + (int(m.group(2)) if m.group(2) else 0)/60
    m = re.match(r"^(\d+)\s*m(in)?$", s)
    if m: return int(m.group(1))/60
    try: v=float(s); return v if v<=24 else v/60
    except: return 0.0

def smart_read(uploaded):
    name = getattr(uploaded, "name", "")
    if name.lower().endswith((".xlsx",".xls")):
        return pd.read_excel(uploaded)
    raw = uploaded.getvalue()
    # encodage robuste
    for enc in ("utf-8","latin-1","cp1252"):
        try:
            txt = raw.decode(enc, errors="ignore")
            break
        except: txt = None
    if not txt: txt = raw.decode("latin-1","ignore")
    # séparateur
    try:
        dialect = csv.Sniffer().sniff(txt[:50000], delimiters=[",",";","\t","|"])
        sep = dialect.delimiter
    except:
        counts = {d: txt.count(d) for d in [",",";","\t","|"]}
        sep = max(counts, key=counts.get)
    return pd.read_csv(StringIO(txt), sep=sep, engine="python")

def ensure_session():
    if "hours_map" not in st.session_state:
        st.session_state.hours_map = {}
    if "hours_applied" not in st.session_state:
        st.session_state.hours_applied = False

ensure_session()

# ----- Upload
st.sidebar.header("1) Fichier")
uploaded = st.sidebar.file_uploader("CSV ou Excel", type=["csv","xlsx","xls"])
if not uploaded:
    st.info("➡️ Charge ton fichier (même sans `date`/`duree`). L’app te demandera les heures si besoin.")
    st.stop()

df_raw = smart_read(uploaded)
if df_raw is None or df_raw.empty:
    st.error("Fichier vide ou illisible.")
    st.stop()

# ----- Auto-detect
date_col   = find_col(df_raw, ["date","day","datetime"])
duree_col  = find_col(df_raw, ["duree","durée","duration","hours","time","minutes"])
soc_col    = find_col(df_raw, ["societe","société","company","entreprise","brand","entity"])
cat_col    = find_col(df_raw, ["categorie","catégorie","category","type","domaine"])
task_col   = find_col(df_raw, ["tache","tâche","task","libelle","libellé","intitule","intitulé","activity"])
proj_col   = find_col(df_raw, ["projet","project","client","dossier"])
user_col   = find_col(df_raw, ["assigne","assigné","owner","user","utilisateur"])
status_col = find_col(df_raw, ["statut","status","etat","state"])
prio_col   = find_col(df_raw, ["priorite","priorité","priority","prio"])
due_col    = find_col(df_raw, ["echeance","échéance","due","deadline","due_date"])
ca_col     = find_col(df_raw, ["ca","revenu","revenue","turnover","amount","montant"])

df = df_raw.copy()

# ----- Dates (force si absentes)
if date_col is None:
    st.warning("Aucune colonne **date** trouvée.")
    default_date = st.date_input("Appliquer cette date à toutes les lignes :", value=date.today())
    df["__date__"] = pd.to_datetime(default_date)
    date_col = "__date__"
else:
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce").fillna(pd.Timestamp(date.today()))

# ----- Heures (mode strict)
if duree_col is None:
    df["__heures__"] = 0.0
else:
    df["__heures__"] = df[duree_col].map(parse_duration_to_hours).fillna(0.0)

# clé de regroupement pour paramétrer les heures
group_candidates = []
if cat_col: group_candidates.append(("Catégorie", cat_col))
if task_col: group_candidates.append(("Tâche", task_col))
if proj_col: group_candidates.append(("Projet/Client", proj_col))
if not group_candidates:
    # crée une pseudo-clé si rien d’exploitable
    df["__gkey__"] = "Ligne"
    group_candidates.append(("Ligne", "__gkey__"))

st.sidebar.header("2) Paramétrage des heures (obligatoire si 0h)")
glabel, gcol = st.sidebar.selectbox(
    "Catégorisation des durées par :", group_candidates, index=0, format_func=lambda x: x[0]
)

default_h = st.sidebar.number_input("Durée par défaut (heures)", min_value=0.0, max_value=24.0, step=0.5, value=1.0)

# tableau d’édition par groupe
groups = sorted(df[gcol].fillna("—").astype(str).unique().tolist())
hours_init = {g: st.session_state.hours_map.get(g, default_h) for g in groups}

st.write("### 🕒 Assigner les heures par", glabel)
edit_df = pd.DataFrame({
    glabel: groups,
    "Heures (h)": [hours_init[g] for g in groups]
})
edited = st.data_editor(edit_df, use_container_width=True, num_rows="fixed", key="editor_hours")

apply_btn = st.button("Appliquer les heures")
if apply_btn:
    # maj session
    st.session_state.hours_map = {row[glabel]: float(row["Heures (h)"] or 0.0) for _, row in edited.iterrows()}
    st.session_state.hours_applied = True
    # applique aux lignes avec 0
    df["__heures__"] = df.apply(
        lambda r: r["__heures__"] if r["__heures__"]>0 else st.session_state.hours_map.get(str(r[gcol]), default_h),
        axis=1
    )

# BLOCKER : on n’autorise pas la suite tant qu’il reste 0h
if float(df["__heures__"].sum()) <= 0:
    st.error("Aucune heure n’a été appliquée. Renseigne des heures ci-dessus puis clique **Appliquer les heures**.")
    st.stop()

# ----- Defaults autres colonnes
if soc_col is None:    df["__societe__"] = "AAM CONSEIL"; soc_col = "__societe__"
if cat_col is None:    df["__categorie__"] = "Non précisé"; cat_col = "__categorie__"
if task_col is None:   df["__tache__"] = "—";               task_col = "__tache__"
if proj_col is None:   df["__projet__"] = "—";              proj_col = "__projet__"
if user_col is None:   df["__user__"] = "Moi";              user_col = "__user__"
if status_col is None: df["__statut__"] = "—";              status_col = "__statut__"
if prio_col is None:   df["__prio__"] = "Moyen";            prio_col = "__prio__"
if due_col is None:    df["__due__"] = pd.NaT;              due_col = "__due__"
else:                   df[due_col] = pd.to_datetime(df[due_col], errors="coerce")
if ca_col is None:     df["__ca__"] = 0.0;                  ca_col = "__ca__"

# ----- Filtres
st.sidebar.header("3) Filtres")
min_d = pd.to_datetime(df[date_col].min()); max_d = pd.to_datetime(df[date_col].max())
start, end = st.sidebar.date_input("Période", value=(min_d.date(), max_d.date()))
mask_date = (df[date_col] >= pd.to_datetime(start)) & (df[date_col] <= pd.to_datetime(end))
df = df.loc[mask_date]

for col,label in [(soc_col,"Sociétés"),(cat_col,"Catégories"),(proj_col,"Projets"),
                  (user_col,"Assignés"),(status_col,"Statuts"),(prio_col,"Priorités")]:
    opts = sorted(df[col].dropna().astype(str).unique().tolist())
    if not opts: continue
    sel = st.sidebar.multiselect(label, options=opts, default=opts, key=f"f_{col}")
    df = df[df[col].astype(str).isin(sel)]

# ----- KPI
total_h   = float(df["__heures__"].sum())
task_cnt  = len(df)
done_cnt  = int(df[status_col].astype(str).str.lower().isin(["done","terminé","termine","clos","closed","fait"]).sum())
done_rate = (done_cnt/task_cnt*100) if task_cnt else 0.0

k1,k2,k3,k4 = st.columns(4)
with k1: st.markdown(f'<div class="kpi-card"><div class="kpi-title">Total heures</div><div class="kpi-value">{total_h:.1f} h</div></div>', unsafe_allow_html=True)
with k2: st.markdown(f'<div class="kpi-card"><div class="kpi-title">Total tâches</div><div class="kpi-value">{task_cnt}</div></div>', unsafe_allow_html=True)
with k3: st.markdown(f'<div class="kpi-card"><div class="kpi-title">Tâches terminées</div><div class="kpi-value">{done_cnt}</div></div>', unsafe_allow_html=True)
with k4: st.markdown(f'<div class="kpi-card"><div class="kpi-title">Taux d’achèvement</div><div class="kpi-value">{done_rate:.1f}%</div></div>', unsafe_allow_html=True)

# ----- Graphes
l,r = st.columns(2)
by_client = df.groupby(proj_col, dropna=False)["__heures__"].sum().reset_index().sort_values("__heures__", ascending=False)
if len(by_client): l.plotly_chart(px.bar(by_client, x=proj_col, y="__heures__", title="Heures par client/structure"), use_container_width=True)

by_cat = df.groupby(cat_col, dropna=False)["__heures__"].sum().reset_index().sort_values("__heures__", ascending=False)
if len(by_cat): r.plotly_chart(px.bar(by_cat, x=cat_col, y="__heures__", title="Heures par catégorie"), use_container_width=True)

df_t = df.set_index(date_col).sort_index()
ts = df_t["__heures__"].resample("W-MON").sum().reset_index()
st.plotly_chart(px.line(ts, x=date_col, y="__heures__", markers=True, title="Heures par semaine (L→D)"),
                use_container_width=True)

# ----- Export (données prêtes)
with st.expander("🔎 Données prêtes (aperçu)"):
    show_cols = [date_col, "__heures__", cat_col, task_col, proj_col, user_col, status_col, prio_col, due_col]
    safe_cols = {date_col:"date", "__heures__":"heures", cat_col:"categorie", task_col:"tache", proj_col:"projet",
                 user_col:"assigne", status_col:"statut", prio_col:"priorite", due_col:"echeance"}
    st.dataframe(df[show_cols].rename(columns=safe_cols))
st.sidebar.download_button(
    "Télécharger CSV prêt (avec heures)", 
    df[show_cols].rename(columns=safe_cols).to_csv(index=False),
    file_name="aam_prepared.csv", mime="text/csv"
)
