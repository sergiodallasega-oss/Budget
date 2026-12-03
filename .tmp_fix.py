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

    styler = (
        df.style
        .apply(stile_riga, axis=1)
        .format(formatter_colonne_importo(df))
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
    return styler.hide(axis="columns", subset=["Livello"])
