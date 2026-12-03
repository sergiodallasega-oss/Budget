from datetime import date, datetime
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


def format_numero_it(val) -> str:
    if pd.isna(val):
        return ""
    return f"{float(val):,.2f}".translate(str.maketrans({",": ".", ".": ","}))


def format_euro_it(val) -> str:
    return f"€ {format_numero_it(val)}"


def formatter_colonne_importo(df):
    return {col: format_numero_it for col in df.select_dtypes(include="number").columns}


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
        df_mov["Data_Str"] = df_mov["Data_Inserimento"].astype(str).str.slice(0, 10)
        df_mov["Periodo"] = df_mov.apply(
            lambda r: f"{int(r['Mese_Num']):02d}/{int(r['Anno'])}" if int(r["Anno"]) > 0 and int(r["Mese_Num"]) > 0 else str(r["Data_Str"])[:7],
            axis=1,
        )
    else:
        df_mov["Importo_Num"] = pd.Series(dtype=float)
        df_mov["ID_Num"] = pd.Series(dtype=int)
        df_mov["Data_Str"] = pd.Series(dtype=str)
        df_mov["Periodo"] = pd.Series(dtype=str)
    return df_cat, df_mov


def send_action(payload: dict):
    url = st.secrets["apps_script_url"]
    payload["token"] = st.secrets["apps_script_token"]
    resp = requests.post(url, json=payload, timeout=20)
    resp.raise_for_status()
    raw_text = (resp.text or "").strip()
    if not raw_text:
        raise RuntimeError("Risposta vuota da Apps Script.")
    try:
        res = resp.json()
    except Exception:
        clean_snippet = " ".join(raw_text[:250].split())
        raise RuntimeError(f"Risposta non JSON da Apps Script: {clean_snippet}")
    if isinstance(res, dict) and "error" in res:
        raise PermissionError(res["error"])
    return res


def append_movimento(df_mov, anno, mese_num, tipo, blocco, macro, sottocat, importo, note):
    data_rif = date(anno, mese_num, 1)
    next_id = int(df_mov["ID_Num"].max()) + 1 if not df_mov.empty and "ID_Num" in df_mov.columns else 1
    if not df_mov.empty:
        mask_mese = (df_mov["Anno"] == anno) & (df_mov["Mese_Num"] == mese_num)
        max_prog = pd.to_numeric(df_mov.loc[mask_mese, "Progressivo"], errors="coerce").max()
        next_prog = int(max_prog) + 1 if pd.notna(max_prog) else 1
    else:
        next_prog = 1
    row = [next_id, data_rif.strftime("%Y-%m-%d"), anno, mese_num, MESI_ITA[mese_num], blocco, macro,
           sottocat, note.strip(), format_importo_csv(importo), next_prog, tipo, macro, sottocat]
    send_action({"action": "append", "row": row})


def update_movimento(row_orig, data_ins, tipo, blocco, macro, sottocat, importo, note):
    mov_id = int(row_orig["ID_Num"])
    prog = int(pd.to_numeric(row_orig.get("Progressivo", 1), errors="coerce") or 1)
    row = [mov_id, data_ins.strftime("%Y-%m-%d"), data_ins.year, data_ins.month,
           MESI_ITA[data_ins.month], blocco, macro, sottocat, note.strip(),
           format_importo_csv(importo), prog, tipo, macro, sottocat]
    send_action({"action": "update", "id": mov_id, "row": row})


def delete_movimento(mov_id: int):
    send_action({"action": "delete", "id": int(mov_id)})


