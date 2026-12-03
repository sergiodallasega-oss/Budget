from datetime import date, datetime
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

st.set_page_config(page_title="Budget Sergio", layout="wide")
MESI_ITA = {1: "Gennaio", 2: "Febbraio", 3: "Marzo", 4: "Aprile", 5: "Maggio", 6: "Giugno", 7: "Luglio", 8: "Agosto", 9: "Settembre", 10: "Ottobre", 11: "Novembre", 12: "Dicembre"}


def parse_importo(val):
    if pd.isna(val):
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace("€", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def format_importo_csv(val):
    return f"{val:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def format_numero_it(val):
    if pd.isna(val):
        return ""
    return f"{float(val):,.2f}".translate(str.maketrans({",": ".", ".": ","}))


def format_euro_it(val):
    return f"€ {format_numero_it(val)}"


def formatter_colonne_importo(df):
    return {col: format_numero_it for col in df.select_dtypes(include="number").columns}


@st.cache_data(ttl=60)
def load_data():
    resp = requests.get(st.secrets["apps_script_url"], params={"token": st.secrets["apps_script_token"]}, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise PermissionError(data["error"])
    df_cat, df_mov = pd.DataFrame(data.get("categorie", [])), pd.DataFrame(data.get("movimenti", []))
    if not df_mov.empty:
        df_mov["Importo_Num"] = df_mov["Importo"].apply(parse_importo)
        df_mov["Anno"] = pd.to_numeric(df_mov["Anno"], errors="coerce").fillna(0).astype(int)
        df_mov["Mese_Num"] = pd.to_numeric(df_mov["Mese_Num"], errors="coerce").fillna(0).astype(int)
        df_mov["ID_Num"] = pd.to_numeric(df_mov["ID"], errors="coerce").fillna(0).astype(int)
        df_mov["Data_Str"] = df_mov["Data_Inserimento"].astype(str).str[:10]
        df_mov["Periodo"] = df_mov.apply(lambda r: f"{r['Mese_Num']:02d}/{r['Anno']}" if r["Anno"] > 0 and r["Mese_Num"] > 0 else str(r["Data_Str"])[0:7], axis=1)
    else:
        for col, dtype in [("Importo_Num", float), ("ID_Num", int), ("Data_Str", str), ("Periodo", str)]:
            df_mov[col] = pd.Series(dtype=dtype)
    return df_cat, df_mov


def send_action(payload):
    payload["token"] = st.secrets["apps_script_token"]
    resp = requests.post(st.secrets["apps_script_url"], json=payload, timeout=20)
    resp.raise_for_status()
    text = (resp.text or "").strip()
    if not text:
        raise RuntimeError("Risposta vuota da Apps Script.")
    try:
        result = resp.json()
    except Exception:
        raise RuntimeError(f"Risposta non JSON da Apps Script: {' '.join(text[:250].split())}")
    if isinstance(result, dict) and "error" in result:
        raise PermissionError(result["error"])
    return result


def append_movimento(df_mov, anno, mese, tipo, blocco, macro, sottocat, importo, note):
    data_rif = date(anno, mese, 1)
    next_id = int(df_mov["ID_Num"].max()) + 1 if not df_mov.empty else 1
    if not df_mov.empty:
        mask = (df_mov["Anno"] == anno) & (df_mov["Mese_Num"] == mese)
        max_prog = pd.to_numeric(df_mov.loc[mask, "Progressivo"], errors="coerce").max()
        prog = int(max_prog) + 1 if pd.notna(max_prog) else 1
    else:
        prog = 1
    row = [next_id, data_rif.isoformat(), anno, mese, MESI_ITA[mese], blocco, macro, sottocat, note.strip(), format_importo_csv(importo), prog, tipo, macro, sottocat]
    send_action({"action": "append", "row": row})


def update_movimento(row_orig, data_ins, tipo, blocco, macro, sottocat, importo, note):
    mov_id = int(row_orig["ID_Num"])
    prog = int(pd.to_numeric(row_orig.get("Progressivo", 1), errors="coerce") or 1)
    row = [mov_id, data_ins.isoformat(), data_ins.year, data_ins.month, MESI_ITA[data_ins.month], blocco, macro, sottocat, note.strip(), format_importo_csv(importo), prog, tipo, macro, sottocat]
    send_action({"action": "update", "id": mov_id, "row": row})


def delete_movimento(mov_id):
    send_action({"action": "delete", "id": int(mov_id)})


def build_confronto_annuale(df_mov, tipo_filtro="Tutti"):
    anni = sorted(df_mov["Anno"].dropna().astype(int).unique().tolist())
    df = df_mov[df_mov["Tipo"] == tipo_filtro].copy() if tipo_filtro != "Tutti" else df_mov.copy()
    entrate, uscite = df[df["Tipo"] == "Entrate"], df[df["Tipo"] == "Uscite"]
    rows = [{"Voce": "Entrate (Tutte)", "Livello": "Entrate"}, {"Voce": "Uscite (Tutte)", "Livello": "Uscite"}, {"Voce": "Differenza (Entrate - Uscite)", "Livello": "Differenza"}]
    for anno in anni:
        e = float(entrate.loc[entrate["Anno"] == anno, "Importo_Num"].sum())
        u = float(uscite.loc[uscite["Anno"] == anno, "Importo_Num"].sum())
        rows[0][str(anno)], rows[1][str(anno)], rows[2][str(anno)] = e, u, e - u
    for row in rows:
        row["Totale"] = sum(row[str(a)] for a in anni)
    types = [tipo_filtro] if tipo_filtro in ("Entrate", "Uscite") else ["Entrate", "Uscite"]
    for tipo in types:
        dft = df[df["Tipo"] == tipo]
        for blocco in sorted(dft["Blocco"].dropna().unique().tolist(), key=str):
            row = {"Voce": f"{tipo} - Blocco: {blocco}", "Livello": "Blocco"}
            block_data = dft[dft["Blocco"] == blocco]
            for anno in anni:
                row[str(anno)] = float(block_data.loc[block_data["Anno"] == anno, "Importo_Num"].sum())
            row["Totale"] = sum(row[str(a)] for a in anni)
            rows.append(row)
            for macro in sorted(block_data["Macro_Categoria"].dropna().unique().tolist(), key=str):
                dm = block_data[block_data["Macro_Categoria"] == macro]
                row = {"Voce": f"  • {macro}", "Livello": "Macro"}
                for anno in anni:
                    row[str(anno)] = float(dm.loc[dm["Anno"] == anno, "Importo_Num"].sum())
                row["Totale"] = sum(row[str(a)] for a in anni)
                rows.append(row)
    return pd.DataFrame(rows)


st.title("📊 Budget Sergio — Web App")
try:
    df_cat, df_mov = load_data()
except Exception as e:
    st.error("Errore di connessione con Google Sheets (Apps Script). Verifica URL e token nei Secrets.")
    st.exception(e)
    st.stop()

tab_ins, tab_storico, tab_pivot, tab_annuale, tab_grafici = st.tabs(["➕ Inserimento", "📜 Storico / Modifica", "📋 Tabelle Mesi/Anni", "📆 Confronto annuale", "📈 Grafici"])

with tab_annuale:
    st.subheader("Confronto tra gli anni")
    if df_mov.empty:
        st.info("Nessun movimento presente.")
    else:
        annual_type = st.selectbox("Filtra per Tipo", ["Tutti", "Entrate", "Uscite"], key="tipo_annuale")
        comparison = build_confronto_annuale(df_mov, annual_type)
        if comparison.empty:
            st.info("Nessun dato disponibile per il confronto annuale.")
        else:
            st.dataframe(comparison, use_container_width=True, hide_index=True)

            year_cols = [c for c in comparison.columns if c not in ("Voce", "Livello", "Totale")]
            chart_data = comparison[comparison["Livello"].isin(["Entrate", "Uscite", "Differenza"])].set_index("Voce")[year_cols].T
            chart_data.index.name = "Anno"
            chart_data = chart_data.rename(columns={"Entrate (Tutte)": "Entrate", "Uscite (Tutte)": "Uscite", "Differenza (Entrate - Uscite)": "Differenza"}).reset_index()
            chart_data["Anno"] = chart_data["Anno"].astype(str)

            fig_annual = go.Figure()
            fig_annual.add_trace(go.Bar(
                x=chart_data["Anno"], y=chart_data["Entrate"],
                name="Entrate", marker_color="#2F9E44", marker_line_width=0,
                opacity=0.92,
                text=[format_euro_it(v) for v in chart_data["Entrate"]],
                textposition="outside", cliponaxis=False,
                customdata=[format_euro_it(v) for v in chart_data["Entrate"]],
                hovertemplate="<b>Entrate</b><br>Anno %{x}<br>%{customdata}<extra></extra>",
            ))
            fig_annual.add_trace(go.Bar(
                x=chart_data["Anno"], y=chart_data["Uscite"],
                name="Uscite", marker_color="#E8590C", marker_line_width=0,
                opacity=0.92,
                text=[format_euro_it(v) for v in chart_data["Uscite"]],
                textposition="outside", cliponaxis=False,
                customdata=[format_euro_it(v) for v in chart_data["Uscite"]],
                hovertemplate="<b>Uscite</b><br>Anno %{x}<br>%{customdata}<extra></extra>",
            ))
            fig_annual.add_trace(go.Scatter(
                x=chart_data["Anno"], y=chart_data["Differenza"],
                name="Differenza", mode="lines+markers+text",
                line=dict(color="#4263EB", width=3, shape="spline", smoothing=0.7),
                marker=dict(size=9, color="#4263EB", line=dict(color="white", width=2)),
                text=[format_euro_it(v) for v in chart_data["Differenza"]],
                textposition="top center", textfont=dict(size=10, color="#4263EB"),
                customdata=[format_euro_it(v) for v in chart_data["Differenza"]],
                hovertemplate="<b>Differenza</b><br>Anno %{x}<br>%{customdata}<extra></extra>",
            ))

            annual_values = pd.concat(
                [chart_data["Entrate"], chart_data["Uscite"], chart_data["Differenza"]],
                ignore_index=True,
            ).dropna()
            y_min = min(0.0, float(annual_values.min()))
            y_max = max(0.0, float(annual_values.max()))
            y_padding = max((y_max - y_min) * 0.14, 1.0)

            fig_annual.update_layout(
                title=dict(text="Andamento annuale — Entrate, Uscite e Differenza", x=0.02, xanchor="left", font=dict(size=18, color="#1F2937")),
                barmode="group",
                bargap=0.28,
                bargroupgap=0.08,
                height=390,
                autosize=True,
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                font=dict(family="Arial, sans-serif", size=12, color="#4B5563"),
                legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, title_text="", font=dict(size=11)),
                margin=dict(l=12, r=12, t=68, b=24),
                hovermode="x unified",
                separators=".,",
            )
            fig_annual.update_xaxes(title="", showgrid=False, tickfont=dict(size=11, color="#374151"), linecolor="#E5E7EB", ticks="outside", automargin=True)
            fig_annual.update_yaxes(
                title="Importo (€)", showgrid=True, gridcolor="#EDF0F5", griddash="dot",
                zeroline=True, zerolinecolor="#CBD5E1", zerolinewidth=1.5,
                tickformat=",.2f", range=[y_min - y_padding, y_max + y_padding], automargin=True,
            )

            st.plotly_chart(fig_annual, use_container_width=True, config={"locale": "it", "displayModeBar": False, "responsive": True})

            income_total = df_mov.loc[df_mov["Tipo"] == "Entrate", "Importo_Num"].sum()
            expense_total = df_mov.loc[df_mov["Tipo"] == "Uscite", "Importo_Num"].sum()
            m1, m2, m3 = st.columns(3)
            m1.metric("Entrate complessive", format_euro_it(income_total))
            m2.metric("Uscite complessive", format_euro_it(expense_total))
            m3.metric("Differenza complessiva", format_euro_it(income_total-expense_total))
