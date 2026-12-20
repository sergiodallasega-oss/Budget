from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

st.set_page_config(page_title="Budget Sergio", page_icon="Budget-images.png", layout="wide")

MESI_ITA = {
    1: "Gennaio", 2: "Febbraio", 3: "Marzo", 4: "Aprile",
    5: "Maggio", 6: "Giugno", 7: "Luglio", 8: "Agosto",
    9: "Settembre", 10: "Ottobre", 11: "Novembre", 12: "Dicembre",
}
NOME_MESE_TO_NUM = {v: k for k, v in MESI_ITA.items()}


def parse_importo(val) -> float:
    if pd.isna(val):
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace("€", "").replace(" ", "")
    if not s:
        return 0.0
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(Decimal(s))
    except Exception:
        return 0.0


def format_importo_csv(val: float) -> str:
    q = Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{q:.2f}".replace(".", ",")


def format_numero_it(val) -> str:
    if pd.isna(val):
        return ""
    return f"{float(val):,.2f}".translate(str.maketrans({",": ".", ".": ","}))


def format_euro_it(val) -> str:
    return f"€ {format_numero_it(val)}"


@st.cache_data(ttl=600)
def load_data():
    resp = requests.get(
        st.secrets["apps_script_url"],
        params={"token": st.secrets["apps_script_token"]},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, dict) and "error" in data:
        raise PermissionError(data["error"])

    df_cat = pd.DataFrame(data.get("categorie", []))
    df_mov = pd.DataFrame(data.get("movimenti", []))

    if not df_cat.empty:
        for col in ["Tipo", "Blocco", "Macro_Categoria", "Sottocategoria"]:
            if col not in df_cat.columns:
                df_cat[col] = ""
            df_cat[col] = df_cat[col].astype(str).str.strip()
            df_cat.loc[df_cat[col].isin(["", "nan", "None"]), col] = pd.NA

    if not df_mov.empty:
        for col, default in [
            ("Importo", 0.0),
            ("Anno", 0),
            ("Mese_Num", 0),
            ("ID", 0),
            ("Data_Inserimento", ""),
            ("Note", ""),
            ("Progressivo", 1),
        ]:
            if col not in df_mov.columns:
                df_mov[col] = default

        df_mov["Importo_Num"] = df_mov["Importo"].apply(parse_importo)
        df_mov["Anno"] = pd.to_numeric(df_mov["Anno"], errors="coerce").fillna(0).astype(int)
        df_mov["Mese_Num"] = pd.to_numeric(df_mov["Mese_Num"], errors="coerce").fillna(0).astype(int)
        df_mov["ID_Num"] = pd.to_numeric(df_mov["ID"], errors="coerce").fillna(0).astype(int)
        df_mov["Data_Str"] = df_mov["Data_Inserimento"].astype(str).str[:10]
        df_mov["Mese_Nome"] = df_mov["Mese_Num"].map(MESI_ITA).fillna("")
        df_mov["Periodo"] = df_mov.apply(
            lambda r: f"{r['Mese_Num']:02d}/{r['Anno']}"
            if r["Anno"] > 0 and 1 <= r["Mese_Num"] <= 12
            else str(r["Data_Str"])[0:7],
            axis=1,
        )
    else:
        df_mov = pd.DataFrame(
            columns=[
                "ID_Num", "Data_Str", "Anno", "Mese_Num", "Mese_Nome", "Periodo",
                "Tipo", "Blocco", "Macro_Categoria", "Sottocategoria",
                "Importo_Num", "Note", "Progressivo",
            ]
        )

    return df_cat, df_mov


def send_action(payload: dict):
    body = dict(payload)
    body["token"] = st.secrets["apps_script_token"]
    resp = requests.post(st.secrets["apps_script_url"], json=body, timeout=20)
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


def build_row(mov_id, data_rif: date, tipo, blocco, macro, sottocat, importo: float, note: str, prog: int):
    return [
        int(mov_id),
        data_rif.isoformat(),
        int(data_rif.year),
        int(data_rif.month),
        MESI_ITA[data_rif.month],
        blocco,
        macro,
        sottocat,
        (note or "").strip(),
        format_importo_csv(importo),
        int(prog),
        tipo,
        macro,
        sottocat,
    ]


def append_movimento(df_mov, anno, mese, tipo, blocco, macro, sottocat, importo, note):
    data_rif = date(anno, mese, 1)
    next_id = int(df_mov["ID_Num"].max()) + 1 if not df_mov.empty else 1
    if not df_mov.empty and "Progressivo" in df_mov.columns:
        mask = (df_mov["Anno"] == anno) & (df_mov["Mese_Num"] == mese)
        max_prog = pd.to_numeric(df_mov.loc[mask, "Progressivo"], errors="coerce").max()
        prog = int(max_prog) + 1 if pd.notna(max_prog) else 1
    else:
        prog = 1
    row = build_row(next_id, data_rif, tipo, blocco, macro, sottocat, importo, note, prog)
    send_action({"action": "append", "row": row})


def update_movimento(row_orig, data_ins: date, tipo, blocco, macro, sottocat, importo, note):
    mov_id = int(row_orig["ID_Num"])
    prog = int(pd.to_numeric(row_orig.get("Progressivo", 1), errors="coerce") or 1)
    row = build_row(mov_id, data_ins, tipo, blocco, macro, sottocat, importo, note, prog)
    send_action({"action": "update", "id": mov_id, "row": row})


