# Arlington rental search

A cheap, always-on house hunter for a group of 4 near Clarendon Metro.

- **No AI running 24/7.** A plain Python scan runs every 2 hours on a home PC, applies rule-based filters and a 0–100 match score, and posts **only new matches** to Discord.
- **Sources:** Zillow (also covers HotPads and Trulia, which share its listings) and Craigslist. Apartments.com was checked and mostly repeats Zillow's houses.
- **Criteria page:** `docs/index.html`, served on GitHub Pages, with sliders and toggles that filter the list and map live.

## Where it runs

Zillow blocks cloud servers (GitHub Actions included), so the scan runs from a home Windows PC via Task Scheduler, every 2 hours from 7am to 11pm while the PC is on. Each run pushes `docs/listings.json`, and GitHub Pages serves the page from `docs/`.

## Setup on the PC (one time)

```powershell
git clone https://github.com/<you>/arlington-rental-search.git
cd arlington-rental-search
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env      # then paste the Discord webhook URL into .env
powershell -ExecutionPolicy Bypass -File windows\install_schedule.ps1
```

Logs go to `logs/scan.log`. Run a scan now with `Start-ScheduledTask -TaskName "Arlington Rental Scan"`.

GitHub Pages: repo Settings → Pages → Deploy from a branch → `main` / `/docs`.

## Changing criteria

Open the page, move the sliders, then click **Use these for alerts**. It copies the settings and opens `docs/criteria.json` on GitHub; paste, commit, and the next scan uses them.

## How matching works

`scraper/score.py` (mirrored in the page's JavaScript):
- Hard filters: beds, baths, stretch budget, house/townhouse, walk to an Orange/Silver Metro station ≤ max + leeway. Homes that clearly lack parking or laundry are dropped; homes where it's unknown still show (and alert) with a ❓ so you can ask.
- Score: price vs ideal and max, walk time, near Clarendon, standalone house, parking, laundry, yard, porch, favorite neighborhoods, and **availability within ±21 days of March 1** (+10).
- Walk times are straight-line distance × 1.3 at 3 mph, so treat them as ±3 min.
