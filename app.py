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
tab_mc, tab_hist, tab_scen, tab_var = st.tabs([
    "🎲 Monte Carlo",
    "📉 Stress historiques",
    "⚙️ Scénarios personnalisés",
    "📊 VaR / CVaR",
])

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

    st.divider()
    st.subheader("📅 Projection long terme")

    lt_col1, lt_col2, lt_col3 = st.columns(3)
    lt_horizons = lt_col1.multiselect(
        "Horizons (années)",
        options=[1, 2, 3, 5, 10, 15, 20, 25, 30],
        default=[5, 10, 15, 20, 30],
    )
    lt_ann_ret = lt_col2.number_input(
        "Rendement annuel moyen (%)",
        value=round(ann_ret * 100, 2),
        step=0.5,
        format="%.2f",
        help="Par défaut basé sur l'historique du portefeuille. Modifiable librement.",
    )
    lt_ann_vol = lt_col3.number_input(
        "Volatilité annuelle (%)",
        value=round(ann_vol * 100, 2),
        step=0.5,
        format="%.2f",
    )
    lt_contrib = lt_col1.number_input(
        "Versement mensuel additionnel",
        value=0,
        step=100,
        help="Montant ajouté chaque mois (dollar-cost averaging). 0 = aucun.",
    )

    if lt_horizons:
        lt_horizons_sorted = sorted(lt_horizons)
        mu_d = (1 + lt_ann_ret / 100) ** (1 / 252) - 1
        sig_d = (lt_ann_vol / 100) / np.sqrt(252)
        lt_n_paths = 5000
        rng_lt = np.random.default_rng(int(seed))

        # Longest horizon in business days
        max_days = max(lt_horizons_sorted) * 252
        daily_rets = rng_lt.normal(mu_d, sig_d, size=(max_days, lt_n_paths))
        cum = np.cumprod(1 + daily_rets, axis=0)

        # Add monthly contributions: every ~21 business days
        if lt_contrib > 0:
            contrib_paths = np.zeros((max_days + 1, lt_n_paths))
            contrib_paths[0] = snapshot.market_value
            for d in range(1, max_days + 1):
                contrib_paths[d] = contrib_paths[d - 1] * (1 + daily_rets[d - 1])
                if d % 21 == 0:
                    contrib_paths[d] += lt_contrib
            final_values = {
                yr: contrib_paths[yr * 252] for yr in lt_horizons_sorted
            }
        else:
            final_values = {
                yr: snapshot.market_value * cum[yr * 252 - 1] for yr in lt_horizons_sorted
            }

        rows_lt = []
        for yr in lt_horizons_sorted:
            vals = final_values[yr]
            p10, p25, p50, p75, p90 = np.percentile(vals, [10, 25, 50, 75, 90])
            avg = float(vals.mean())
            total_invested = snapshot.market_value + lt_contrib * 12 * yr
            rows_lt.append({
                "Horizon": f"{yr} ans",
                "Valeur moyenne": avg,
                "10e %ile (pessimiste)": p10,
                "25e %ile": p25,
                "Médiane": p50,
                "75e %ile": p75,
                "90e %ile (optimiste)": p90,
                "Rendement moyen total": (avg / snapshot.market_value - 1) if lt_contrib == 0 else (avg / total_invested - 1),
                "Prob. perte": float((vals < snapshot.market_value).mean()),
            })

        df_lt = pd.DataFrame(rows_lt)

        st.dataframe(
            df_lt.style.format({
                "Valeur moyenne": "{:,.0f}",
                "10e %ile (pessimiste)": "{:,.0f}",
                "25e %ile": "{:,.0f}",
                "Médiane": "{:,.0f}",
                "75e %ile": "{:,.0f}",
                "90e %ile (optimiste)": "{:,.0f}",
                "Rendement moyen total": "{:.1%}",
                "Prob. perte": "{:.1%}",
            }).background_gradient(subset=["Médiane"], cmap="RdYlGn"),
            use_container_width=True,
        )

        # Fan chart
        fig_lt = go.Figure()
        yr_labels = [r["Horizon"] for r in rows_lt]
        p10_vals = [r["10e %ile (pessimiste)"] for r in rows_lt]
        p25_vals = [r["25e %ile"] for r in rows_lt]
        p50_vals = [r["Médiane"] for r in rows_lt]
        p75_vals = [r["75e %ile"] for r in rows_lt]
        p90_vals = [r["90e %ile (optimiste)"] for r in rows_lt]
        avg_vals = [r["Valeur moyenne"] for r in rows_lt]

        fig_lt.add_trace(go.Scatter(
            x=yr_labels + yr_labels[::-1], y=p90_vals + p10_vals[::-1],
            fill="toself", fillcolor="rgba(70,130,180,0.10)", line=dict(width=0),
            name="10e–90e %ile", showlegend=True,
        ))
        fig_lt.add_trace(go.Scatter(
            x=yr_labels + yr_labels[::-1], y=p75_vals + p25_vals[::-1],
            fill="toself", fillcolor="rgba(70,130,180,0.20)", line=dict(width=0),
            name="25e–75e %ile", showlegend=True,
        ))
        fig_lt.add_trace(go.Scatter(x=yr_labels, y=p50_vals, mode="lines+markers",
            line=dict(color="orange", width=2), marker=dict(size=8), name="Médiane"))
        fig_lt.add_trace(go.Scatter(x=yr_labels, y=avg_vals, mode="lines+markers",
            line=dict(color="steelblue", width=2, dash="dot"), marker=dict(size=6), name="Moyenne"))
        fig_lt.add_hline(y=snapshot.market_value, line_dash="dash", line_color="grey",
                         annotation_text="Valeur actuelle")

        fig_lt.update_layout(
            title=f"Projection long terme — μ={lt_ann_ret:.1f}%/an, σ={lt_ann_vol:.1f}%/an"
                  + (f", +{lt_contrib:,}/mois" if lt_contrib > 0 else ""),
            xaxis_title="Horizon",
            yaxis_title="Valeur portefeuille",
            height=450,
        )
        st.plotly_chart(fig_lt, use_container_width=True)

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
