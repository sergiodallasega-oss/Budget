from datetime import date, datetime
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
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


def format_importo_csv(val):
    return f"{val:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def format_numero_it(val):
    if pd.isna(val):
        return ""
    return f"{float(val):,.2f}".translate(str.maketrans({",": ".", ".": ","}))


def format_euro_it(val):
    return f"€ {format_numero_it(val)}"


@st.cache_data(ttl=60)
def load_data():
    resp = requests.get(
        st.secrets["apps_script_url"],
        params={"token": st.secrets["apps_script_token"]},
        timeout=20,
    )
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
        df_mov["Data_Str"] = df_mov["Data_Inserimento"].astype(str).str[:10]
        df_mov["Periodo"] = df_mov.apply(
            lambda r: f"{r['Mese_Num']:02d}/{r['Anno']}" if r["Anno"] > 0 and r["Mese_Num"] > 0 else str(r["Data_Str"])[0:7],
            axis=1,
        )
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
    row = [
        next_id,
        data_rif.isoformat(),
        anno,
        mese,
        MESI_ITA[mese],
        blocco,
        macro,
        sottocat,
        note.strip(),
        format_importo_csv(importo),
        prog,
        tipo,
        macro,
        sottocat,
    ]
    send_action({"action": "append", "row": row})


def update_movimento(row_orig, data_ins, tipo, blocco, macro, sottocat, importo, note):
    mov_id = int(row_orig["ID_Num"])
    prog = int(pd.to_numeric(row_orig.get("Progressivo", 1), errors="coerce") or 1)
    row = [
        mov_id,
        data_ins.isoformat(),
        data_ins.year,
        data_ins.month,
        MESI_ITA[data_ins.month],
        blocco,
        macro,
        sottocat,
        note.strip(),
        format_importo_csv(importo),
        prog,
        tipo,
        macro,
        sottocat,
    ]
    send_action({"action": "update", "id": mov_id, "row": row})


def delete_movimento(mov_id):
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

    def agg_mese(gruppo_df: pd.DataFrame) -> dict:
        per_mese = gruppo_df.groupby("Mese_Num")["Importo_Num"].sum().to_dict()
        riga = {MESI_ITA[m]: float(per_mese.get(m, 0.0)) for m in mesi_presenti}
        tot_anno = sum(riga.values())
        riga["Totale Anno"] = tot_anno
        riga["Media Mensile"] = tot_anno / max(len(mesi_presenti), 1)
        return riga

    righe = []
    for tipo_val, g_tipo in df_sub.groupby("Tipo", sort=True):
        for blocco_val, g_blocco in g_tipo.groupby("Blocco", sort=True):
            for macro_val, g_macro in g_blocco.groupby("Macro_Categoria", sort=True):
                for sub_val, g_sub in g_macro.groupby("Sottocategoria", sort=True):
                    base_vals = agg_mese(g_sub)
                    righe.append({
                        "Voce": f"    • {sub_val}",
                        "Tipo": tipo_val,
                        "Blocco": blocco_val,
                        "Macro Categoria": macro_val,
                        "Sottocategoria": sub_val,
                        "Livello": "Dettaglio",
                        **base_vals,
                    })

                macro_vals = agg_mese(g_macro)
                righe.append({
                    "Voce": f"  ▸ Totale {macro_val}",
                    "Tipo": tipo_val,
                    "Blocco": blocco_val,
                    "Macro Categoria": macro_val,
                    "Sottocategoria": "",
                    "Livello": "Subtotale Macro",
                    **macro_vals,
                })

            blocco_vals = agg_mese(
