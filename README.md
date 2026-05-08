# Market Simulation Dashboard

Dashboard Python/Streamlit pour simuler le comportement d'un portefeuille personnel sous différents scénarios de marché. Pensé pour tourner sur Raspberry Pi et accessible depuis n'importe quel navigateur du réseau local.

## Fonctionnalités

- **Sources de portefeuille**
  - Saisie manuelle (tableau éditable)
  - Import CSV (`symbol,quantity,avg_cost,asset_class,currency`)
  - Connexion IBKR via `ib_insync` (IB Gateway / TWS local)
- **Simulations**
  - 🎲 **Monte Carlo** — multivariée gaussienne ou bootstrap, avec percentiles 5/50/95 et probabilité de perte
  - 📉 **Stress tests historiques** — rejoue 6 crises majeures (2000, 2008, 2011, 2015, 2020, 2022) sur le portefeuille actuel
  - ⚙️ **Scénarios personnalisés** — chocs par symbole ou par classe d'actif, avec contribution par position
  - 📊 **VaR / CVaR** — historique et paramétrique, avec visualisation de la distribution des rendements

Les prix sont récupérés via `yfinance` (donc tout ticker Yahoo Finance fonctionne : `AAPL`, `ASML.AS`, `BTC-USD`, `^GSPC`, etc.).

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Lancement

En local :
```bash
streamlit run app.py
```

Sur Raspberry Pi (accessible depuis le LAN à `http://<ip-du-pi>:8501`) :
```bash
streamlit run app.py --server.address 0.0.0.0 --server.port 8501
```

Pour lancer au démarrage du Pi, créez un service systemd `/etc/systemd/system/dashboard.service` :

```ini
[Unit]
Description=Market Simulation Dashboard
After=network.target

[Service]
User=pi
WorkingDirectory=/home/pi/dashboardSimulation
ExecStart=/home/pi/dashboardSimulation/.venv/bin/streamlit run app.py --server.address 0.0.0.0 --server.port 8501
Restart=always

[Install]
WantedBy=multi-user.target
```

Puis :
```bash
sudo systemctl enable --now dashboard
```

## Connexion IBKR

1. Installez et lancez **IB Gateway** (plus léger que TWS, recommandé pour Raspberry Pi).
2. Activez l'API : *Configure → Settings → API → Settings* — cochez "Enable ActiveX and Socket Clients".
3. Notez le port (par défaut `4002` paper, `4001` live).
4. Dans le dashboard, choisissez **IBKR API** dans la sidebar et cliquez sur *Connecter*.

⚠️ Si IBKR Gateway tourne sur une autre machine que le Pi, ajoutez l'IP du Pi à *Trusted IPs* dans la config API.

## Format CSV d'import

```csv
symbol,quantity,avg_cost,asset_class,currency
AAPL,10,150.0,Equity,USD
SPY,25,420.0,ETF,USD
BTC-USD,0.5,30000,Crypto,USD
```

## Structure

- `app.py` — interface Streamlit
- `portfolio.py` — gestion du portefeuille (manuel, CSV, IBKR)
- `market_data.py` — téléchargement des prix (yfinance + fallback synthétique)
- `simulations.py` — Monte Carlo, stress, scénarios, VaR/CVaR
- `data/portfolio.json` — portefeuille persisté localement

## Avertissement

Outil pédagogique. Les simulations reposent sur des hypothèses (normalité, stationnarité) qui ne tiennent pas en période de stress. Ne constitue pas un conseil en investissement.
