"""Streamlit dashboard for portfolio market simulations.

Run locally:
    streamlit run app.py
On Raspberry Pi (accessible from LAN):
    streamlit run app.py --server.address 0.0.0.0 --server.port 8501
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import portfolio as pf
import market_data as md
import simulations as sim

st.set_page_config(page_title="Market Simulation Dashboard", layout="wide", page_icon=":chart_with_upwards_trend:")

# ---------------------------------------------------------------------------
# Session state init
# ---------------------------------------------------------------------------
if "positions" not in st.session_state:
    st.session_state.positions = pf.load_portfolio()

# ---------------------------------------------------------------------------
# Sidebar — portfolio source
# ---------------------------------------------------------------------------
st.sidebar.title("Portefeuille")

source = st.sidebar.radio(
    "Source des positions",
    ["Saisie manuelle", "Import CSV", "IBKR API"],
    index=0,
)

if source == "IBKR API":
    st.sidebar.caption("Nécessite IB Gateway ou TWS en local.")
    host = st.sidebar.text_input("Host", value="127.0.0.1")
    port = st.sidebar.number_input("Port", value=4002, step=1)
    client_id = st.sidebar.number_input("Client ID", value=1, step=1)
    if st.sidebar.button("Connecter à IBKR"):
        try:
            with st.spinner("Connexion à IBKR…"):
                positions = pf.fetch_from_ibkr(host, int(port), int(client_id))
            if positions:
                st.session_state.positions = positions
                pf.save_portfolio(positions)
                st.sidebar.success(f"{len(positions)} positions importées.")
            else:
                st.sidebar.warning("Aucune position trouvée.")
        except Exception as e:
            st.sidebar.error(f"Erreur IBKR: {e}")

elif source == "Import CSV":
    st.sidebar.caption("Colonnes attendues: symbol, quantity, avg_cost, asset_class, currency.")
    uploaded = st.sidebar.file_uploader("Fichier CSV", type=["csv"])
    if uploaded is not None:
        try:
            positions = pf.import_csv(uploaded)
            st.session_state.positions = positions
            pf.save_portfolio(positions)
            st.sidebar.success(f"{len(positions)} positions importées.")
        except Exception as e:
            st.sidebar.error(f"Erreur import: {e}")

period = st.sidebar.selectbox("Historique de marché", ["1y", "2y", "5y", "10y"], index=2)

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
st.title("📈 Dashboard de simulation de marché")
st.caption("Portefeuille personnel — Monte Carlo, stress historiques, scénarios, VaR/CVaR")

st.subheader("Mes positions")
positions_df = pf.positions_to_df(st.session_state.positions)
edited = st.data_editor(
    positions_df,
    num_rows="dynamic",
    use_container_width=True,
    column_config={
        "symbol": st.column_config.TextColumn("Symbole", help="Ticker Yahoo Finance (ex: AAPL, ASML.AS, BTC-USD)"),
        "quantity": st.column_config.NumberColumn("Quantité", format="%.4f"),
        "avg_cost": st.column_config.NumberColumn("Prix moyen", format="%.2f"),
        "asset_class": st.column_config.SelectboxColumn("Classe", options=["Equity", "ETF", "Bond", "Crypto", "Commodity", "Cash", "Other"]),
        "currency": st.column_config.TextColumn("Devise"),
    },
    key="positions_editor",
)

cols = st.columns([1, 1, 4])
if cols[0].button("💾 Sauvegarder"):
    new_pos = pf.df_to_positions(edited)
    st.session_state.positions = new_pos
    pf.save_portfolio(new_pos)
    st.success("Portefeuille sauvegardé.")
    st.rerun()
if cols[1].button("🔄 Recharger"):
    st.session_state.positions = pf.load_portfolio()
    st.rerun()

positions = st.session_state.positions
if not positions:
    st.info("Ajoutez des positions pour démarrer (ex: AAPL, MSFT, SPY).")
    st.stop()

symbols = [p.symbol for p in positions]
positions_df = pf.positions_to_df(positions)

with st.spinner("Téléchargement des données de marché…"):
    prices = md.fetch_history(symbols, period=period)

if prices.empty:
    st.error("Impossible de récupérer les prix.")
    st.stop()

snapshot = sim.build_snapshot(positions_df, prices)
if snapshot.market_value == 0:
    st.error("Aucun prix disponible pour les symboles saisis. Vérifiez les tickers.")
    st.stop()

# --- Overview --------------------------------------------------------------
last_prices = prices.ffill().iloc[-1]
positions_df = positions_df.copy()
positions_df["price"] = positions_df["symbol"].map(last_prices)
positions_df["market_value"] = positions_df["quantity"] * positions_df["price"]
positions_df["pnl"] = (positions_df["price"] - positions_df["avg_cost"]) * positions_df["quantity"]
positions_df["weight"] = positions_df["market_value"] / positions_df["market_value"].sum()

m1, m2, m3, m4 = st.columns(4)
m1.metric("Valeur de marché", f"{snapshot.market_value:,.0f}")
m2.metric("P&L total", f"{positions_df['pnl'].sum():,.0f}")
port_rets = sim.portfolio_returns(snapshot)
ann_vol = float(port_rets.std() * np.sqrt(252)) if not port_rets.empty else 0.0
ann_ret = float((1 + port_rets.mean()) ** 252 - 1) if not port_rets.empty else 0.0
m3.metric("Rendement annualisé", f"{ann_ret*100:.2f}%")
m4.metric("Volatilité annualisée", f"{ann_vol*100:.2f}%")

with st.expander("Détail des positions", expanded=False):
    st.dataframe(positions_df.style.format({
        "quantity": "{:.4f}", "avg_cost": "{:.2f}", "price": "{:.2f}",
        "market_value": "{:,.0f}", "pnl": "{:,.0f}", "weight": "{:.2%}",
    }), use_container_width=True)

# --- Tabs ------------------------------------------------------------------
tab_proj, tab_mc, tab_hist, tab_scen, tab_var = st.tabs([
    "📅 Projection DCA",
    "🎲 Monte Carlo",
    "📉 Stress historiques",
    "⚙️ Scénarios personnalisés",
    "📊 VaR / CVaR",
])

# Projection DCA — déterministe, croissance composée
with tab_proj:
    st.markdown(
        "Projection **linéaire** (croissance composée) — pas de simulation aléatoire. "
        "Idéal pour visualiser ton plan d'investissement à long terme."
    )

    p1, p2, p3 = st.columns(3)
    initial = p1.number_input("Capital initial", value=float(snapshot.market_value), step=1000.0, format="%.2f",
                              help="Par défaut, la valeur actuelle de ton portefeuille.")
    annual_return = p2.number_input("Rendement annuel (%)", value=round(ann_ret * 100, 2), step=0.25, format="%.2f",
                                    help="Par défaut basé sur l'historique du portefeuille.")
    inflation = p3.number_input("Inflation annuelle (%)", value=2.0, step=0.25, format="%.2f",
                                help="Pour calculer la valeur réelle (pouvoir d'achat).")

    p4, p5, p6 = st.columns(3)
    contribution = p4.number_input("Versement périodique", value=0.0, step=100.0, format="%.2f",
                                   help="Montant ajouté à chaque période (DCA).")
    frequency = p5.selectbox("Fréquence du versement", ["Mensuelle", "Trimestrielle", "Annuelle"], index=0)
    max_horizon = p6.slider("Horizon maximum (années)", 1, 50, 30)

    horizons_view = st.multiselect(
        "Horizons à afficher dans le tableau",
        options=[1, 2, 3, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50],
        default=[5, 10, 15, 20, 25, 30],
    )

    freq_per_year = {"Mensuelle": 12, "Trimestrielle": 4, "Annuelle": 1}[frequency]
    r_period = (1 + annual_return / 100) ** (1 / freq_per_year) - 1

    n_periods = max_horizon * freq_per_year
    values = np.empty(n_periods + 1)
    invested = np.empty(n_periods + 1)
    values[0] = initial
    invested[0] = initial
    for i in range(1, n_periods + 1):
        values[i] = values[i - 1] * (1 + r_period) + contribution
        invested[i] = invested[i - 1] + contribution

    years = np.arange(n_periods + 1) / freq_per_year
    real_values = values / (1 + inflation / 100) ** years
    gains = values - invested

    # Tableau récap
    rows = []
    for yr in sorted(h for h in horizons_view if h <= max_horizon):
        idx = yr * freq_per_year
        rows.append({
            "Horizon": f"{yr} ans",
            "Capital total": values[idx],
            "Total investi": invested[idx],
            "Gains": gains[idx],
            "Valeur réelle (inflation déduite)": real_values[idx],
            "Rendement total": values[idx] / invested[idx] - 1,
            "Multiple": values[idx] / initial if initial > 0 else float("nan"),
        })

    if rows:
        df_proj = pd.DataFrame(rows)
        st.dataframe(
            df_proj.style.format({
                "Capital total": "{:,.0f}",
                "Total investi": "{:,.0f}",
                "Gains": "{:,.0f}",
                "Valeur réelle (inflation déduite)": "{:,.0f}",
                "Rendement total": "{:.1%}",
                "Multiple": "×{:.2f}",
            }).background_gradient(subset=["Capital total"], cmap="Greens"),
            use_container_width=True,
        )

    # KPIs sur l'horizon max
    final_idx = n_periods
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(f"Capital à {max_horizon} ans", f"{values[final_idx]:,.0f}")
    k2.metric("Total investi", f"{invested[final_idx]:,.0f}")
    k3.metric("Gains accumulés", f"{gains[final_idx]:,.0f}",
              f"{gains[final_idx]/invested[final_idx]*100:.1f}%" if invested[final_idx] > 0 else "—")
    k4.metric("Valeur réelle", f"{real_values[final_idx]:,.0f}",
              help="Capital corrigé de l'inflation (pouvoir d'achat d'aujourd'hui).")

    # Graphique : nominal vs investi vs réel
    fig_proj = go.Figure()
    fig_proj.add_trace(go.Scatter(x=years, y=values, mode="lines",
        line=dict(color="#2ca02c", width=3), name="Capital nominal"))
    fig_proj.add_trace(go.Scatter(x=years, y=invested, mode="lines",
        line=dict(color="#1f77b4", width=2, dash="dash"), name="Total investi"))
    fig_proj.add_trace(go.Scatter(x=years, y=real_values, mode="lines",
        line=dict(color="#ff7f0e", width=2, dash="dot"), name="Valeur réelle"))
    fig_proj.add_trace(go.Scatter(x=years, y=gains, mode="lines",
        line=dict(color="rgba(44,160,44,0.4)", width=1), fill="tozeroy",
        fillcolor="rgba(44,160,44,0.1)", name="Gains (zone)"))

    title_bits = [f"{annual_return:.2f}%/an"]
    if contribution > 0:
        title_bits.append(f"{contribution:,.0f} {frequency.lower()}")
    fig_proj.update_layout(
        title=f"Projection sur {max_horizon} ans — " + ", ".join(title_bits),
        xaxis_title="Années",
        yaxis_title="Valeur",
        height=500,
        hovermode="x unified",
    )
    st.plotly_chart(fig_proj, use_container_width=True)

    with st.expander("Détails de calcul"):
        st.markdown(f"""
