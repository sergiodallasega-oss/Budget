# --- TAB 3: TABELLE RIASSUNTIVE ---
with tab_pivot:
    st.subheader("Tabella riassuntiva mensile per anno")
    if df_mov.empty:
        st.info("Nessun movimento presente.")
    else:
        anni_disp = sorted(df_mov["Anno"].unique().tolist(), reverse=True)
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

                def stile_tabella_moderna(row):
                    liv = row["Livello"]
                    styles = []
                    for col in pivot_display.columns:
                        if col in num_cols:
                            val = pd.to_numeric(row[col], errors="coerce")
                            if pd.notna(val) and val > 0:
                                segno_color = "#22c55e"
                            elif pd.notna(val) and val < 0:
                                segno_color = "#ef4444"
                            else:
                                segno_color = None
                        else:
                            segno_color = None

                        if liv == "Saldo Netto":
                            base = "background-color: #163828; color: #f8fafc; font-weight: 700; border-top: 2px solid #22c55e;"
                        elif liv == "Subtotale Blocco":
                            base = "background-color: #1e3a5f; color: #f8fafc; font-weight: 700;"
                        elif liv == "Subtotale Macro":
                            base = "background-color: #2b3344; color: #e2e8f0; font-weight: 600;"
                        else:
                            base = "background-color: rgba(15, 23, 42, 0.35); color: #cbd5e1;"

                        if segno_color:
                            base += f" color: {segno_color}; font-weight: 600;"
                        styles.append(base)
                    return styles

                styled = (
                    pivot_display.style
                    .apply(stile_tabella_moderna, axis=1)
                    .format({col: format_numero_it for col in num_cols})
                    .set_properties(**{"text-align": "right"}, subset=num_cols)
                    .set_properties(**{"text-align": "left"}, subset=["Voce"])
                )
                st.dataframe(styled, use_container_width=True, hide_index=True)

            ent_anno = df_anno_base[df_anno_base["Tipo"] == "Entrate"]["Importo_Num"].sum()
            usc_anno = df_anno_base[df_anno_base["Tipo"] == "Uscite"]["Importo_Num"].sum()
            saldo_anno = ent_anno - usc_anno

            m1, m2, m3 = st.columns(3)
            m1.metric("Totale Entrate", format_euro_it(ent_anno))
            m2.metric("Totale Uscite", format_euro_it(usc_anno))
            m3.metric("Saldo Netto", format_euro_it(saldo_anno), delta=format_euro_it(saldo_anno))

            # --- GRAFICO RIASSUNTIVO MODERNO ---
            st.markdown("### 📊 Riepilogo mensile: Entrate, Uscite e Saldo Netto")
            mesi_ordinati = sorted(df_anno_base["Mese_Num"].dropna().unique().astype(int).tolist())
            mesi_ordinati = [m for m in mesi_ordinati if 1 <= m <= 12]

            ent_m = df_anno_base[df_anno_base["Tipo"] == "Entrate"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()
            usc_m = df_anno_base[df_anno_base["Tipo"] == "Uscite"].groupby("Mese_Num")["Importo_Num"].sum().to_dict()

            df_chart_p = pd.DataFrame({
                "Mese": [MESI_ITA[m] for m in mesi_ordinati],
                "Entrate": [float(ent_m.get(m, 0.0)) for m in mesi_ordinati],
                "Uscite": [float(usc_m.get(m, 0.0)) for m in mesi_ordinati],
            })
            df_chart_p["Saldo Netto"] = df_chart_p["Entrate"] - df_chart_p["Uscite"]

            fig_pivot = go.Figure()
            fig_pivot.add_trace(go.Bar(
                x=df_chart_p["Mese"],
                y=df_chart_p["Entrate"],
                name="Entrate",
                marker=dict(color="#22c55e", cornerradius=6),
                opacity=0.88,
                hovertemplate="<b>Entrate</b> (%{x}): € %{y:,.2f}<extra></extra>",
            ))
            fig_pivot.add_trace(go.Bar(
                x=df_chart_p["Mese"],
                y=df_chart_p["Uscite"],
                name="Uscite",
                marker=dict(color="#f97316", cornerradius=6),
                opacity=0.88,
                hovertemplate="<b>Uscite</b> (%{x}): € %{y:,.2f}<extra></extra>",
            ))
            fig_pivot.add_trace(go.Scatter(
                x=df_chart_p["Mese"],
                y=df_chart_p["Saldo Netto"],
                name="Saldo Netto",
                mode="lines+markers",
                line=dict(color="#38bdf8", width=3, shape="spline", smoothing=0.6),
                marker=dict(
                    size=9,
                    color=["#22c55e" if v >= 0 else "#ef4444" for v in df_chart_p["Saldo Netto"]],
                    line=dict(color="#0f172a", width=1.5),
                ),
                hovertemplate="<b>Saldo Netto</b> (%{x}): € %{y:,.2f}<extra></extra>",
            ))

            fig_pivot.add_hline(y=0, line_dash="dash", line_color="#94a3b8", line_width=1.2)

            fig_pivot.update_layout(
                barmode="group",
                bargap=0.28,
                bargroupgap=0.1,
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                font=dict(size=12),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                margin=dict(l=16, r=16, t=45, b=16),
                hovermode="x unified",
                separators=",.",
            )
            fig_pivot.update_xaxes(showgrid=False)
            fig_pivot.update_yaxes(
                title="Importo (€)",
                showgrid=True,
                gridcolor="rgba(148, 163, 184, 0.16)",
                griddash="dot",
                tickformat=",.2f",
            )

            st.plotly_chart(fig_pivot, use_container_width=True, config={"locale": "it", "displayModeBar": False})
