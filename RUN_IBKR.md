# Run IBKR Paper Trading

## Reset paper account to match your capital

IBKR paper accounts start with ~$100k simulated balance. To see real P&L from your $500:

1. In TWS: **Account** → **Settings** (or **Manage Account**)
2. **Paper Trading** → **Reset** → Set balance to **$500**
3. Restart the paper runner

---

To see updates in both the dashboard and IBKR TWS, follow these steps **in order**.

## 1. Start TWS (Trader Workstation)

- Log in to **paper trading**
- Enable API: Edit → Global Configuration → API → Settings
  - Enable "Enable ActiveX and Socket Clients"
  - Port: **7497**
  - Ensure "Read-Only API" is **unchecked**
- Keep TWS open

## 2. Start the IBKR Paper Runner

```bash
make paper-ibkr-small
```

**Important:** Do **NOT** run `make paper` or `make paper-sim`. Those use simulation only and will **not** send orders to IBKR.

- `make paper-ibkr-small` – sends stock orders to IBKR (500 CAD config, 2‑min ticks)
- `make paper-ibkr` – same but with larger config
- `make paper-ibkr-small-once` – run a single tick for testing

## 3. Start the Dashboard

In a **second terminal**:

```bash
make dashboard
```

Then open: http://localhost:8000/dashboard

## 4. Check .env

Ensure your `.env` has:

```
BROKER=ibkr
IBKR_HOST=127.0.0.1
IBKR_PORT=7497
IBKR_CLIENT_ID=2
```

(The paper runner uses client_id 1 from config; the API uses 2 from .env.)

## Troubleshooting

- **Error 321: API in Read-Only mode** – TWS is blocking orders. Edit → Global Configuration → API → Settings → **uncheck** "Read-Only API".
- **Polygon rate limited** – Config uses Yahoo by default. If using Polygon, reduce `symbols_per_tick` or upgrade plan.
- **Yahoo Finance 403 / CONNECT tunnel failed** – Often caused by proxy, VPN, or corporate firewall. Try `provider: polygon` in config.
- **No quotes in dashboard** – Quotes now fall back to Yahoo when DataHub is unavailable.
- **GUI shows 100k instead of IBKR balance** – TWS must be running. The API reads equity from TWS.
- **No orders in TWS** – Ensure you run `make paper-ibkr-small` (not `make paper`). Check TWS is connected and API is enabled.
- **Client ID conflict** – If another app uses client 1 or 2, change `IBKR_CLIENT_ID` in .env and `client_id` in `configs/ibkr_paper_small.yaml`.