- **Rendement par période** : {r_period*100:.4f}% ({frequency.lower()})
- **Nombre de périodes** : {n_periods}
- **Formule** : `V(t+1) = V(t) × (1 + r) + contribution`
- **Valeur réelle** : `V(t) / (1 + inflation)^t`
        """)

# Monte Carlo
with tab_mc:
    c1, c2, c3, c4 = st.columns(4)
    horizon = c1.slider("Horizon (jours ouvrés)", 21, 1260, 252, step=21)
    n_paths = c2.slider("Nombre de chemins", 100, 10000, 2000, step=100)
    method = c3.selectbox("Méthode", ["multivariate_normal", "bootstrap"])
    seed = c4.number_input("Seed", value=42, step=1)

    paths = sim.monte_carlo(snapshot, horizon_days=horizon, n_paths=n_paths, method=method, seed=int(seed))
    final = paths[-1]
    p5, p50, p95 = np.percentile(final, [5, 50, 95])

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Médiane", f"{p50:,.0f}", f"{(p50/snapshot.market_value-1)*100:.1f}%")
    k2.metric("5e percentile", f"{p5:,.0f}", f"{(p5/snapshot.market_value-1)*100:.1f}%")
    k3.metric("95e percentile", f"{p95:,.0f}", f"{(p95/snapshot.market_value-1)*100:.1f}%")
    k4.metric("Prob. perte", f"{(final < snapshot.market_value).mean()*100:.1f}%")

    sample_idx = np.random.default_rng(0).choice(n_paths, size=min(200, n_paths), replace=False)
    fig = go.Figure()
    for i in sample_idx:
        fig.add_trace(go.Scatter(y=paths[:, i], mode="lines", line=dict(width=0.5, color="rgba(70,130,180,0.15)"), showlegend=False, hoverinfo="skip"))
    pct = np.percentile(paths, [5, 50, 95], axis=1)
    fig.add_trace(go.Scatter(y=pct[1], mode="lines", line=dict(color="orange", width=2), name="Médiane"))
    fig.add_trace(go.Scatter(y=pct[0], mode="lines", line=dict(color="red", width=1, dash="dash"), name="5%"))
    fig.add_trace(go.Scatter(y=pct[2], mode="lines", line=dict(color="green", width=1, dash="dash"), name="95%"))
    fig.update_layout(title=f"Simulation Monte Carlo — {n_paths} chemins, {horizon} jours", xaxis_title="Jours", yaxis_title="Valeur portefeuille", height=500)
    st.plotly_chart(fig, use_container_width=True)

    st.plotly_chart(
        go.Figure(go.Histogram(x=final, nbinsx=60, marker_color="steelblue"))
        .update_layout(title="Distribution de la valeur finale", xaxis_title="Valeur portefeuille", yaxis_title="Fréquence", height=350),
        use_container_width=True,
    )

# Stress historiques
with tab_hist:
    selected = st.multiselect("Crises à tester", list(sim.HISTORICAL_CRISES.keys()), default=list(sim.HISTORICAL_CRISES.keys()))
    if selected:
        # Need long history — refetch with longer period if needed.
        long_prices = md.fetch_history(symbols, period="10y") if period != "10y" else prices
        long_snapshot = sim.build_snapshot(positions_df[["symbol", "quantity", "avg_cost", "asset_class", "currency"]], long_prices)

        rows = []
        fig = go.Figure()
        for crisis in selected:
            start, end = sim.HISTORICAL_CRISES[crisis]
            res = sim.historical_stress(long_snapshot, start, end)
            rows.append({
                "Crise": crisis,
                "Période": f"{start} → {end}",
                "Rendement": res["return"],
                "P&L": res["pnl"],
                "Max DD": res.get("max_drawdown", float("nan")),
            })
            if isinstance(res["path"], pd.Series) and not res["path"].empty:
                normalized = res["path"] / res["path"].iloc[0]
                fig.add_trace(go.Scatter(x=list(range(len(normalized))), y=normalized.values, mode="lines", name=crisis))

        df_res = pd.DataFrame(rows)
        st.dataframe(df_res.style.format({"Rendement": "{:.2%}", "P&L": "{:,.0f}", "Max DD": "{:.2%}"}), use_container_width=True)

        fig.update_layout(title="Trajectoire normalisée du portefeuille pendant les crises", xaxis_title="Jours depuis le début de la crise", yaxis_title="Valeur normalisée (1.0 = début)", height=450)
        st.plotly_chart(fig, use_container_width=True)

# Scénarios personnalisés
with tab_scen:
    st.markdown("Définissez un choc en pourcentage par symbole (ex: -0.20 = -20%).")

    by_class = st.checkbox("Appliquer un choc par classe d'actif (sinon par symbole)", value=False)

    if by_class:
        classes = positions_df["asset_class"].unique().tolist()
        class_shocks = {}
        cc = st.columns(min(4, max(1, len(classes))))
        for i, cls in enumerate(classes):
            class_shocks[cls] = cc[i % len(cc)].number_input(f"Choc {cls}", value=0.0, step=0.05, format="%.2f")
        shocks = {row["symbol"]: class_shocks.get(row["asset_class"], 0.0) for _, row in positions_df.iterrows()}
    else:
        shocks = {}
        cols = st.columns(min(4, len(symbols)))
        for i, sym in enumerate(symbols):
            shocks[sym] = cols[i % len(cols)].number_input(f"Choc {sym}", value=0.0, step=0.05, format="%.2f", key=f"shock_{sym}")

    res = sim.custom_scenario(snapshot, shocks)
    k1, k2 = st.columns(2)
    k1.metric("Impact total", f"{res['return']*100:.2f}%")
    k2.metric("P&L", f"{res['pnl']:,.0f}")

    contrib = res["contribution"]
    if not contrib.empty:
        fig = go.Figure(go.Bar(
            x=contrib.values * 100, y=contrib.index, orientation="h",
            marker_color=["#d62728" if v < 0 else "#2ca02c" for v in contrib.values],
        ))
        fig.update_layout(title="Contribution au P&L (%)", xaxis_title="Contribution (%)", height=400)
        st.plotly_chart(fig, use_container_width=True)

# VaR / CVaR
with tab_var:
    c1, c2 = st.columns(2)
    confidence = c1.slider("Niveau de confiance", 0.90, 0.99, 0.95, step=0.01)
    horizon_var = c2.slider("Horizon (jours)", 1, 20, 1)

    res = sim.value_at_risk(snapshot, confidence=confidence, horizon_days=horizon_var)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("VaR historique", f"{res['var_hist']*100:.2f}%", f"{res['var_hist_$']:,.0f}")
    k2.metric("CVaR historique", f"{res['cvar_hist']*100:.2f}%", f"{res['cvar_hist_$']:,.0f}")
    k3.metric("VaR paramétrique", f"{res['var_param']*100:.2f}%", f"{res['var_param_$']:,.0f}")
    k4.metric("CVaR paramétrique", f"{res['cvar_param']*100:.2f}%", f"{res['cvar_param_$']:,.0f}")

    rets = res.get("returns")
    if isinstance(rets, pd.Series) and not rets.empty:
        fig = go.Figure()
        fig.add_trace(go.Histogram(x=rets * 100, nbinsx=80, marker_color="steelblue", name="Rendements"))
        fig.add_vline(x=-res["var_hist"] * 100, line_dash="dash", line_color="red", annotation_text=f"VaR {confidence*100:.0f}%")
        fig.add_vline(x=-res["cvar_hist"] * 100, line_dash="dash", line_color="darkred", annotation_text="CVaR")
        fig.update_layout(title=f"Distribution des rendements ({horizon_var}j)", xaxis_title="Rendement (%)", yaxis_title="Fréquence", height=400)
        st.plotly_chart(fig, use_container_width=True)

st.caption("⚠️ Outil pédagogique — pas un conseil en investissement. Les performances passées ne préjugent pas des performances futures.")