def delete_movimento(mov_id):
    send_action({"action": "delete", "id": int(mov_id)})


def build_riepilogo_con_subtotali(df_anno_base: pd.DataFrame, tipo_filtro: str) -> pd.DataFrame:
    df_sub = df_anno_base.copy()
    if tipo_filtro != "Tutti":
        df_sub = df_sub[df_sub["Tipo"] == tipo_filtro]

    if df_sub.empty:
        return pd.DataFrame()

    mesi_presenti = sorted(m for m in df_sub["Mese_Num"].dropna().unique().astype(int) if 1 <= m <= 12)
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
                    righe.append({
                        "Voce": f"    • {sub_val}",
                        "Tipo": tipo_val,
                        "Blocco": blocco_val,
                        "Macro Categoria": macro_val,
                        "Livello": "Dettaglio",
                        **agg_mese(g_sub),
                    })
                righe.append({
                    "Voce": f"  ▸ Totale {macro_val}",
                    "Tipo": tipo_val,
                    "Blocco": blocco_val,
                    "Macro Categoria": macro_val,
                    "Livello": "Subtotale Macro",
                    **agg_mese(g_macro),
                })
            righe.append({
                "Voce": f"■ Totale Blocco: {blocco_val}",
                "Tipo": tipo_val,
                "Blocco": blocco_val,
                "Macro Categoria": "",
                "Livello": "Subtotale Blocco",
                **agg_mese(g_blocco),
            })

    ent_mese = df_anno_base[df_anno_base["Tipo"] == "Entrate"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()
    usc_mese = df_anno_base[df_anno_base["Tipo"] == "Uscite"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()
    saldo_vals = {MESI_ITA[m]: float(ent_mese.get(m, 0.0)) - float(usc_mese.get(m, 0.0)) for m in mesi_presenti}
    tot_saldo = sum(saldo_vals.values())
    saldo_vals["Totale Anno"] = tot_saldo
    saldo_vals["Media Mensile"] = tot_saldo / max(len(mesi_presenti), 1)

    righe.append({
        "Voce": "⚖️ SALDO NETTO MENSILE (Entrate - Uscite)",
        "Tipo": "Riepilogo",
        "Blocco": "",
        "Macro Categoria": "",
        "Livello": "Saldo Netto",
        **saldo_vals,
    })

    colonne_finali = ["Voce", "Tipo", "Blocco", "Macro Categoria", "Livello"] + nomi_mesi + ["Totale Anno", "Media Mensile"]
    return pd.DataFrame(righe)[colonne_finali]


def build_riepilogo_macro_per_anno(df_mov_base: pd.DataFrame, tipo_filtro: str) -> pd.DataFrame:
    df_sub = df_mov_base[df_mov_base["Anno"] > 0].copy()
    if tipo_filtro != "Tutti":
        df_sub = df_sub[df_sub["Tipo"] == tipo_filtro]

    if df_sub.empty:
        return pd.DataFrame()

    anni_ordinati = sorted(df_sub["Anno"].unique().astype(int).tolist())
    col_anni = [str(a) for a in anni_ordinati]

    righe = []
    for tipo_val, g_tipo in df_sub.groupby("Tipo", sort=True):
        for macro_val, g_macro in g_tipo.groupby("Macro_Categoria", sort=True):
            macro_nome = "" if pd.isna(macro_val) else str(macro_val).strip()
            per_anno = g_macro.groupby("Anno")["Importo_Num"].sum().to_dict()
            riga = {
                "Tipo": tipo_val,
                "Macro Categoria": macro_nome,
                "RigaTipo": tipo_val,
            }
            for a in anni_ordinati:
                riga[str(a)] = float(per_anno.get(a, 0.0))
            riga["Totale"] = sum(riga[str(a)] for a in anni_ordinati)
            righe.append(riga)

    df_all_anni = df_mov_base[df_mov_base["Anno"] > 0]
    ent_a_map = df_all_anni[df_all_anni["Tipo"] == "Entrate"].groupby("Anno")["Importo_Num"].sum().to_dict()
    usc_a_map = df_all_anni[df_all_anni["Tipo"] == "Uscite"].groupby("Anno")["Importo_Num"].sum().to_dict()

    riga_tot_ent = {"Tipo": "Riepilogo", "Macro Categoria": "Totale Entrate", "RigaTipo": "Entrate"}
    riga_tot_usc = {"Tipo": "Riepilogo", "Macro Categoria": "Totale Uscite", "RigaTipo": "Uscite"}
    riga_saldo_a = {"Tipo": "Riepilogo", "Macro Categoria": "Saldo Netto (Entrate - Uscite)", "RigaTipo": "Saldo"}

    for a in anni_ordinati:
        col_a = str(a)
        e_val = float(ent_a_map.get(a, 0.0))
        u_val = float(usc_a_map.get(a, 0.0))
        riga_tot_ent[col_a] = e_val
        riga_tot_usc[col_a] = u_val
        riga_saldo_a[col_a] = e_val - u_val

    riga_tot_ent["Totale"] = sum(riga_tot_ent[c] for c in col_anni)
    riga_tot_usc["Totale"] = sum(riga_tot_usc[c] for c in col_anni)
    riga_saldo_a["Totale"] = sum(riga_saldo_a[c] for c in col_anni)

    righe.extend([riga_tot_ent, riga_tot_usc, riga_saldo_a])
    return pd.DataFrame(righe)


def filtra_parole_chiave(df: pd.DataFrame, query_str: str, logica: str = "AND") -> pd.DataFrame:
    tokens = [t.strip().lower() for t in (query_str or "").replace(",", " ").split() if t.strip()]
    if not tokens or df.empty:
        return df

    testo_ricerca = (
        df["ID_Num"].astype(str) + " "
        + df["Periodo"].astype(str) + " "
        + df["Tipo"].astype(str) + " "
        + df["Blocco"].astype(str) + " "
        + df["Macro_Categoria"].astype(str) + " "
        + df["Sottocategoria"].astype(str) + " "
        + df["Note"].astype(str)
    ).str.lower()

    if logica == "OR":
        mask = pd.Series(False, index=df.index)
        for tok in tokens:
            mask = mask | testo_ricerca.str.contains(tok, regex=False, na=False)
    else:
        mask = pd.Series(True, index=df.index)
        for tok in tokens:
            mask = mask & testo_ricerca.str.contains(tok, regex=False, na=False)

    return df[mask]


st.title("📊 Budget Sergio — Web App")

try:
    df_cat, df_mov = load_data()
except Exception as e:
    st.error("Errore di connessione con Google Sheets (Apps Script). Verifica URL e token nei Secrets.")
    st.exception(e)
    st.stop()

tab_ins, tab_storico, tab_pivot, tab_grafici = st.tabs([
    "➕ Inserimento",
    "📜 Storico / Modifica",
    "📋 Tabelle Mesi/Anni",
    "📈 Grafici",
])

with tab_ins:
    st.subheader("Nuovo movimento")
    oggi = date.today()
    anni_opzioni = list(range(oggi.year - 2, oggi.year + 3))
    idx_anno_oggi = anni_opzioni.index(oggi.year) if oggi.year in anni_opzioni else 0
    mesi_opzioni = list(range(1, 13))
    idx_mese_oggi = mesi_opzioni.index(oggi.month)

    c1, c2 = st.columns(2)
    with c1:
        anno_ins = st.selectbox("Anno", anni_opzioni, index=idx_anno_oggi)
    with c2:
        mese_ins = st.selectbox(
            "Mese",
            mesi_opzioni,
            index=idx_mese_oggi,
            format_func=lambda m: f"{m:02d} - {MESI_ITA[m]}",
        )

    df_cat_clean = df_cat.dropna(subset=["Sottocategoria"]).copy() if not df_cat.empty else pd.DataFrame()
    if df_cat_clean.empty:
        st.warning("Nessuna categoria valida trovata nel foglio Categorie.")
    else:
        conteggio_sub = df_cat_clean["Sottocategoria"].value_counts()
        opzioni_micro = {}
        for _, r in df_cat_clean.sort_values("Sottocategoria").iterrows():
            sub_nome = str(r["Sottocategoria"]).strip()
            macro_nome = "" if pd.isna(r["Macro_Categoria"]) else str(r["Macro_Categoria"]).strip()
            etichetta = f"{sub_nome} ({macro_nome})" if conteggio_sub[sub_nome] > 1 and macro_nome else sub_nome
            opzioni_micro[etichetta] = {
                "tipo": "" if pd.isna(r["Tipo"]) else str(r["Tipo"]).strip(),
                "blocco": "" if pd.isna(r["Blocco"]) else str(r["Blocco"]).strip(),
                "macro": macro_nome,
                "sottocat": sub_nome,
            }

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
                try:
                    append_movimento(
                        df_mov, anno_ins, mese_ins,
                        dati_cat["tipo"], dati_cat["blocco"], dati_cat["macro"], dati_cat["sottocat"],
                        importo_val, note_val,
                    )
                    st.cache_data.clear()
                    st.success("Movimento salvato correttamente!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Errore durante il salvataggio: {e}")

    st.divider()
    st.subheader("🕒 Ultimi movimenti inseriti")
    if df_mov.empty:
        st.info("Nessun movimento registrato al momento.")
    else:
        n_ultimi = st.selectbox("Numero di movimenti da mostrare", [5, 10, 20], index=0, key="ultimi_n")
        df_ultimi = df_mov.sort_values("ID_Num", ascending=False).head(n_ultimi).copy()
        col_ult = ["ID_Num", "Periodo", "Sottocategoria", "Importo_Num", "Note", "Tipo"]
        st.dataframe(
            df_ultimi[col_ult].rename(columns={
                "ID_Num": "ID",
                "Sottocategoria": "Categoria",
                "Importo_Num": "Importo (€)",
            }),
            use_container_width=True,
            hide_index=True,
        )

with tab_storico:
    st.subheader("Storico movimenti — Ricerca e filtri")
    if df_mov.empty:
        st.info("Nessun movimento presente.")
    else:
        if st.button("🔄 Azzera filtri", key="st_reset"):
            for k in [
                "st_anno", "st_mese", "st_tipo", "st_blocco", "st_macro", "st_sub",
                "st_cerca", "st_logica", "st_min", "st_max", "st_limit",
            ]:
                st.session_state.pop(k, None)
            st.rerun()

        f1, f2, f3, f4 = st.columns(4)
        with f1:
            anni_st = ["Tutti"] + sorted([a for a in df_mov["Anno"].unique() if a > 0], reverse=True)
            anno_st = st.selectbox("Anno", anni_st, key="st_anno")
        with f2:
            mesi_st = ["Tutti"] + [MESI_ITA[m] for m in range(1, 13)]
            mese_st = st.selectbox("Mese", mesi_st, key="st_mese")
        with f3:
            tipi_st = ["Tutti"] + sorted([t for t in df_mov["Tipo"].dropna().unique() if str(t).strip()])
            tipo_st = st.selectbox("Tipo", tipi_st, key="st_tipo")
        with f4:
            blocchi_src = df_mov if tipo_st == "Tutti" else df_mov[df_mov["Tipo"] == tipo_st]
            blocchi_st = ["Tutti"] + sorted([b for b in blocchi_src["Blocco"].dropna().unique() if str(b).strip()])
            blocco_st = st.selectbox("Blocco", blocchi_st, key="st_blocco")

        f5, f6, f7, f8 = st.columns([2, 2, 1, 1])
        with f5:
            macro_src = blocchi_src if blocco_st == "Tutti" else blocchi_src[blocchi_src["Blocco"] == blocco_st]
            macro_st_opts = ["Tutti"] + sorted([m for m in macro_src["Macro_Categoria"].dropna().unique() if str(m).strip()])
            macro_st = st.selectbox("Macro Categoria", macro_st_opts, key="st_macro")
        with f6:
            sub_src = macro_src if macro_st == "Tutti" else macro_src[macro_src["Macro_Categoria"] == macro_st]
            sub_st_opts = ["Tutti"] + sorted([s for s in sub_src["Sottocategoria"].dropna().unique() if str(s).strip()])
            sub_st = st.selectbox("Sottocategoria", sub_st_opts, key="st_sub")
        with f7:
            min_imp = st.number_input("Importo min (€)", min_value=0.0, value=0.0, step=10.0, format="%.2f", key="st_min")
        with f8:
            max_imp = st.number_input("Importo max (€) (0=∞)", min_value=0.0, value=0.0, step=10.0, format="%.2f", key="st_max")

        rk1, rk2, rk3 = st.columns([4, 1, 1])
        with rk1:
            cerca_txt = st.text_input(
                "Parole chiave (anche multiple, separate da spazio o virgola)",
                placeholder="es. affitto bolletta gennaio",
                key="st_cerca",
            )
        with rk2:
            logica_kw = st.selectbox("Logica", ["AND", "OR"], key="st_logica")
        with rk3:
            limite_righe = st.selectbox("Max righe", [50, 100, 250, 500], index=0, key="st_limit")

        df_st = df_mov.sort_values("ID_Num", ascending=False).copy()
        if anno_st != "Tutti":
            df_st = df_st[df_st["Anno"] == anno_st]
        if mese_st != "Tutti":
            df_st = df_st[df_st["Mese_Num"] == NOME_MESE_TO_NUM[mese_st]]
        if tipo_st != "Tutti":
            df_st = df_st[df_st["Tipo"] == tipo_st]
        if blocco_st != "Tutti":
            df_st = df_st[df_st["Blocco"] == blocco_st]
        if macro_st != "Tutti":
            df_st = df_st[df_st["Macro_Categoria"] == macro_st]
        if sub_st != "Tutti":
            df_st = df_st[df_st["Sottocategoria"] == sub_st]
        if min_imp > 0:
            df_st = df_st[df_st["Importo_Num"] >= min_imp]
        if max_imp > 0:
            df_st = df_st[df_st["Importo_Num"] <= max_imp]
        if cerca_txt.strip():
            df_st = filtra_parole_chiave(df_st, cerca_txt, logica=logica_kw)

        tot_filtrato = float(df_st["Importo_Num"].sum()) if not df_st.empty else 0.0
        media_filtrata = float(df_st["Importo_Num"].mean()) if not df_st.empty else 0.0
        k1, k2, k3 = st.columns(3)
        k1.metric("Movimenti trovati", len(df_st))
        k2.metric("Totale filtrato", format_euro_it(tot_filtrato))
        k3.metric("Importo medio", format_euro_it(media_filtrata))

        df_st_vis = df_st.head(int(limite_righe))
        colonne_vis = ["ID_Num", "Periodo", "Tipo", "Blocco", "Macro_Categoria", "Sottocategoria", "Importo_Num", "Note"]
        st.dataframe(
            df_st_vis[colonne_vis].rename(columns={"ID_Num": "ID", "Importo_Num": "Importo (€)"}),
            use_container_width=True,
            hide_index=True,
        )

        st.divider()
        st.subheader("✏️ Modifica o 🗑️ Elimina un movimento")

        if df_st.empty:
            st.info("Nessun movimento corrisponde ai filtri sopra.")
        elif df_cat.empty:
            st.warning("Categorie non disponibili per la modifica.")
        else:
            opzioni_mov = {
                int(r["ID_Num"]): f"ID {int(r['ID_Num'])} | {r['Periodo']} | {r['Macro_Categoria']} - {r['Sottocategoria']} | € {r['Importo_Num']:.2f}"
                for _, r in df_st_vis.iterrows()
            }
            id_scelto = st.selectbox(
                f"Seleziona movimento (mostrati i primi {int(limite_righe)} filtrati)",
                options=list(opzioni_mov.keys()),
                format_func=lambda x: opzioni_mov[x],
            )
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
                edit_imp = st.number_input(
                    "Importo (€)", min_value=0.0, value=float(riga_sel["Importo_Num"]),
                    step=1.0, format="%.2f", key=f"ed_imp_{id_scelto}",
                )

            df_e1 = df_cat[df_cat["Tipo"] == edit_tipo]
            blocchi_ed = sorted(df_e1["Blocco"].dropna().unique().tolist()) or [""]
            idx_blocco = blocchi_ed.index(riga_sel["Blocco"]) if riga_sel["Blocco"] in blocchi_ed else 0
            edit_blocco = st.selectbox("Blocco", blocchi_ed, index=idx_blocco, key=f"ed_blocco_{id_scelto}")

            df_e2 = df_e1[df_e1["Blocco"] == edit_blocco]
            macro_ed = sorted(df_e2["Macro_Categoria"].dropna().unique().tolist()) or [""]
            idx_macro = macro_ed.index(riga_sel["Macro_Categoria"]) if riga_sel["Macro_Categoria"] in macro_ed else 0
            edit_macro = st.selectbox("Macro Categoria", macro_ed, index=idx_macro, key=f"ed_macro_{id_scelto}")

            df_e3 = df_e2[df_e2["Macro_Categoria"] == edit_macro]
            sub_ed = sorted(df_e3["Sottocategoria"].dropna().unique().tolist()) or [""]
            idx_sub = sub_ed.index(riga_sel["Sottocategoria"]) if riga_sel["Sottocategoria"] in sub_ed else 0
            edit_sub = st.selectbox("Sottocategoria", sub_ed, index=idx_sub, key=f"ed_sub_{id_scelto}")

            note_attuale = "" if pd.isna(riga_sel["Note"]) else str(riga_sel["Note"])
            edit_note = st.text_input("Note", value=note_attuale, key=f"ed_note_{id_scelto}")

            b_upd, b_del = st.columns(2)
            with b_upd:
                if st.button("💾 Salva modifiche", type="primary", use_container_width=True):
                    if edit_imp <= 0:
                        st.warning("L'importo deve essere maggiore di zero.")
                    else:
                        try:
                            update_movimento(riga_sel, edit_data, edit_tipo, edit_blocco, edit_macro, edit_sub, edit_imp, edit_note)
                            st.cache_data.clear()
                            st.success(f"Movimento ID {id_scelto} aggiornato!")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Errore durante l'aggiornamento: {e}")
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
        anni_disp = sorted([a for a in df_mov["Anno"].unique() if a > 0], reverse=True)
        col_a, col_b = st.columns(2)
        with col_a:
            anno_sel = st.selectbox("Seleziona anno", anni_disp, key="pivot_anno")
        with col_b:
            tipo_filtro = st.selectbox("Filtra per Tipo", ["Tutti", "Entrate", "Uscite"], key="pivot_tipo")

        df_anno_base = df_mov[df_mov["Anno"] == anno_sel].copy()
        if df_anno_base.empty:
            st.info("Nessun dato per l'anno selezionato.")
        else:
            pivot_display = build_riepilogo_con_subtotali(df_anno_base, tipo_filtro)
            if pivot_display.empty:
                st.info("Nessun dato per i filtri selezionati.")
            else:
                num_cols = [
                    c for c in pivot_display.columns
                    if c not in ["Voce", "Tipo", "Blocco", "Macro Categoria", "Livello"]
                ]

                def stile_celle_entrate_uscite(row):
                    liv = row["Livello"]
                    tipo_r = row["Tipo"]
                    peso = " font-weight: 700;" if liv in ("Subtotale Blocco", "Subtotale Macro", "Saldo Netto") else ""
                    base_cell = f"color: #111827; background-color: #ffffff;{peso}"
                    stili = []
                    for col in pivot_display.columns:
                        if col not in num_cols:
                            stili.append(base_cell)
                            continue
                        val = row[col]
                        if liv == "Saldo Netto":
                            bg = "#bbf7d0" if val > 0 else ("#fecaca" if val < 0 else "#f3f4f6")
                            stili.append(f"color: #111827; background-color: {bg}; font-weight: 700;")
                        elif tipo_r == "Entrate":
                            bg = "#dcfce7" if liv in ("Subtotale Blocco", "Subtotale Macro") else "#f0fdf4"
                            stili.append(f"color: #111827; background-color: {bg};{peso}")
                        elif tipo_r == "Uscite":
                            bg = "#fee2e2" if liv in ("Subtotale Blocco", "Subtotale Macro") else "#fef2f2"
                            stili.append(f"color: #111827; background-color: {bg};{peso}")
                        else:
                            stili.append(base_cell)
                    return stili

                styled = (
                    pivot_display.style
                    .apply(stile_celle_entrate_uscite, axis=1)
                    .format({col: format_numero_it for col in num_cols})
                    .set_properties(**{"text-align": "right"}, subset=num_cols)
                    .set_properties(**{"text-align": "left"}, subset=["Voce"])
                )
                st.dataframe(
                    styled,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Tipo": None,
                        "Blocco": None,
                        "Macro Categoria": None,
                        "Livello": None,
                    },
                )

            ent_anno = df_anno_base[df_anno_base["Tipo"] == "Entrate"]["Importo_Num"].sum()
            usc_anno = df_anno_base[df_anno_base["Tipo"] == "Uscite"]["Importo_Num"].sum()
            saldo_anno = ent_anno - usc_anno

            m1, m2, m3 = st.columns(3)
            m1.metric("Totale Entrate", format_euro_it(ent_anno))
            m2.metric("Totale Uscite", format_euro_it(usc_anno))
            m3.metric("Saldo Netto", format_euro_it(saldo_anno), delta=format_euro_it(saldo_anno))

            st.markdown("### 🧩 Riepilogo per Blocco, Totale e Differenza Mensile")
            mesi_ordinati = sorted(m for m in df_anno_base["Mese_Num"].dropna().unique().astype(int) if 1 <= m <= 12)
            nomi_mesi_p = [MESI_ITA[m] for m in mesi_ordinati]

            df_blocco_src = df_anno_base if tipo_filtro == "Tutti" else df_anno_base[df_anno_base["Tipo"] == tipo_filtro]

            righe_blocchi = []
            for (t_val, b_val), grp in df_blocco_src.groupby(["Tipo", "Blocco"], sort=True):
                per_m = grp.groupby("Mese_Num")["Importo_Num"].sum().to_dict()
                riga_b = {"Tipo": t_val, "Blocco": b_val, "RigaTipo": t_val}
                for m in mesi_ordinati:
                    riga_b[MESI_ITA[m]] = float(per_m.get(m, 0.0))
                riga_b["Totale"] = sum(riga_b[MESI_ITA[m]] for m in mesi_ordinati)
                righe_blocchi.append(riga_b)

            ent_m_map = df_anno_base[df_anno_base["Tipo"] == "Entrate"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()
            usc_m_map = df_anno_base[df_anno_base["Tipo"] == "Uscite"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()

            riga_tot_ent = {"Tipo": "Riepilogo", "Blocco": "Totale Entrate", "RigaTipo": "Entrate"}
            riga_tot_usc = {"Tipo": "Riepilogo", "Blocco": "Totale Uscite", "RigaTipo": "Uscite"}
            riga_diff_m = {"Tipo": "Riepilogo", "Blocco": "Differenza Mensile (Entrate - Uscite)", "RigaTipo": "Differenza"}

            for m in mesi_ordinati:
                nome_m = MESI_ITA[m]
                e_val = float(ent_m_map.get(m, 0.0))
                u_val = float(usc_m_map.get(m, 0.0))
                riga_tot_ent[nome_m] = e_val
                riga_tot_usc[nome_m] = u_val
                riga_diff_m[nome_m] = e_val - u_val

            riga_tot_ent["Totale"] = sum(riga_tot_ent[nome_m] for nome_m in nomi_mesi_p)
            riga_tot_usc["Totale"] = sum(riga_tot_usc[nome_m] for nome_m in nomi_mesi_p)
            riga_diff_m["Totale"] = sum(riga_diff_m[nome_m] for nome_m in nomi_mesi_p)

            righe_blocchi.extend([riga_tot_ent, riga_tot_usc, riga_diff_m])
            cols_blocco = ["Tipo", "Blocco"] + nomi_mesi_p + ["Totale"]
            df_blocchi_full = pd.DataFrame(righe_blocchi)
            df_blocchi_vis = df_blocchi_full[cols_blocco]
            mesi_e_tot = nomi_mesi_p + ["Totale"]

            def stile_blocchi_entrate_uscite(row):
                r_tipo = df_blocchi_full.loc[row.name, "RigaTipo"]
                peso = " font-weight: 700;" if r_tipo in ("Entrate", "Uscite", "Differenza") else ""
                base_cell = f"color: #111827; background-color: #ffffff;{peso}"
                stili = []
                for col in cols_blocco:
                    if col not in mesi_e_tot:
                        stili.append(base_cell)
                        continue
                    val = row[col]
                    if r_tipo == "Entrate":
                        stili.append("color: #111827; background-color: #dcfce7; font-weight: 600;")
                    elif r_tipo == "Uscite":
                        stili.append("color: #111827; background-color: #fee2e2; font-weight: 600;")
                    elif r_tipo == "Differenza":
                        bg = "#bbf7d0" if val > 0 else ("#fecaca" if val < 0 else "#f3f4f6")
                        stili.append(f"color: #111827; background-color: {bg}; font-weight: 700;")
                    else:
                        stili.append(base_cell)
                return stili

            styled_blocchi = (
                df_blocchi_vis.style
                .apply(stile_blocchi_entrate_uscite, axis=1)
                .format({col: format_numero_it for col in mesi_e_tot})
                .set_properties(**{"text-align": "right"}, subset=mesi_e_tot)
                .set_properties(**{"text-align": "left"}, subset=["Tipo", "Blocco"])
            )
            st.dataframe(styled_blocchi, use_container_width=True, hide_index=True)

            st.markdown("### 📅 Riepilogo per Macro Categoria e Anno")
            df_macro_anno_full = build_riepilogo_macro_per_anno(df_mov, tipo_filtro)
            if df_macro_anno_full.empty:
                st.info("Nessun dato annuale disponibile per il filtro selezionato.")
            else:
                anni_cols_vis = [
                    c for c in df_macro_anno_full.columns
                    if c not in ["Tipo", "Macro Categoria", "RigaTipo", "Totale"]
                ]
                num_cols_ma = anni_cols_vis + ["Totale"]
                cols_ma_vis = ["Tipo", "Macro Categoria"] + num_cols_ma
                df_macro_anno_vis = df_macro_anno_full[cols_ma_vis]

                def stile_macro_anno(row):
                    r_tipo = df_macro_anno_full.loc[row.name, "RigaTipo"]
                    is_summary = r_tipo in ("Entrate", "Uscite", "Saldo") and row["Tipo"] == "Riepilogo"
                    peso = " font-weight: 700;" if is_summary else ""
                    base_cell = f"color: #111827; background-color: #ffffff;{peso}"
                    stili = []
                    for col in cols_ma_vis:
                        if col not in num_cols_ma:
                            stili.append(base_cell)
                            continue
                        val = row[col]
                        if r_tipo == "Entrate":
                            bg = "#dcfce7" if is_summary else "#f0fdf4"
                            stili.append(f"color: #111827; background-color: {bg};{peso}")
                        elif r_tipo == "Uscite":
                            bg = "#fee2e2" if is_summary else "#fef2f2"
                            stili.append(f"color: #111827; background-color: {bg};{peso}")
                        elif r_tipo == "Saldo":
                            bg = "#bbf7d0" if val > 0 else ("#fecaca" if val < 0 else "#f3f4f6")
                            stili.append(f"color: #111827; background-color: {bg}; font-weight: 700;")
                        else:
                            stili.append(base_cell)
                    return stili

                styled_ma = (
                    df_macro_anno_vis.style
                    .apply(stile_macro_anno, axis=1)
                    .format({col: format_numero_it for col in num_cols_ma})
                    .set_properties(**{"text-align": "right"}, subset=num_cols_ma)
                    .set_properties(**{"text-align": "left"}, subset=["Tipo", "Macro Categoria"])
                )
                st.dataframe(styled_ma, use_container_width=True, hide_index=True)

with tab_grafici:
    st.subheader("Analisi grafica")
    if df_mov.empty:
        st.info("Nessun dato disponibile per i grafici.")
    else:
        anni_g = sorted([a for a in df_mov["Anno"].unique() if a > 0], reverse=True)
        col_g1, col_g2 = st.columns(2)
        with col_g1:
            anno_g_sel = st.selectbox("Anno di riferimento", anni_g, key="anno_grafici")
        with col_g2:
            tipo_filtro_g = st.selectbox("Filtra per Tipo (confronto annuale)", ["Tutti", "Entrate", "Uscite"], key="grafici_tipo")

        df_g = df_mov[df_mov["Anno"] == anno_g_sel].copy()
        df_g["Mese_Ord"] = df_g["Mese_Num"].map(MESI_ITA)

        st.markdown("### 📊 Riepilogo mensile: Entrate, Uscite e Saldo Netto")
        mesi_ordinati_g = sorted(m for m in df_g["Mese_Num"].dropna().unique().astype(int) if 1 <= m <= 12)
        nomi_mesi_g = [MESI_ITA[m] for m in mesi_ordinati_g]
        ent_m_map_g = df_g[df_g["Tipo"] == "Entrate"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()
        usc_m_map_g = df_g[df_g["Tipo"] == "Uscite"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()

        df_chart_p = pd.DataFrame({
            "Mese": nomi_mesi_g,
            "Entrate": [float(ent_m_map_g.get(m, 0.0)) for m in mesi_ordinati_g],
            "Uscite": [float(usc_m_map_g.get(m, 0.0)) for m in mesi_ordinati_g],
        })
        df_chart_p["Saldo Netto"] = df_chart_p["Entrate"] - df_chart_p["Uscite"]

        fig_pivot = go.Figure()
        fig_pivot.add_trace(go.Bar(
            x=df_chart_p["Mese"], y=df_chart_p["Entrate"], name="Entrate",
            marker=dict(color="#16a34a", cornerradius=6), opacity=0.88,
            hovertemplate="<b>Entrate</b> (%{x}): € %{y:,.2f}<extra></extra>",
        ))
        fig_pivot.add_trace(go.Bar(
            x=df_chart_p["Mese"], y=df_chart_p["Uscite"], name="Uscite",
            marker=dict(color="#dc2626", cornerradius=6), opacity=0.88,
            hovertemplate="<b>Uscite</b> (%{x}): € %{y:,.2f}<extra></extra>",
        ))
        fig_pivot.add_trace(go.Scatter(
            x=df_chart_p["Mese"], y=df_chart_p["Saldo Netto"], name="Saldo Netto",
            mode="lines+markers", line=dict(color="#111827", width=3, shape="spline", smoothing=0.6),
            marker=dict(
                size=9,
                color=["#16a34a" if v >= 0 else "#dc2626" for v in df_chart_p["Saldo Netto"]],
                line=dict(color="#111827", width=1.5),
            ),
            hovertemplate="<b>Saldo Netto</b> (%{x}): € %{y:,.2f}<extra></extra>",
        ))
        fig_pivot.add_hline(y=0, line_dash="dash", line_color="#6b7280", line_width=1.2)
        fig_pivot.update_layout(
            barmode="group", bargap=0.28, bargroupgap=0.1,
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            font=dict(size=12, color="#111827"),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            margin=dict(l=16, r=16, t=45, b=16), hovermode="x unified", separators=",.",
        )
        fig_pivot.update_xaxes(showgrid=False)
        fig_pivot.update_yaxes(title="Importo (€)", showgrid=True, gridcolor="rgba(107, 114, 128, 0.2)", griddash="dot", tickformat=",.2f")
        st.plotly_chart(fig_pivot, use_container_width=True, config={"locale": "it", "displayModeBar": False})

        st.divider()
        st.markdown("### 📅 Confronto annuale per Macro Categoria")
        df_macro_anno_full = build_riepilogo_macro_per_anno(df_mov, tipo_filtro_g)
        if df_macro_anno_full.empty:
            st.info("Nessun dato annuale disponibile per il filtro selezionato.")
        else:
            anni_cols_vis = [
                c for c in df_macro_anno_full.columns
                if c not in ["Tipo", "Macro Categoria", "RigaTipo", "Totale"]
            ]
            df_macro_only = df_macro_anno_full[df_macro_anno_full["Tipo"] != "Riepilogo"].copy()
            if not df_macro_only.empty and anni_cols_vis:
                df_macro_only["Etichetta"] = df_macro_only["Tipo"] + " — " + df_macro_only["Macro Categoria"]
                macro_options = df_macro_only["Etichetta"].tolist()
                default_macros = macro_options[: min(6, len(macro_options))]

                ctrl_col1, ctrl_col2 = st.columns([3, 2])
                with ctrl_col1:
                    selected_macros = st.multiselect(
                        "Macro Categorie da confrontare",
                        options=macro_options,
                        default=default_macros,
                        key="macro_line_select",
                    )
                with ctrl_col2:
                    stile_grafico = st.radio(
                        "Stile grafico",
                        ["Heatmap", "Barre raggruppate", "Barre impilate"],
                        horizontal=True,
                        key="macro_chart_style",
                    )

                df_plot_m = df_macro_only[df_macro_only["Etichetta"].isin(selected_macros)].copy()
                if df_plot_m.empty:
                    st.info("Seleziona almeno una Macro Categoria per visualizzare il grafico.")
                elif stile_grafico == "Heatmap":
                    z_vals = df_plot_m[anni_cols_vis].astype(float).values
                    text_vals = [[format_numero_it(v) for v in row] for row in z_vals]
                    fig_macro = go.Figure(data=go.Heatmap(
                        z=z_vals,
                        x=anni_cols_vis,
                        y=df_plot_m["Etichetta"].tolist(),
                        text=text_vals,
                        texttemplate="%{text}",
                        colorscale="Tealgrn",
                        hovertemplate="<b>%{y}</b><br>Anno %{x}: € %{z:,.2f}<extra></extra>",
                    ))
                    fig_macro.update_layout(
                        title="Intensità annuale per Macro Categoria (€)",
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(0,0,0,0)",
                        font=dict(size=12, color="#111827"),
                        margin=dict(l=16, r=16, t=55, b=16),
                        height=max(320, 42 * len(df_plot_m) + 120),
                    )
                    st.plotly_chart(fig_macro, use_container_width=True, config={"locale": "it", "displayModeBar": False})
                else:
                    palette = ["#0f766e", "#2563eb", "#d97706", "#7c3aed", "#db2777", "#4f46e5", "#0891b2", "#65a30d"]
                    fig_macro = go.Figure()
                    for i, (_, r_m) in enumerate(df_plot_m.iterrows()):
                        y_vals = [float(r_m[a]) for a in anni_cols_vis]
                        fig_macro.add_trace(go.Bar(
                            x=anni_cols_vis,
                            y=y_vals,
                            name=r_m["Etichetta"],
                            marker=dict(color=palette[i % len(palette)], cornerradius=5),
                            hovertemplate=f"<b>{r_m['Etichetta']}</b> (%{{x}}): € %{{y:,.2f}}<extra></extra>",
                        ))

                    if tipo_filtro_g == "Tutti" and stile_grafico == "Barre raggruppate":
                        df_saldo_row = df_macro_anno_full[df_macro_anno_full["RigaTipo"] == "Saldo"]
                        if not df_saldo_row.empty:
                            r_s = df_saldo_row.iloc[0]
                            y_saldo = [float(r_s[a]) for a in anni_cols_vis]
                            fig_macro.add_trace(go.Scatter(
                                x=anni_cols_vis,
                                y=y_saldo,
                                name="Saldo Netto",
                                mode="lines+markers",
                                line=dict(color="#111827", width=3),
                                marker=dict(size=8, color="#111827"),
                                hovertemplate="<b>Saldo Netto</b> (%{x}): € %{y:,.2f}<extra></extra>",
                            ))

                    fig_macro.update_layout(
                        title="Confronto annuale per Macro Categoria",
                        barmode="stack" if stile_grafico == "Barre impilate" else "group",
                        bargap=0.22,
                        plot_bgcolor="rgba(0,0,0,0)",
                        paper_bgcolor="rgba(0,0,0,0)",
                        font=dict(size=12, color="#111827"),
                        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                        margin=dict(l=16, r=16, t=60, b=16),
                        hovermode="x unified",
                        separators=",.",
                    )
                    fig_macro.update_xaxes(title="Anno", showgrid=False)
                    fig_macro.update_yaxes(
                        title="Importo (€)",
                        showgrid=True,
                        gridcolor="rgba(107, 114, 128, 0.2)",
                        griddash="dot",
                        tickformat=",.2f",
                    )
                    st.plotly_chart(fig_macro, use_container_width=True, config={"locale": "it", "displayModeBar": False})

        st.divider()
        mensile = (
            df_g.groupby(["Mese_Num", "Mese_Ord", "Tipo"], as_index=False)["Importo_Num"]
            .sum()
            .sort_values("Mese_Num")
        )
        fig_bar = px.bar(
            mensile, x="Mese_Ord", y="Importo_Num", color="Tipo", barmode="group",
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
                usc_macro, values="Importo_Num", names="Macro_Categoria",
                title=f"Ripartizione Uscite per Macro Categoria ({anno_g_sel})",
            )
            st.plotly_chart(fig_pie, use_container_width=True)
