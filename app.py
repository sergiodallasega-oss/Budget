import pandas as pd
import plotly.express as px
import requests
import streamlit as st

st.set_page_config(page_title="Budget Sergio", layout="wide")

MESI_ITA = {
    1: "Gennaio", 2: "Febbraio", 3: "Marzo", 4: "Aprile",
    5: "Maggio", 6: "Giugno", 7: "Luglio", 8: "Agosto",
    9: "Settembre", 10: "Ottobre", 11: "Novembre", 12: "Dicembre"
}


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


def format_importo_csv(val: float) -> str:
    s = f"{val:.2f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


@st.cache_data(ttl=60)
def load_data():
    url = st.secrets["apps_script_url"]
    token = st.secrets["apps_script_token"]
    resp = requests.get(url, params={"token": token}, timeout=20)
    resp.raise_for_status()
    data = resp.json()

    if "error" in data:
        raise PermissionError(data["error"])

    df_cat = pd.DataFrame(data.get("categorie", []))
    df_mov = pd.DataFrame(data.get("movimenti", []))

    if not df_mov.empty:
        df_mov["Importo_Num"] = df_mov["Importo"].apply(parse_importo)
        df_mov["Anno"] = pd.to_numeric(df_mov["Anno"], errors="coerce").fillna(0).astype(int)
        df_mov["Mese_Num"] = pd.to_numeric(df_mov["Mese_Num"], errors="coerce").fillna(0).astype(int)
        df_mov["ID_Num"] = pd.to_numeric(df_mov["ID"], errors="coerce").fillna(0).astype(int)
    else:
        df_mov["Importo_Num"] = pd.Series(dtype=float)
        df_mov["ID_Num"] = pd.Series(dtype=int)

    return df_cat, df_mov


def append_movimento(df_mov, data_ins, tipo, blocco, macro, sottocat, importo, note):
    url = st.secrets["apps_script_url"]
    token = st.secrets["apps_script_token"]

    anno = data_ins.year
    mese_num = data_ins.month
    mese_nome = MESI_ITA[mese_num]

    next_id = int(df_mov["ID_Num"].max()) + 1 if not df_mov.empty and "ID_Num" in df_mov.columns else 1
    if not df_mov.empty:
        mask_mese = (df_mov["Anno"] == anno) & (df_mov["Mese_Num"] == mese_num)
        max_prog = pd.to_numeric(df_mov.loc[mask_mese, "Progressivo"], errors="coerce").max()
        next_prog = int(max_prog) + 1 if pd.notna(max_prog) else 1
    else:
        next_prog = 1

    row = [
        next_id,
        data_ins.strftime("%Y-%m-%d"),
        anno,
        mese_num,
        mese_nome,
        blocco,
        macro,
        sottocat,
        note.strip(),
        format_importo_csv(importo),
        next_prog,
        tipo,
        macro,
        sottocat,
    ]

    resp = requests.post(url, json={"token": token, "row": row}, timeout=20)
    resp.raise_for_status()
    res = resp.json()
    if "error" in res:
        raise PermissionError(res["error"])


st.title("📊 Budget Sergio — Web App")

try:
    df_cat, df_mov = load_data()
except Exception as e:
    st.error("Errore di connessione con Google Sheets (Apps Script). Verifica URL e token nei Secrets.")
    st.exception(e)
    st.stop()

tab_ins, tab_pivot, tab_grafici = st.tabs(["➕ Inserimento", "📋 Tabelle Mesi/Anni", "📈 Grafici"])

# --- TAB 1: INSERIMENTO ---
with tab_ins:
    st.subheader("Nuovo movimento")
    c1, c2, c3 = st.columns(3)
    with c1:
        data_ins = st.date_input("Data inserimento")
    with c2:
        tipi_disp = sorted(df_cat["Tipo"].dropna().unique().tolist())
        tipo_sel = st.selectbox("Tipo", tipi_disp)
    with c3:
        importo_val = st.number_input("Importo (€)", min_value=0.0, step=1.0, format="%.2f")

    df_f1 = df_cat[df_cat["Tipo"] == tipo_sel]
    blocchi_disp = sorted(df_f1["Blocco"].dropna().unique().tolist())
    blocco_sel = st.selectbox("Blocco", blocchi_disp)

    df_f2 = df_f1[df_f1["Blocco"] == blocco_sel]
    macro_disp = sorted(df_f2["Macro_Categoria"].dropna().unique().tolist())
    macro_sel = st.selectbox("Macro Categoria", macro_disp)

    df_f3 = df_f2[df_f2["Macro_Categoria"] == macro_sel]
    sub_disp = sorted(df_f3["Sottocategoria"].dropna().unique().tolist())
    sub_sel = st.selectbox("Sottocategoria", sub_disp)

    note_val = st.text_input("Note (opzionale)")

    if st.button("Salva movimento su Google Sheets", type="primary"):
        if importo_val <= 0:
            st.warning("Inserisci un importo maggiore di zero.")
        else:
            append_movimento(df_mov, data_ins, tipo_sel, blocco_sel, macro_sel, sub_sel, importo_val, note_val)
            st.cache_data.clear()
            st.success("Movimento salvato correttamente!")
            st.rerun()

