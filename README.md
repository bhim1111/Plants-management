# Bish Center: plant nursery management

Tracks plants in batches from seed to sale, with a public website, a sales screen and QR labels. Also keeps supplies, attendance and pay. Built with Django 6.1 and SQLite. There is no JavaScript build step.

## Run it

```sh
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo        # sample data; prints a login
python manage.py runserver
```

Open http://127.0.0.1:8000. To start with your own data instead, use an empty database: run `python manage.py createsuperuser` in place of `seed_demo`, add locations under Setup, then species, then batches.

Run the tests with `python manage.py test --parallel 4`.

## How it works

- **Batch**: plants of one species started together. It has a code, a stage and a location.
- **BatchEvent**: the permanent history. Every stock change goes through [services.py](nursery/services.py), which updates the count and writes the event together.
- **Roles**: any login can water, record losses, move batches and sell. Managers (tick "staff status" in Setup) can also edit species and prices, correct counts, void sales and see costs and reports. Only managers can open staff, attendance and payroll.
- **Inventory**: pots, soil, feed and so on. Every change is a `SupplyMove`, made through [services.py](nursery/services.py). Selling or potting plants does not use up supplies by itself.
- **Pay**: the rules are in [payroll.py](nursery/payroll.py). A monthly salary is reduced only by absences and half days, so weekly days off need no marking. A daily wage pays only marked days. Months are calendar (Gregorian) months. Paying locks that month's attendance; cancelling the payslip unlocks it. Tax, social security and overtime are **not** calculated.
- **Animation**: [flora.js](nursery/static/nursery/flora.js) draws every plant from its stage and watering state. [hero.js](nursery/static/nursery/hero.js) runs the home page. The logo opening plays once per visit ([intro.js](nursery/static/nursery/intro.js)); [motion.js](nursery/static/nursery/motion.js) moves the plant cards. All respect the device's reduced-motion setting.

## Settings (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `NURSERY_NAME`, `NURSERY_TAGLINE`, `NURSERY_PHONE`, `NURSERY_ADDRESS` | "Bish Center", "Save every soul", blank | Shown on the website and receipts |
| `NURSERY_CURRENCY` | `Rs` | Shown before prices |
| `TIME_ZONE` | `Asia/Kathmandu` | Decides when "today" starts |
| `SITE_URL` | the address you are using | Printed in QR codes. **Set this before printing real labels** |
| `SQLITE_PATH` | `db.sqlite3` | Database file |
| `DJANGO_DEBUG` | `1` | Set to `0` on a real server |
| `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` | none | Required when debug is off |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | none | For example `https://nursery.example.com` |

## Going live on Render

[render.yaml](render.yaml) sets up a paid web service with a 1 GB disk that holds the database. Don't switch it to the free plan: free services have no disk, so every restart would erase your records.

1. In Render, create a Blueprint from this repository and apply it.
2. When the service is live, open its **Shell** and run `python manage.py createsuperuser`. The online database starts empty.
3. If you add your own domain, set `DJANGO_ALLOWED_HOSTS` and `SITE_URL` to it before printing labels.

## Public demo

[render-demo.yaml](render-demo.yaml) runs a separate, free copy with sample data that anyone can open from its login page. In Render, create a second Blueprint from this repository and set its path to `render-demo.yaml`. The data resets whenever the service restarts. Never set `DEMO_PASSWORD` on the real site.

## Going live elsewhere

Use a WSGI server such as gunicorn behind HTTPS, and run `python manage.py collectstatic`. The proxy must set `X-Forwarded-Proto` itself. Back up the database file daily. Login attempts are not rate-limited, so add that at the proxy.

Research behind the design: [docs/MARKET_RESEARCH.md](docs/MARKET_RESEARCH.md).
