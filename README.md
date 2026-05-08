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

## Installation et lancement — Docker (recommandé sur Raspberry Pi)

```bash
# Cloner et démarrer (première fois : build ~5 min sur Pi)
git clone <repo> dashboardSimulation
cd dashboardSimulation
docker compose up -d

# Voir les logs
docker compose logs -f

# Reconstruire après une mise à jour du code
docker compose up -d --build
```

Le dashboard est accessible sur `http://<ip-du-pi>:8501`.

Le fichier `data/portfolio.json` est monté depuis l'hôte (volume `./data`) — il survit aux redémarrages du conteneur.

Le `docker-compose.yml` utilise `restart: unless-stopped`, donc le dashboard repart automatiquement au reboot du Pi.

> **ARM64 / Raspberry Pi 4** : l'image `python:3.11-slim` est multi-arch, Docker le gère nativement. La première compilation peut prendre ~5 min à cause de `scipy`.

## Installation sans Docker (alternative)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py --server.address 0.0.0.0 --server.port 8501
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
