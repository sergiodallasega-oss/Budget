from datetime import date, datetime
import pandas as pd
import plotly.express as px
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
        df_mov["Periodo"] = df_mov.apply(lambda r: f"{r['Mese_Num']:02d}/{r['Anno']}" if r["Anno"] > 0 and r["Mese_Num"] > 0 else str(r["Data_Str"])[:7], axis=1)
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


def build_riepilogo_con_subtotali(df_anno_base, tipo_filtro):
    df_sub = df_anno_base.copy()
    if tipo_filtro != "Tutti":
        df_sub = df_sub[df_sub["Tipo"] == tipo_filtro]
    if df_sub.empty:
        return pd.DataFrame()
    mesi = sorted(m for m in df_sub["Mese_Num"].dropna().astype(int).unique() if 1 <= m <= 12)
    nomi_mesi = [MESI_ITA[m] for m in mesi]

    def aggregate(group):
        sums = group.groupby("Mese_Num")["Importo_Num"].sum().to_dict()
        result = {MESI_ITA[m]: float(sums.get(m, 0)) for m in mesi}
        result["Totale Anno"] = sum(result.values())
        result["Media Mensile"] = result["Totale Anno"] / max(len(mesi), 1)
        return result

    rows = []
    for tipo, gt in df_sub.groupby("Tipo", sort=True):
        for blocco, gb in gt.groupby("Blocco", sort=True):
            for macro, gm in gb.groupby("Macro_Categoria", sort=True):
                for sub, gs in gm.groupby("Sottocategoria", sort=True):
                    rows.append({"Voce": f"    • {sub}", "Tipo": tipo, "Blocco": blocco, "Macro Categoria": macro, "Sottocategoria": sub, "Livello": "Dettaglio", **aggregate(gs)})
                rows.append({"Voce": f"  ▸ Totale {macro}", "Tipo": tipo, "Blocco": blocco, "Macro Categoria": macro, "Sottocategoria": "", "Livello": "Subtotale Macro", **aggregate(gm)})
            rows.append({"Voce": f"■ Totale Blocco: {blocco}", "Tipo": tipo, "Blocco": blocco, "Macro Categoria": "", "Sottocategoria": "", "Livello": "Subtotale Blocco", **aggregate(gb)})
    income = df_anno_base[df_anno_base["Tipo"] == "Entrate"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()
    expenses = df_anno_base[df_anno_base["Tipo"] == "Uscite"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()
    balance = {MESI_ITA[m]: float(income.get(m, 0) - expenses.get(m, 0)) for m in mesi}
    balance["Totale Anno"] = sum(balance.values())
    balance["Media Mensile"] = balance["Totale Anno"] / max(len(mesi), 1)
    rows.append({"Voce": "⚖️ SALDO NETTO MENSILE (Entrate - Uscite)", "Tipo": "Riepilogo", "Blocco": "", "Macro Categoria": "", "Sottocategoria": "", "Livello": "Saldo Netto", **balance})
    cols = ["Voce", "Tipo", "Blocco", "Macro Categoria", "Livello"] + nomi_mesi + ["Totale Anno", "Media Mensile"]
    return pd.DataFrame(rows)[cols]


def build_riepilogo_blocchi(df_anno):
    mesi = sorted(m for m in df_anno["Mese_Num"].dropna().astype(int).unique() if 1 <= m <= 12)
    nomi = [MESI_ITA[m] for m in mesi]
    rows = []
    income = df_anno[df_anno["Tipo"] == "Entrate"]
    expenses = df_anno[df_anno["Tipo"] == "Uscite"]

    def row_for(label, data):
        row = {"Voce": label}
        for m in mesi:
            row[MESI_ITA[m]] = float(data.loc[data["Mese_Num"] == m, "Importo_Num"].sum())
        row["Totale Anno"] = sum(row[n] for n in nomi)
        row["Media Mensile"] = row["Totale Anno"] / max(len(mesi), 1)
        return row

    rows.append(row_for("Entrate (Tutte)", income))
    for blocco in sorted(expenses["Blocco"].dropna().unique().tolist()):
        rows.append(row_for(f"Uscita - {blocco}", expenses[expenses["Blocco"] == blocco]))
    rows.append(row_for("Totale Uscite", expenses))
    diff = {"Voce": "Differenza (Entrate - Uscite)"}
    for m in mesi:
        diff[MESI_ITA[m]] = float(income.loc[income["Mese_Num"] == m, "Importo_Num"].sum() - expenses.loc[expenses["Mese_Num"] == m, "Importo_Num"].sum())
    diff["Totale Anno"] = sum(diff[n] for n in nomi)
    diff["Media Mensile"] = diff["Totale Anno"] / max(len(mesi), 1)
    rows.append(diff)
    return pd.DataFrame(rows)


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


def stile_confronto_annuale(df):
    years = [c for c in df.columns if c not in ("Voce", "Livello", "Totale")]
    numeric_cols = years + ["Totale"]

    def style_row(row):
        level = row["Livello"]
        base = {"Entrate": "background-color: #dff3e6; color: #14532d; font-weight: 800;", "Uscite": "background-color: #fde2df; color: #8a3026; font-weight: 800;", "Differenza": "background-color: #eef2f7; color: #172b4d; font-weight: 800;", "Blocco": "background-color: #dde7f3; color: #243a53; font-weight: 700;"}.get(level, "background-color: #ffffff; color: #25364a;")
        styles = [base] * len(row)
        if level == "Differenza":
            for i, col in enumerate(df.columns):
                if col not in ("Voce", "Livello"):
                    value = row[col]
                    if pd.notna(value):
                        styles[i] = "background-color: #dff3e6; color: #16803a; font-weight: 800;" if float(value) >= 0 else "background-color: #fde2df; color: #c0392b; font-weight: 800;"
        return styles

    styler = (df.style.apply(style_row, axis=1).format(formatter_colonne_importo(df))
        .set_table_styles([{"selector": "th", "props": [("background-color", "#172b4d"), ("color", "white"), ("font-weight", "700"), ("border", "1px solid #334766"), ("text-align", "center"), ("padding", "10px 12px")]}, {"selector": "td", "props": [("border", "1px solid #d5dde5"), ("padding", "8px 12px")]}, {"selector": "table", "props": [("border-collapse", "collapse"), ("width", "100%"), ("font-size", "14px")]}])
        .set_properties(subset=["Voce"], **{"text-align": "left", "min-width": "300px", "white-space": "nowrap"})
        .set_properties(subset=numeric_cols, **{"text-align": "right", "min-width": "115px", "font-variant-numeric": "tabular-nums"}))
    return styler.hide(axis="columns", subset=["Livello"])


def stile_tabella_blocchi(df):
    def style_row(row):
        voice = row["Voce"]
        if voice == "Entrate (Tutte)":
            color = "background-color: #dff3e6; color: #14532d; font-weight: 700;"
        elif voice.startswith("Uscita - "):
            color = "background-color: #fff1ee; color: #7f1d1d;"
        elif voice == "Totale Uscite":
            color = "background-color: #fde2df; color: #c0392b; font-weight: 800;"
        else:
            color = "background-color: #eef2f7; color: #172b4d; font-weight: 800;"
        return [color] * len(row)
    return (df.style.apply(style_row, axis=1).format(formatter_colonne_importo(df))
        .set_table_styles([{"selector": "th", "props": [("background-color", "#172b4d"), ("color", "white"), ("font-weight", "700"), ("border", "1px solid #334766"), ("text-align", "center"), ("padding", "10px 12px")]}, {"selector": "td", "props": [("border", "1px solid #d5dde5"), ("padding", "9px 12px")]}, {"selector": "table", "props": [("border-collapse", "collapse"), ("width", "100%"), ("font-size", "14px")]}])
        .set_properties(subset=["Voce"], **{"text-align": "left", "min-width": "260px", "white-space": "nowrap"}))


def stile_tabella_riepilogo(df):
    def style_row(row):
        level = row["Livello"]
        if level == "Saldo Netto":
            color = "background-color: #24523c; color: white; font-weight: 800;"
        elif level == "Subtotale Blocco":
            color = "background-color: #dde7f3; color: #243a53; font-weight: 700;"
        elif level == "Subtotale Macro":
            color = "background-color: #f1f4f8; color: #40526a; font-weight: 600;"
        else:
            color = "background-color: white; color: #25364a;"
        return [color] * len(row)
    return (df.style.apply(style_row, axis=1).format(formatter_colonne_importo(df))
        .set_table_styles([{"selector": "th", "props": [("background-color", "#172b4d"), ("color", "white"), ("font-weight", "700"), ("border", "1px solid #334766"), ("text-align", "center"), ("padding", "10px 12px")]}, {"selector": "td", "props": [("border", "1px solid #d5dde5"), ("padding", "8px 12px")]}, {"selector": "table", "props": [("border-collapse", "collapse"), ("width", "100%"), ("font-size", "14px")]}])
        .set_properties(subset=["Voce"], **{"text-align": "left", "min-width": "300px", "white-space": "nowrap"}))


st.title("📊 Budget Sergio — Web App")
try:
    df_cat, df_mov = load_data()
except Exception as e:
    st.error("Errore di connessione con Google Sheets (Apps Script). Verifica URL e token nei Secrets.")
    st.exception(e)
    st.stop()

tab_ins, tab_storico, tab_pivot, tab_annuale, tab_grafici = st.tabs(["➕ Inserimento", "📜 Storico / Modifica", "📋 Tabelle Mesi/Anni", "📆 Confronto annuale", "📈 Grafici"])

with tab_ins:
    st.subheader("Nuovo movimento")
    oggi = date.today()
    anni_opzioni = list(range(oggi.year - 2, oggi.year + 3))
    c1, c2 = st.columns(2)
    anno_ins = c1.selectbox("Anno", anni_opzioni, index=anni_opzioni.index(oggi.year))
    mese_ins = c2.selectbox("Mese", list(range(1, 13)), index=oggi.month - 1, format_func=lambda m: f"{m:02d} - {MESI_ITA[m]}")
    df_cat_clean = df_cat.dropna(subset=["Sottocategoria"]).copy()
    counts = df_cat_clean["Sottocategoria"].value_counts()
    options = {}
    for _, r in df_cat_clean.sort_values("Sottocategoria").iterrows():
        sub = str(r["Sottocategoria"]).strip()
        details = ["E"] if r["Tipo"] == "Entrate" else []
        if counts[sub] > 1:
            details.append(str(r["Macro_Categoria"]).strip())
        label = f"{sub} ({' - '.join(details)})" if details else sub
        options[label] = {"tipo": r["Tipo"], "blocco": r["Blocco"], "macro": r["Macro_Categoria"], "sottocat": sub}
    c3, c4 = st.columns([2, 1])
    scelta = c3.selectbox("Categoria (Microcategoria)", list(options.keys()))
    importo = c4.number_input("Importo (€)", min_value=0.0, step=1.0, format="%.2f")
    cat = options[scelta]
    st.caption(f"Gerarchia: **{cat['tipo']}** › {cat['blocco']} › {cat['macro']}")
    note = st.text_input("Note (opzionale)")
    if st.button("Salva movimento su Google Sheets", type="primary", use_container_width=True):
        if importo <= 0:
            st.warning("Inserisci un importo maggiore di zero.")
        else:
            append_movimento(df_mov, anno_ins, mese_ins, cat["tipo"], cat["blocco"], cat["macro"], cat["sottocat"], importo, note)
            st.cache_data.clear(); st.success("Movimento salvato correttamente!"); st.rerun()
    st.divider(); st.subheader("🕒 Ultimi movimenti inseriti")
    if df_mov.empty:
        st.info("Nessun movimento registrato al momento.")
    else:
        n = st.selectbox("Numero di movimenti da mostrare", [5, 10, 20], index=0, key="ultimi_n")
        ultimi = df_mov.sort_values("ID_Num", ascending=False).head(n)[["ID_Num", "Periodo", "Sottocategoria", "Importo_Num", "Note", "Tipo"]].rename(columns={"ID_Num": "ID", "Sottocategoria": "Categoria", "Importo_Num": "Importo (€)"})
        st.dataframe(ultimi.style.format({"Importo (€)": format_numero_it}), use_container_width=True, hide_index=True)

with tab_storico:
    st.subheader("Storico movimenti")
    if df_mov.empty:
        st.info("Nessun movimento presente.")
    else:
        f1, f2, f3 = st.columns(3)
        anni_st = ["Tutti"] + sorted(df_mov["Anno"].unique().tolist(), reverse=True)
        anno_st = f1.selectbox("Anno", anni_st, key="st_anno")
        mese_st = f2.selectbox("Mese", ["Tutti"] + [MESI_ITA[m] for m in range(1, 13)], key="st_mese")
        cerca = f3.text_input("Cerca (categoria o note)", key="st_cerca")
        df_st = df_mov.sort_values("ID_Num", ascending=False).copy()
        if anno_st != "Tutti": df_st = df_st[df_st["Anno"] == anno_st]
        if mese_st != "Tutti": df_st = df_st[df_st["Mese"] == mese_st]
        if cerca.strip():
            q = cerca.strip().lower()
            mask = df_st["Macro_Categoria"].astype(str).str.lower().str.contains(q) | df_st["Sottocategoria"].astype(str).str.lower().str.contains(q) | df_st["Note"].astype(str).str.lower().str.contains(q)
            df_st = df_st[mask]
        cols = ["ID_Num", "Periodo", "Tipo", "Blocco", "Macro_Categoria", "Sottocategoria", "Importo_Num", "Note"]
        storico = df_st[cols].rename(columns={"ID_Num": "ID", "Importo_Num": "Importo (€)"})
        st.dataframe(storico.style.format({"Importo (€)": format_numero_it}), use_container_width=True, hide_index=True)
        st.divider(); st.subheader("✏️ Modifica o 🗑️ Elimina un movimento")
        if df_st.empty:
            st.info("Nessun movimento corrisponde ai filtri sopra.")
        else:
            choices = {int(r["ID_Num"]): f"ID {int(r['ID_Num'])} | {r['Periodo']} | {r['Macro_Categoria']} - {r['Sottocategoria']} | € {format_numero_it(r['Importo_Num'])}" for _, r in df_st.head(100).iterrows()}
            chosen = st.selectbox("Seleziona movimento (mostrati i primi 100 filtrati)", list(choices), format_func=lambda x: choices[x])
            selected = df_mov[df_mov["ID_Num"] == chosen].iloc[0]
            try: default_date = datetime.strptime(str(selected["Data_Str"]), "%Y-%m-%d").date()
            except ValueError: default_date = date.today()
            ec1, ec2, ec3 = st.columns(3)
            edit_date = ec1.date_input("Data", value=default_date, key=f"ed_data_{chosen}")
            types = sorted(df_cat["Tipo"].dropna().unique().tolist())
            edit_type = ec2.selectbox("Tipo", types, index=types.index(selected["Tipo"]) if selected["Tipo"] in types else 0, key=f"ed_tipo_{chosen}")
            edit_amount = ec3.number_input("Importo (€)", min_value=0.0, value=float(selected["Importo_Num"]), step=1.0, format="%.2f", key=f"ed_imp_{chosen}")
            cat1 = df_cat[df_cat["Tipo"] == edit_type]
            blocks = sorted(cat1["Blocco"].dropna().unique().tolist())
            edit_block = st.selectbox("Blocco", blocks, index=blocks.index(selected["Blocco"]) if selected["Blocco"] in blocks else 0, key=f"ed_blocco_{chosen}")
            cat2 = cat1[cat1["Blocco"] == edit_block]
            macros = sorted(cat2["Macro_Categoria"].dropna().unique().tolist())
            edit_macro = st.selectbox("Macro Categoria", macros, index=macros.index(selected["Macro_Categoria"]) if selected["Macro_Categoria"] in macros else 0, key=f"ed_macro_{chosen}")
            cat3 = cat2[cat2["Macro_Categoria"] == edit_macro]
            subs = sorted(cat3["Sottocategoria"].dropna().unique().tolist())
            edit_sub = st.selectbox("Sottocategoria", subs, index=subs.index(selected["Sottocategoria"]) if selected["Sottocategoria"] in subs else 0, key=f"ed_sub_{chosen}")
            edit_note = st.text_input("Note", value="" if pd.isna(selected["Note"]) else str(selected["Note"]), key=f"ed_note_{chosen}")
            b1, b2 = st.columns(2)
            if b1.button("💾 Salva modifiche", type="primary", use_container_width=True):
                if edit_amount <= 0: st.warning("L'importo deve essere maggiore di zero.")
                else:
                    update_movimento(selected, edit_date, edit_type, edit_block, edit_macro, edit_sub, edit_amount, edit_note)
                    st.cache_data.clear(); st.success(f"Movimento ID {chosen} aggiornato!"); st.rerun()
            confirm_del = b2.checkbox("Conferma eliminazione definitiva", key=f"chk_del_{chosen}")
            if b2.button("🗑️ Elimina movimento", disabled=not confirm_del, use_container_width=True):
                try:
                    delete_movimento(chosen); st.cache_data.clear(); st.success(f"Movimento ID {chosen} eliminato!"); st.rerun()
                except Exception as e: st.error(f"Errore durante l'eliminazione: {e}")

with tab_pivot:
    st.subheader("Tabella riassuntiva mensile per anno")
    if df_mov.empty:
        st.info("Nessun movimento presente.")
    else:
        years = sorted(df_mov["Anno"].unique().tolist(), reverse=True)
        ca, cb = st.columns(2)
        year = ca.selectbox("Seleziona anno", years)
        type_filter = cb.selectbox("Filtra per Tipo", ["Tutti", "Entrate", "Uscite"])
        base = df_mov[df_mov["Anno"] == year].copy()
        if base.empty: st.info("Nessun dato per l'anno selezionato.")
        else:
            summary = build_riepilogo_con_subtotali(base, type_filter)
            if summary.empty: st.info("Nessun dato per i filtri selezionati.")
            else: st.dataframe(stile_tabella_riepilogo(summary), use_container_width=True, hide_index=True)
            income = base.loc[base["Tipo"] == "Entrate", "Importo_Num"].sum()
            expense = base.loc[base["Tipo"] == "Uscite", "Importo_Num"].sum()
            m1, m2, m3 = st.columns(3)
            m1.metric("Totale Entrate", format_euro_it(income)); m2.metric("Totale Uscite", format_euro_it(expense)); m3.metric("Saldo Netto", format_euro_it(income-expense))
            st.divider(); st.subheader("Riepilogo per blocco")
            blocks = build_riepilogo_blocchi(base)
            if blocks.empty: st.info("Nessun dato disponibile per i blocchi.")
            else: st.dataframe(stile_tabella_blocchi(blocks), use_container_width=True, hide_index=True)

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
            st.dataframe(stile_confronto_annuale(comparison), use_container_width=True, hide_index=True)
            st.subheader("Andamento annuale — Entrate, Uscite e Differenza")
            year_cols = [c for c in comparison.columns if c not in ("Voce", "Livello", "Totale")]
            chart_data = comparison[comparison["Livello"].isin(["Entrate", "Uscite", "Differenza"])].set_index("Voce")[year_cols].T
            chart_data.index.name = "Anno"
            chart_data = chart_data.rename(columns={"Entrate (Tutte)": "Entrate", "Uscite (Tutte)": "Uscite", "Differenza (Entrate - Uscite)": "Differenza"}).reset_index()
            chart_data["Anno"] = chart_data["Anno"].astype(str)
            chart_long = chart_data.melt(id_vars="Anno", var_name="Voce", value_name="Importo (€)")
            fig_annual = px.bar(chart_long, x="Anno", y="Importo (€)", color="Voce", barmode="group", title="Confronto annuale", hover_data={"Importo (€)": ":,.2f"}, color_discrete_map={"Entrate": "#2e8b57", "Uscite": "#d9534f", "Differenza": "#345995"})
            fig_annual.update_layout(separators=",.", yaxis_tickformat=",.2f")
            st.plotly_chart(fig_annual, use_container_width=True, config={"locale": "it"})
            income_total = df_mov.loc[df_mov["Tipo"] == "Entrate", "Importo_Num"].sum()
            expense_total = df_mov.loc[df_mov["Tipo"] == "Uscite", "Importo_Num"].sum()
            m1, m2, m3 = st.columns(3)
            m1.metric("Entrate complessive", format_euro_it(income_total)); m2.metric("Uscite complessive", format_euro_it(expense_total)); m3.metric("Differenza complessiva", format_euro_it(income_total-expense_total))

with tab_grafici:
    st.subheader("Analisi grafica")
    if df_mov.empty:
        st.info("Nessun dato disponibile per i grafici.")
    else:
        years = sorted(df_mov["Anno"].unique().tolist(), reverse=True)
        selected_year = st.selectbox("Anno di riferimento", years, key="anno_grafici")
        df_g = df_mov[df_mov["Anno"] == selected_year].copy()
        df_g["Mese_Ord"] = df_g["Mese_Num"].map(MESI_ITA)
        monthly = df_g.groupby(["Mese_Num", "Mese_Ord", "Tipo"], as_index=False)["Importo_Num"].sum().sort_values("Mese_Num")
        fig_bar = px.bar(monthly, x="Mese_Ord", y="Importo_Num", color="Tipo", barmode="group", title=f"Entrate vs Uscite per mese ({selected_year})", labels={"Mese_Ord": "Mese", "Importo_Num": "Importo (€)"}, hover_data={"Importo_Num": ":,.2f"})
        fig_bar.update_layout(separators=",.", yaxis_tickformat=",.2f")
        st.plotly_chart(fig_bar, use_container_width=True, config={"locale": "it"})
        expense_macro = df_g[df_g["Tipo"] == "Uscite"].groupby(["Blocco", "Macro_Categoria"], as_index=False)["Importo_Num"].sum()
        if not expense_macro.empty:
            fig_pie = px.pie(expense_macro, values="Importo_Num", names="Macro_Categoria", title=f"Ripartizione Uscite per Macro Categoria ({selected_year})", hover_data={"Importo_Num": ":,.2f"})
            fig_pie.update_layout(separators=",.")
            fig_pie.update_traces(texttemplate="%{label}<br>%{value:,.2f} € (%{percent})", hovertemplate="%{label}<br>%{value:,.2f} € (%{percent})<extra></extra>")
            st.plotly_chart(fig_pie, use_container_width=True, config={"locale": "it"})