def build_riepilogo_con_subtotali(df_anno_base: pd.DataFrame, tipo_filtro: str) -> pd.DataFrame:
    df_sub = df_anno_base.copy()
    if tipo_filtro != "Tutti":
        df_sub = df_sub[df_sub["Tipo"] == tipo_filtro]
    if df_sub.empty:
        return pd.DataFrame()

    mesi_presenti = sorted(df_sub["Mese_Num"].dropna().unique().astype(int).tolist())
    mesi_presenti = [m for m in mesi_presenti if 1 <= m <= 12]
    nomi_mesi = [MESI_ITA[m] for m in mesi_presenti]

    def agg_mese(gruppo_df):
        per_mese = gruppo_df.groupby("Mese_Num")["Importo_Num"].sum().to_dict()
        riga = {MESI_ITA[m]: float(per_mese.get(m, 0.0)) for m in mesi_presenti}
        riga["Totale Anno"] = sum(riga.values())
        riga["Media Mensile"] = riga["Totale Anno"] / max(len(mesi_presenti), 1)
        return riga

    righe = []
    for tipo_val, g_tipo in df_sub.groupby("Tipo", sort=True):
        for blocco_val, g_blocco in g_tipo.groupby("Blocco", sort=True):
            for macro_val, g_macro in g_blocco.groupby("Macro_Categoria", sort=True):
                for sub_val, g_sub in g_macro.groupby("Sottocategoria", sort=True):
                    righe.append({"Voce": f"    • {sub_val}", "Tipo": tipo_val, "Blocco": blocco_val,
                                  "Macro Categoria": macro_val, "Sottocategoria": sub_val,
                                  "Livello": "Dettaglio", **agg_mese(g_sub)})
                righe.append({"Voce": f"  ▸ Totale {macro_val}", "Tipo": tipo_val, "Blocco": blocco_val,
                              "Macro Categoria": macro_val, "Sottocategoria": "",
                              "Livello": "Subtotale Macro", **agg_mese(g_macro)})
            righe.append({"Voce": f"■ Totale Blocco: {blocco_val}", "Tipo": tipo_val, "Blocco": blocco_val,
                          "Macro Categoria": "", "Sottocategoria": "", "Livello": "Subtotale Blocco",
                          **agg_mese(g_blocco)})

    entrate = df_anno_base[df_anno_base["Tipo"] == "Entrate"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()
    uscite = df_anno_base[df_anno_base["Tipo"] == "Uscite"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()
    saldo = {MESI_ITA[m]: float(entrate.get(m, 0.0)) - float(uscite.get(m, 0.0)) for m in mesi_presenti}
    saldo["Totale Anno"] = sum(saldo.values())
    saldo["Media Mensile"] = saldo["Totale Anno"] / max(len(mesi_presenti), 1)
    righe.append({"Voce": "⚖️ SALDO NETTO MENSILE (Entrate - Uscite)", "Tipo": "Riepilogo",
                  "Blocco": "", "Macro Categoria": "", "Sottocategoria": "", "Livello": "Saldo Netto", **saldo})

    colonne = ["Voce", "Tipo", "Blocco", "Macro Categoria", "Livello"] + nomi_mesi + ["Totale Anno", "Media Mensile"]
    return pd.DataFrame(righe)[colonne]


def build_riepilogo_blocchi(df_anno: pd.DataFrame) -> pd.DataFrame:
    mesi = sorted(df_anno["Mese_Num"].dropna().unique().astype(int).tolist())
    mesi = [m for m in mesi if 1 <= m <= 12]
    nomi_mesi = [MESI_ITA[m] for m in mesi]
    righe = []
    entrate = df_anno[df_anno["Tipo"] == "Entrate"]

    riga_entrate = {"Voce": "Entrate (Tutte)"}
    for m in mesi:
        riga_entrate[MESI_ITA[m]] = float(entrate.loc[entrate["Mese_Num"] == m, "Importo_Num"].sum())
    riga_entrate["Totale Anno"] = sum(riga_entrate[n] for n in nomi_mesi)
    riga_entrate["Media Mensile"] = riga_entrate["Totale Anno"] / max(len(mesi), 1)
    righe.append(riga_entrate)

    blocchi = sorted(df_anno.loc[df_anno["Tipo"] == "Uscite", "Blocco"].dropna().unique().tolist())
    for blocco in blocchi:
        uscite_blocco = df_anno[(df_anno["Tipo"] == "Uscite") & (df_anno["Blocco"] == blocco)]
        riga = {"Voce": f"Uscita - {blocco}"}
        for m in mesi:
            riga[MESI_ITA[m]] = float(uscite_blocco.loc[uscite_blocco["Mese_Num"] == m, "Importo_Num"].sum())
        riga["Totale Anno"] = sum(riga[n] for n in nomi_mesi)
        riga["Media Mensile"] = riga["Totale Anno"] / max(len(mesi), 1)
        righe.append(riga)

    riga_totale_uscite = {"Voce": "Totale Uscite"}
    uscite = df_anno[df_anno["Tipo"] == "Uscite"]
    for m in mesi:
        riga_totale_uscite[MESI_ITA[m]] = float(uscite.loc[uscite["Mese_Num"] == m, "Importo_Num"].sum())
    riga_totale_uscite["Totale Anno"] = sum(riga_totale_uscite[n] for n in nomi_mesi)
    riga_totale_uscite["Media Mensile"] = riga_totale_uscite["Totale Anno"] / max(len(mesi), 1)
    righe.append(riga_totale_uscite)

    riga_diff = {"Voce": "Differenza (Entrate - Uscite)"}
    for m in mesi:
        entrate_mese = entrate.loc[entrate["Mese_Num"] == m, "Importo_Num"].sum()
        uscite_mese = uscite.loc[uscite["Mese_Num"] == m, "Importo_Num"].sum()
        riga_diff[MESI_ITA[m]] = float(entrate_mese - uscite_mese)
    riga_diff["Totale Anno"] = sum(riga_diff[n] for n in nomi_mesi)
    riga_diff["Media Mensile"] = riga_diff["Totale Anno"] / max(len(mesi), 1)
    righe.append(riga_diff)
    return pd.DataFrame(righe)


def build_confronto_annuale(df_mov, tipo_filtro="Tutti"):
    anni = sorted(df_mov["Anno"].dropna().astype(int).unique().tolist())
    df = df_mov[df_mov["Tipo"] == tipo_filtro].copy() if tipo_filtro != "Tutti" else df_mov.copy()
    righe = []

    entrate = df[df["Tipo"] == "Entrate"]
    uscite = df[df["Tipo"] == "Uscite"]

    riga_entrate = {"Voce": "Entrate (Tutte)", "Livello": "Entrate"}
    riga_uscite = {"Voce": "Uscite (Tutte)", "Livello": "Uscite"}
    riga_diff = {"Voce": "Differenza (Entrate - Uscite)", "Livello": "Differenza"}

    for anno in anni:
        totale_e = float(entrate.loc[entrate["Anno"] == anno, "Importo_Num"].sum())
        totale_u = float(uscite.loc[uscite["Anno"] == anno, "Importo_Num"].sum())
        riga_entrate[str(anno)] = totale_e
        riga_uscite[str(anno)] = totale_u
        riga_diff[str(anno)] = totale_e - totale_u

    riga_entrate["Totale"] = sum(riga_entrate[str(a)] for a in anni)
    riga_uscite["Totale"] = sum(riga_uscite[str(a)] for a in anni)
    riga_diff["Totale"] = sum(riga_diff[str(a)] for a in anni)
    righe.extend([riga_entrate, riga_uscite, riga_diff])

    tipi_da_mostrare = [tipo_filtro] if tipo_filtro in ("Entrate", "Uscite") else ["Entrate", "Uscite"]
    for tipo in tipi_da_mostrare:
        df_tipo = df[df["Tipo"] == tipo]
        for blocco in sorted(df_tipo["Blocco"].dropna().unique().tolist(), key=str):
            riga_blocco = {"Voce": f"{tipo} - Blocco: {blocco}", "Livello": "Blocco"}
            riga_macro = None
            for anno in anni:
                riga_blocco[str(anno)] = float(df_tipo.loc[(df_tipo["Anno"] == anno) & (df_tipo["Blocco"] == blocco), "Importo_Num"].sum())
            riga_blocco["Totale"] = sum(riga_blocco[str(a)] for a in anni)
            righe.append(riga_blocco)

            for macro in sorted(df_tipo.loc[df_tipo["Blocco"] == blocco, "Macro_Categoria"].dropna().unique().tolist(), key=str):
                riga_macro = {"Voce": f"  • {macro}", "Livello": "Macro"}
                df_macro = df_tipo[(df_tipo["Blocco"] == blocco) & (df_tipo["Macro_Categoria"] == macro)]
                for anno in anni:
                    riga_macro[str(anno)] = float(df_macro.loc[df_macro["Anno"] == anno, "Importo_Num"].sum())
                riga_macro["Totale"] = sum(riga_macro[str(a)] for a in anni)
                righe.append(riga_macro)

    return pd.DataFrame(righe)


def stile_confronto_annuale(df):
    colonne_anno = [c for c in df.columns if c not in ["Voce", "Livello", "Totale"]]
    numeric_cols = colonne_anno + ["Totale"]

    def stile_riga(row):
        liv = row["Livello"]
        if liv == "Entrate":
            stile = ["background-color: #dff3e6; color: #14532d; font-weight: 800; border-bottom: 1px solid #a7d7b7"] * len(row)
        elif liv == "Uscite":
            stile = ["background-color: #fde2df; color: #8a3026; font-weight: 800; border-bottom: 1px solid #e8aaa2"] * len(row)
        elif liv == "Differenza":
            stile = ["background-color: #eef2f7; color: #172b4d; font-weight: 800; border-top: 2px solid #172b4d; border-bottom: 2px solid #172b4d"] * len(row)
        elif liv == "Blocco":
            stile = ["background-color: #dde7f3; color: #243a53; font-weight: 700; border-bottom: 1px solid #aebed0"] * len(row)
        else:
            stile = ["background-color: #ffffff; color: #25364a; border-bottom: 1px solid #edf0f4"] * len(row)

        for i, col in enumerate(df.columns):
            if liv == "Differenza" and col not in ["Voce", "Livello"]:
                valore = row[col]
                if pd.notna(valore):
                    stile[i] = "background-color: #dff3e6; color: #16803a; font-weight: 800; border-top: 2px solid #172b4d; border-bottom: 2px solid #172b4d" if float(valore) >= 0 else "background-color: #fde2df; color: #c0392b; font-weight: 800; border-top: 2px solid #172b4d; border-bottom: 2px solid #172b4d"
        return stile

    return (
        df.drop(columns="Livello").style
        .apply(stile_riga, axis=1)
        .format(formatter_colonne_importo(df.drop(columns="Livello")))
        .set_table_styles([
            {"selector": "th", "props": [("background-color", "#172b4d"), ("color", "white"),
                                         ("font-weight", "700"), ("border", "1px solid #334766"),
                                         ("text-align", "center"), ("padding", "10px 12px")]},
            {"selector": "td", "props": [("border", "1px solid #d5dde5"), ("padding", "8px 12px")]},
            {"selector": "table", "props": [("border-collapse", "collapse"), ("width", "100%"), ("font-size", "14px")]},
        ])
        .set_properties(subset=["Voce"], **{"text-align": "left", "min-width": "300px", "white-space": "nowrap"})
        .set_properties(subset=numeric_cols, **{"text-align": "right", "min-width": "115px", "font-variant-numeric": "tabular-nums"})
    )


def stile_tabella_blocchi(df):
    numeric_cols = [c for c in df.columns if c != "Voce"]

    def stile_riga(row):
        voce = row["Voce"]
        if voce == "Entrate (Tutte)":
            stile = ["background-color: #dff3e6; color: #14532d; font-weight: 700; border-bottom: 1px solid #a7d7b7"] * len(row)
        elif voce.startswith("Uscita - "):
            stile = ["background-color: #fff1ee; color: #7f1d1d; border-bottom: 1px solid #f1b7ad"] * len(row)
        elif voce == "Totale Uscite":
            stile = ["background-color: #fde2df; color: #c0392b; font-weight: 800; border-top: 2px solid #c0392b; border-bottom: 2px solid #c0392b"] * len(row)
        else:
            stile = ["background-color: #eef2f7; color: #172b4d; font-weight: 800; border-top: 2px solid #172b4d; border-bottom: 2px solid #172b4d"] * len(row)

        for i, col in enumerate(df.columns):
            if voce == "Differenza (Entrate - Uscite)" and col != "Voce":
                valore = row[col]
                if pd.notna(valore):
                    stile[i] = "background-color: #dff3e6; color: #16803a; font-weight: 800; border-top: 2px solid #172b4d; border-bottom: 2px solid #172b4d" if float(valore) >= 0 else "background-color: #fde2df; color: #c0392b; font-weight: 800; border-top: 2px solid #172b4d; border-bottom: 2px solid #172b4d"
        return stile

    return (df.style.apply(stile_riga, axis=1).format(formatter_colonne_importo(df)).set_table_styles([
        {"selector": "th", "props": [("background-color", "#172b4d"), ("color", "white"), ("font-weight", "700"),
                                     ("border", "1px solid #334766"), ("text-align", "center"), ("padding", "10px 12px")]},
        {"selector": "td", "props": [("border", "1px solid #d5dde5"), ("padding", "9px 12px")]},
        {"selector": "table", "props": [("border-collapse", "collapse"), ("width", "100%"), ("font-size", "14px")]},
    ]).set_properties(subset=["Voce"], **{"text-align": "left", "min-width": "260px", "white-space": "nowrap"})
       .set_properties(subset=numeric_cols, **{"text-align": "right", "min-width": "115px", "font-variant-numeric": "tabular-nums"}))


def stile_tabella_riepilogo(df):
    numeric_cols = list(df.select_dtypes(include="number").columns)

    def stile_righe(row):
        liv = row["Livello"]
        if liv == "Saldo Netto":
            stile = ["background-color: #24523c; color: #ffffff; font-weight: 800; border-top: 2px solid #173e2c; border-bottom: 2px solid #173e2c"] * len(row)
        elif liv == "Subtotale Blocco":
            stile = ["background-color: #dde7f3; color: #243a53; font-weight: 700; border-bottom: 1px solid #aebed0"] * len(row)
        elif liv == "Subtotale Macro":
            stile = ["background-color: #f1f4f8; color: #40526a; font-weight: 600; border-bottom: 1px solid #dde3ea"] * len(row)
        else:
            stile = ["background-color: #ffffff; color: #25364a; border-bottom: 1px solid #edf0f4"] * len(row)

        for i, col in enumerate(df.columns):
            if liv == "Saldo Netto" and col not in ["Voce", "Tipo", "Blocco", "Macro Categoria", "Livello"]:
                try:
                    valore = float(row[col])
                    stile[i] = "background-color: #dff3e6; color: #16803a; font-weight: 800" if valore >= 0 else "background-color: #fde2df; color: #c0392b; font-weight: 800"
                except (TypeError, ValueError):
                    pass
        return stile

    return (df.style.apply(stile_righe, axis=1).format(formatter_colonne_importo(df)).set_table_styles([
        {"selector": "th", "props": [("background-color", "#172b4d"), ("color", "white"), ("font-weight", "700"),
                                     ("border", "1px solid #334766"), ("text-align", "center"), ("padding", "10px 12px")]},
        {"selector": "td", "props": [("border", "1px solid #d5dde5"), ("padding", "8px 12px")]},
        {"selector": "table", "props": [("border-collapse", "collapse"), ("width", "100%"), ("font-size", "14px")]},
    ]).set_properties(subset=["Voce"], **{"text-align": "left", "min-width": "300px", "white-space": "nowrap"})
       .set_properties(subset=numeric_cols, **{"text-align": "right", "min-width": "115px", "font-variant-numeric": "tabular-nums"}))


st.title("📊 Budget Sergio — Web App")
try:
    df_cat, df_mov = load_data()
except Exception as e:
    st.error("Errore di connessione con Google Sheets (Apps Script). Verifica URL e token nei Secrets.")
    st.exception(e)
    st.stop()

tab_ins, tab_storico, tab_pivot, tab_annuale, tab_grafici = st.tabs([
    "➕ Inserimento", "📜 Storico / Modifica", "📋 Tabelle Mesi/Anni", "📆 Confronto annuale", "📈 Grafici",
])

with tab_ins:
    st.subheader("Nuovo movimento")
    oggi = date.today()
    anni_opzioni = list(range(oggi.year - 2, oggi.year + 3))
    c1, c2 = st.columns(2)
    with c1:
        anno_ins = st.selectbox("Anno", anni_opzioni, index=anni_opzioni.index(oggi.year))
    with c2:
        mese_ins = st.selectbox("Mese", list(range(1, 13)), index=oggi.month - 1,
                                format_func=lambda m: f"{m:02d} - {MESI_ITA[m]}")

    df_cat_clean = df_cat.dropna(subset=["Sottocategoria"]).copy()
    conteggio_sub = df_cat_clean["Sottocategoria"].value_counts()
    opzioni_micro = {}
    for _, r in df_cat_clean.sort_values("Sottocategoria").iterrows():
        sub_nome = str(r["Sottocategoria"]).strip()
        dettagli = ["E"] if r["Tipo"] == "Entrate" else []
        if conteggio_sub[sub_nome] > 1:
            dettagli.append(str(r["Macro_Categoria"]).strip())
        etichetta = f"{sub_nome} ({' - '.join(dettagli)})" if dettagli else sub_nome
        opzioni_micro[etichetta] = {"tipo": r["Tipo"], "blocco": r["Blocco"],
                                    "macro": r["Macro_Categoria"], "sottocat": sub_nome}

    c3, c4 = st.columns([2, 1])
    with c3:
        micro_scelta = st.selectbox("Categoria (Microcategoria)", list(opzioni_micro.keys()))
    with c4:
        importo_val = st.number_input("Importo (€)", min_value=0.0, step=1.0, format="%.2f")
    dati_cat = opzioni_micro[micro_scelta]
    st.caption(f"Gerarchia: **{dati_cat['tipo']}** › {dati_cat['blocco']} › {dati_cat['macro']}")
    note_val = st.text_input("Note (opzionale)")

    if st.button("Salva movimento su Google Sheets", type="primary", use_container_width=True):
        if importo_val <= 0:
            st.warning("Inserisci un importo maggiore di zero.")
        else:
            append_movimento(df_mov, anno_ins, mese_ins, dati_cat["tipo"], dati_cat["blocco"],
                             dati_cat["macro"], dati_cat["sottocat"], importo_val, note_val)
            st.cache_data.clear()
            st.success("Movimento salvato correttamente!")
            st.rerun()

    st.divider()
    st.subheader("🕒 Ultimi movimenti inseriti")
    if df_mov.empty:
        st.info("Nessun movimento registrato al momento.")
    else:
        n_ultimi = st.selectbox("Numero di movimenti da mostrare", [5, 10, 20], index=0, key="ultimi_n")
        ultimi = df_mov.sort_values("ID_Num", ascending=False).head(n_ultimi)
        ultimi = ultimi[["ID_Num", "Periodo", "Sottocategoria", "Importo_Num", "Note", "Tipo"]].rename(
            columns={"ID_Num": "ID", "Sottocategoria": "Categoria", "Importo_Num": "Importo (€)"})
        st.dataframe(ultimi.style.format({"Importo (€)": format_numero_it}), use_container_width=True, hide_index=True)

with tab_storico:
    st.subheader("Storico movimenti")
    if df_mov.empty:
        st.info("Nessun movimento presente.")
    else:
        f1, f2, f3 = st.columns(3)
        with f1:
            anni_st = ["Tutti"] + sorted(df_mov["Anno"].unique().tolist(), reverse=True)
            anno_st = st.selectbox("Anno", anni_st, key="st_anno")
        with f2:
            mesi_st = ["Tutti"] + [MESI_ITA[m] for m in range(1, 13)]
            mese_st = st.selectbox("Mese", mesi_st, key="st_mese")
        with f3:
            cerca_txt = st.text_input("Cerca (categoria o note)", key="st_cerca")
        df_st = df_mov.sort_values("ID_Num", ascending=False).copy()
        if anno_st != "Tutti":
            df_st = df_st[df_st["Anno"] == anno_st]
        if mese_st != "Tutti":
            df_st = df_st[df_st["Mese"] == mese_st]
        if cerca_txt.strip():
            q = cerca_txt.strip().lower()
            df_st = df_st[df_st["Macro_Categoria"].astype(str).str.lower().str.contains(q)
                          | df_st["Sottocategoria"].astype(str).str.lower().str.contains(q)
                          | df_st["Note"].astype(str).str.lower().str.contains(q)]
        colonne_vis = ["ID_Num", "Periodo", "Tipo", "Blocco", "Macro_Categoria", "Sottocategoria", "Importo_Num", "Note"]
        storico = df_st[colonne_vis].rename(columns={"ID_Num": "ID", "Importo_Num": "Importo (€)"})
        st.dataframe(storico.style.format({"Importo (€)": format_numero_it}), use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("✏️ Modifica o 🗑️ Elimina un movimento")
        if df_st.empty:
            st.info("Nessun movimento corrisponde ai filtri sopra.")
        else:
            opzioni_mov = {int(r["ID_Num"]): f"ID {int(r['ID_Num'])} | {r['Periodo']} | {r['Macro_Categoria']} - {r['Sottocategoria']} | € {format_numero_it(r['Importo_Num'])}" for _, r in df_st.head(100).iterrows()}
            id_scelto = st.selectbox("Seleziona movimento (mostrati i primi 100 filtrati)",
                                     options=list(opzioni_mov.keys()), format_func=lambda x: opzioni_mov[x])
            riga_sel = df_mov[df_mov["ID_Num"] == id_scelto].iloc[0]
            try:
                data_default = datetime.strptime(str(riga_sel["Data_Str"]), "%Y-%m-%d").date()
            except ValueError:
                data_default = date.today()

            ec1, ec2, ec3 = st.columns(3)
            with ec1:
                edit_data = st.date_input("Data", value=data_default, key=f"ed_data_{id_scelto}")
            with ec2:
                tipi_ed = sorted(df_cat["Tipo"].dropna().unique().tolist())
                idx_tipo = tipi_ed.index(riga_sel["Tipo"]) if riga_sel["Tipo"] in tipi_ed else 0
                edit_tipo = st.selectbox("Tipo", tipi_ed, index=idx_tipo, key=f"ed_tipo_{id_scelto}")
            with ec3:
                edit_imp = st.number_input("Importo (€)", min_value=0.0, value=float(riga_sel["Importo_Num"]),
                                           step=1.0, format="%.2f", key=f"ed_imp_{id_scelto}")

            df_e1 = df_cat[df_cat["Tipo"] == edit_tipo]
            blocchi_ed = sorted(df_e1["Blocco"].dropna().unique().tolist())
            idx_blocco = blocchi_ed.index(riga_sel["Blocco"]) if riga_sel["Blocco"] in blocchi_ed else 0
            edit_blocco = st.selectbox("Blocco", blocchi_ed, index=idx_blocco, key=f"ed_blocco_{id_scelto}")
            df_e2 = df_e1[df_e1["Blocco"] == edit_blocco]
            macro_ed = sorted(df_e2["Macro_Categoria"].dropna().unique().tolist())
            idx_macro = macro_ed.index(riga_sel["Macro_Categoria"]) if riga_sel["Macro_Categoria"] in macro_ed else 0
            edit_macro = st.selectbox("Macro Categoria", macro_ed, index=idx_macro, key=f"ed_macro_{id_scelto}")
            df_e3 = df_e2[df_e2["Macro_Categoria"] == edit_macro]
            sub_ed = sorted(df_e3["Sottocategoria"].dropna().unique().tolist())
            idx_sub = sub_ed.index(riga_sel["Sottocategoria"]) if riga_sel["Sottocategoria"] in sub_ed else 0
            edit_sub = st.selectbox("Sottocategoria", sub_ed, index=idx_sub, key=f"ed_sub_{id_scelto}")
            edit_note = st.text_input("Note", value="" if pd.isna(riga_sel["Note"]) else str(riga_sel["Note"]),
                                     key=f"ed_note_{id_scelto}")

            b_upd, b_del = st.columns(2)
            with b_upd:
                if st.button("💾 Salva modifiche", type="primary", use_container_width=True):
                    if edit_imp <= 0:
                        st.warning("L'importo deve essere maggiore di zero.")
                    else:
                        update_movimento(riga_sel, edit_data, edit_tipo, edit_blocco, edit_macro, edit_sub, edit_imp, edit_note)
                        st.cache_data.clear()
                        st.success(f"Movimento ID {id_scelto} aggiornato!")
                        st.rerun()
            with b_del:
                conferma_del = st.checkbox("Conferma eliminazione definitiva", key=f"chk_del_{id_scelto}")
                if st.button("🗑️ Elimina movimento", disabled=not conferma_del, use_container_width=True):
                    try:
                        delete_movimento(id_scelto)
                        st.cache_data.clear()
                        st.success(f"Movimento ID {id_scelto} eliminato!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Errore durante l'eliminazione: {e}")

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

        df_anno_base = df_mov[df_mov["Anno"] == anno_sel].copy()
        if df_anno_base.empty:
            st.info("Nessun dato per l'anno selezionato.")
        else:
            pivot_display = build_riepilogo_con_subtotali(df_anno_base, tipo_filtro)
            if pivot_display.empty:
                st.info("Nessun dato per i filtri selezionati.")
            else:
                st.dataframe(stile_tabella_riepilogo(pivot_display), use_container_width=True, hide_index=True)

            entrate_annue = df_anno_base.loc[df_anno_base["Tipo"] == "Entrate", "Importo_Num"].sum()
            uscite_annue = df_anno_base.loc[df_anno_base["Tipo"] == "Uscite", "Importo_Num"].sum()
            m1, m2, m3 = st.columns(3)
            m1.metric("Totale Entrate", format_euro_it(entrate_annue))
            m2.metric("Totale Uscite", format_euro_it(uscite_annue))
            m3.metric("Saldo Netto", format_euro_it(entrate_annue - uscite_annue))

            st.divider()
            st.subheader("Riepilogo per blocco")
            pivot_blocchi = build_riepilogo_blocchi(df_anno_base)
            if pivot_blocchi.empty:
                st.info("Nessun dato disponibile per i blocchi.")
            else:
                st.dataframe(stile_tabella_blocchi(pivot_blocchi), use_container_width=True, hide_index=True)

with tab_annuale:
    st.subheader("Confronto tra gli anni")
    if df_mov.empty:
        st.info("Nessun movimento presente.")
    else:
        tipo_annuale = st.selectbox("Filtra per Tipo", ["Tutti", "Entrate", "Uscite"], key="tipo_annuale")
        confronta = build_confronto_annuale(df_mov, tipo_annuale)
        if confronta.empty:
            st.info("Nessun dato disponibile per il confronto annuale.")
        else:
            st.dataframe(stile_confronto_annuale(confronta), use_container_width=True, hide_index=True)

            entrate_totali = df_mov.loc[df_mov["Tipo"] == "Entrate", "Importo_Num"].sum()
            uscite_totali = df_mov.loc[df_mov["Tipo"] == "Uscite", "Importo_Num"].sum()
            m1, m2, m3 = st.columns(3)
            m1.metric("Entrate complessive", format_euro_it(entrate_totali))
            m2.metric("Uscite complessive", format_euro_it(uscite_totali))
            m3.metric("Differenza complessiva", format_euro_it(entrate_totali - uscite_totali))

with tab_grafici:
    st.subheader("Analisi grafica")
    if df_mov.empty:
        st.info("Nessun dato disponibile per i grafici.")
    else:
        anni_g = sorted(df_mov["Anno"].unique().tolist(), reverse=True)
        anno_g_sel = st.selectbox("Anno di riferimento", anni_g, key="anno_grafici")
        df_g = df_mov[df_mov["Anno"] == anno_g_sel].copy()
        df_g["Mese_Ord"] = df_g["Mese_Num"].map(MESI_ITA)
        mensile = (df_g.groupby(["Mese_Num", "Mese_Ord", "Tipo"], as_index=False)["Importo_Num"]
                   .sum().sort_values("Mese_Num"))
        fig_bar = px.bar(mensile, x="Mese_Ord", y="Importo_Num", color="Tipo", barmode="group",
                         title=f"Entrate vs Uscite per mese ({anno_g_sel})",
                         labels={"Mese_Ord": "Mese", "Importo_Num": "Importo (€)"},
                         hover_data={"Importo_Num": ":,.2f"})
        fig_bar.update_layout(separators=",.", yaxis_tickformat=",.2f")
        st.plotly_chart(fig_bar, use_container_width=True, config={"locale": "it"})

        usc_macro = (df_g[df_g["Tipo"] == "Uscite"]
                     .groupby(["Blocco", "Macro_Categoria"], as_index=False)["Importo_Num"].sum())
        if not usc_macro.empty:
            fig_pie = px.pie(usc_macro, values="Importo_Num", names="Macro_Categoria",
                             title=f"Ripartizione Uscite per Macro Categoria ({anno_g_sel})",
                             hover_data={"Importo_Num": ":,.2f"})
            fig_pie.update_layout(separators=",.")
            fig_pie.update_traces(texttemplate="%{label}<br>%{value:,.2f} € (%{percent})",
                                  hovertemplate="%{label}<br>%{value:,.2f} € (%{percent})<extra></extra>")
            st.plotly_chart(fig_pie, use_container_width=True, config={"locale": "it"})
