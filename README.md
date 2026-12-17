# U.S. Home Care Industry Statistics

A standalone web page of U.S. home care statistics for ClearDesk Business Insights. It uses only free, official sources and updates itself.

- **Automatic, checked every day:** BLS monthly jobs in home health care services, BLS aide employment and wages (national and every state), and Census Bureau population and 65+ share.
- **Updated by hand once a year:** CMS spending and projections, the Medicare payment rule, MedPAC, and BLS 10-year projections. These are published as yearly reports with no API, so their figures live in `config/yearly_data.json`.

If a source is down or returns something that fails a sanity check, the page keeps the last good data and says so at the top. It never fills in estimates.

## Set it up (about 10 minutes, once)

1. **Create a GitHub repository.** On github.com, choose **New repository**, name it (for example `home-care-stats`), and create it. Private is fine if your GitHub plan supports Pages for private repositories. Otherwise make it public; it contains only public government data.
2. **Upload these files.** On the new repository's page, choose **uploading an existing file**, drag in everything from this folder (keep the folder structure, including the `.github` folder), and commit. Tip: hidden folders like `.github` may not show in Finder or Explorer; the GitHub Desktop app or `git push` handles them reliably.
3. **Turn on GitHub Pages.** In the repository, go to **Settings → Pages**. Under **Build and deployment → Source**, choose **GitHub Actions**.
4. **(Recommended) Add a free BLS API key.** Register at https://data.bls.gov/registrationEngine/ and BLS emails you a key. In the repository, go to **Settings → Secrets and variables → Actions → New repository secret**, name it `BLS_API_KEY`, and paste the key. It works without a key, but the key raises BLS's daily limits.
5. **Run it the first time.** Go to **Actions → Update home care statistics → Run workflow**. After a couple of minutes the page is live at `https://<your-github-name>.github.io/<repository-name>/`, also shown in **Settings → Pages**.

From then on it runs every morning by itself.

## Refreshing on demand

The page has a **Refresh data now** button. It opens the workflow on GitHub; choose **Run workflow**, wait about two minutes, then reload the page. Anyone with write access to the repository can do this.

## Updating the yearly figures

When a yearly source publishes a new edition (the page's "How this page stays current" table shows when), open `config/yearly_data.json` on GitHub, choose the pencil icon, replace the numbers, `edition` and `verified_on`, and commit. The site rebuilds automatically. Copy numbers exactly from the source.

## Running it on a computer instead

Requires Python 3.9 or later, nothing else.

```
python scripts/fetch_data.py     # fetch the latest data
python scripts/build_site.py     # build site/index.html
```

Open `site/index.html` in a browser, or put the `site` folder on any web server.

## Files

| Path | What it is |
| --- | --- |
| `scripts/fetch_data.py` | Fetches BLS and Census data, checks it, and updates `data/live_data.json` |
| `scripts/build_site.py` | Builds the page into `site/` |
| `templates/index.html` | The page design |
| `config/yearly_data.json` | Figures updated by hand once a year |
| `data/live_data.json` | Automatic data (committed so history is kept) |
| `.github/workflows/update.yml` | Daily schedule and publishing |
| `tests/` | Checks run before every update |

## Sources

- BLS Current Employment Statistics, series CES6562160001 (https://data.bls.gov/timeseries/CES6562160001)
- BLS Occupational Employment and Wage Statistics, SOC 31-1120 (https://www.bls.gov/oes/)
- BLS Employment Projections (https://www.bls.gov/ooh/healthcare/home-health-aides-and-personal-care-aides.htm)
- Census Bureau Population Estimates, NC-EST-AGESEX-RES (https://www.census.gov/programs-surveys/popest.html)
- CMS National Health Expenditure Accounts (https://www.cms.gov/data-research/statistics-trends-and-reports/national-health-expenditure-data)
- CMS Home Health Prospective Payment System rules (https://www.cms.gov/medicare/payment/prospective-payment-systems/home-health)
- MedPAC Reports to the Congress (https://www.medpac.gov/)