# --- TAB 2: TABELLE RIASSUNTIVE ---
with tab_pivot:
    st.subheader("Tabella riassuntiva mensile per anno")
    if df_mov.empty:
        st.info("Nessun movimento presente.")
    else:
        anni_disp = sorted(df_mov["Anno"].unique().tolist(), reverse=True)
        col_a, col_b = st.columns(2)
        with col_a:
            anno_sel = st.selectbox("Seleziona anno", anni_disp)
        with col_b:
            tipo_filtro = st.selectbox("Filtra per Tipo", ["Tutti", "Entrate", "Uscite"])

        df_anno = df_mov[df_mov["Anno"] == anno_sel].copy()
        if tipo_filtro != "Tutti":
            df_anno = df_anno[df_anno["Tipo"] == tipo_filtro]

        if df_anno.empty:
            st.info("Nessun dato per i filtri selezionati.")
        else:
            pivot = pd.pivot_table(
                df_anno,
                values="Importo_Num",
                index=["Tipo", "Blocco", "Macro_Categoria", "Sottocategoria"],
                columns="Mese_Num",
                aggfunc="sum",
                fill_value=0.0,
            )
            mesi_presenti = [m for m in range(1, 13) if m in pivot.columns]
            pivot = pivot[mesi_presenti]
            pivot.rename(columns=MESI_ITA, inplace=True)
            pivot["Totale Anno"] = pivot.sum(axis=1)
            pivot["Media Mensile"] = pivot["Totale Anno"] / max(len(mesi_presenti), 1)

            st.dataframe(pivot.style.format("{:.2f}"), use_container_width=True)

            ent_anno = df_mov[(df_mov["Anno"] == anno_sel) & (df_mov["Tipo"] == "Entrate")]["Importo_Num"].sum()
            usc_anno = df_mov[(df_mov["Anno"] == anno_sel) & (df_mov["Tipo"] == "Uscite")]["Importo_Num"].sum()
            m1, m2, m3 = st.columns(3)
            m1.metric("Totale Entrate", f"€ {ent_anno:,.2f}")
            m2.metric("Totale Uscite", f"€ {usc_anno:,.2f}")
            m3.metric("Saldo Netto", f"€ {ent_anno - usc_anno:,.2f}")

# --- TAB 3: GRAFICI ---
with tab_grafici:
    st.subheader("Analisi grafica")
    if df_mov.empty:
        st.info("Nessun dato disponibile per i grafici.")
    else:
        anni_g = sorted(df_mov["Anno"].unique().tolist(), reverse=True)
        anno_g_sel = st.selectbox("Anno di riferimento", anni_g, key="anno_grafici")
        df_g = df_mov[df_mov["Anno"] == anno_g_sel].copy()
        df_g["Mese_Ord"] = df_g["Mese_Num"].map(MESI_ITA)

        mensile = (
            df_g.groupby(["Mese_Num", "Mese_Ord", "Tipo"], as_index=False)["Importo_Num"]
            .sum()
            .sort_values("Mese_Num")
        )
        fig_bar = px.bar(
            mensile,
            x="Mese_Ord",
            y="Importo_Num",
            color="Tipo",
            barmode="group",
            title=f"Entrate vs Uscite per mese ({anno_g_sel})",
            labels={"Mese_Ord": "Mese", "Importo_Num": "Importo (€)"},
        )
        st.plotly_chart(fig_bar, use_container_width=True)

        usc_macro = (
            df_g[df_g["Tipo"] == "Uscite"]
            .groupby(["Blocco", "Macro_Categoria"], as_index=False)["Importo_Num"]
            .sum()
        )
        if not usc_macro.empty:
            fig_pie = px.pie(
                usc_macro,
                values="Importo_Num",
                names="Macro_Categoria",
                title=f"Ripartizione Uscite per Macro Categoria ({anno_g_sel})",
            )
            st.plotly_chart(fig_pie, use_container_width=True)
