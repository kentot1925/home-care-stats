#!/usr/bin/env python3
"""Build the HVAC and real estate pages (site/hvac/, site/real-estate/).

Every number comes from data/live_data.json (fetched from the BLS API by
fetch_data.py) or config/yearly_data.json (copied from BLS pages, with a
reminder when the next edition is due). Job titles, descriptions and
work-from-home scores come from config/industry_pages.json. The only
figures computed here are labelled "calculated" on the page: changes over
time and jobs x average pay.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
CONTEXT_ROLES = {"11-9141", "41-9021", "41-9022"}   # fetched for the pay table, not office roles

DASH = "\u2014"
CUR = ' aria-current="page"'
CES_TABLE = "https://www.bls.gov/web/empsit/ceseeb1a.htm"

INDUSTRY_TEXT = {
    "hvac": {
        "slug": "hvac",
        "title": "U.S. HVAC Industry Statistics",
        "crumb": "HVAC statistics",
        "meta": "U.S. HVAC industry jobs, pay, outlook, remote office roles and technicians by state, from free official BLS data, updated automatically.",
        "lede": "Jobs, pay, outlook and remote office roles at U.S. heating, ventilation and air-conditioning businesses, from free official sources only: the Bureau of Labor Statistics. BLS counts HVAC businesses inside <i>plumbing, heating, and air-conditioning contractors</i> (NAICS 238220) and doesn't publish them separately from plumbing.",
        "jobs_label": "Plumbing, heating, and air-conditioning contractors",
        "firms": "plumbing, heating and air-conditioning contractors",
        "jobs_intro": "Monthly payroll jobs at plumbing, heating and air-conditioning contractors, where 68% of HVAC technicians work (BLS). This is the most detailed industry BLS publishes that covers HVAC businesses; it also includes plumbing contractors, which BLS does not count separately.",
        "occ_nav": "HVAC technicians",
        "outlook": "hvac_outlook",
        "state_title": "HVAC technicians by state",
        "state_intro": "Heating, air conditioning, and refrigeration mechanics and installers (SOC 49-9021) in every industry, by state. OEWS counts wage and salary workers; the self-employed are not included.",
        "remote_intro": "Office roles at plumbing, heating and air-conditioning contractors (NAICS 238220) that can be done fully remotely. BLS publishes these for HVAC and plumbing contractors together.",
    },
    "re": {
        "slug": "real-estate",
        "title": "U.S. Real Estate Industry Statistics",
        "crumb": "Real estate statistics",
        "meta": "U.S. real estate industry jobs, pay, outlook, remote office roles and sales agents by state, from free official BLS data, updated automatically.",
        "lede": "Jobs, pay, outlook and remote office roles in U.S. real estate (NAICS 531: brokerages, property managers, landlords and related services), from free official sources only: the Bureau of Labor Statistics.",
        "jobs_label": "Real estate (NAICS 531)",
        "firms": "real estate firms",
        "jobs_intro": "Monthly payroll jobs across real estate. These count employees on payroll; self-employed agents and brokers are not included.",
        "occ_nav": "Agents and brokers",
        "outlook": "re_outlook",
        "state_title": "Real estate sales agents by state",
        "state_intro": "Real estate sales agents (SOC 41-9022) in every industry, by state. OEWS counts wage and salary workers only; BLS reports that 54% of sales agents are self-employed, so these counts are much lower than the total number of agents.",
        "remote_intro": "Office roles at real estate firms (NAICS 531) that can be done fully remotely.",
    },
}


def esc(s) -> str:
    return html.escape(str(s))


def comma(n) -> str:
    return f"{n:,.0f}"


def money(n, d=0) -> str:
    return f"${n:,.{d}f}"


def month_name(ym: str, short=False) -> str:
    y, m = ym.split("-")
    name = MONTHS[int(m) - 1]
    return f"{name[:3]} {y}" if short else f"{name} {y}"


def signed(n: float, unit="") -> str:
    return ("+" if n >= 0 else "\u2212") + f"{abs(n):,.0f}{unit}"


def year_ago(obs: list[dict]) -> tuple[dict, dict | None]:
    last = obs[-1]
    y, m = last["month"].split("-")
    prev = next((o for o in obs if o["month"] == f"{int(y) - 1}-{m}"), None)
    return last, prev


def jobs_change(series: dict) -> dict | None:
    if not series or not series.get("observations"):
        return None
    last, prev = year_ago(series["observations"])
    out = {"month": last["month"], "value": last["jobs_thousands"] * 1000, "prelim": last["preliminary"]}
    if prev:
        out["change"] = (last["jobs_thousands"] - prev["jobs_thousands"]) * 1000
        out["pct"] = (last["jobs_thousands"] - prev["jobs_thousands"]) / prev["jobs_thousands"] * 100
        out["prev_month"] = prev["month"]
    return out


def spct(x: float) -> str:
    return ("+" if x >= 0 else "\u2212") + f"{abs(x):.1f}%"


def p_tag(prelim: bool) -> str:
    return " (preliminary)" if prelim else ""


CSS_EXTRA = """
.mini { display:flex; align-items:flex-end; gap:6px; height:190px; margin:8px 0 4px; }
.mini .col { flex:1; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; height:100%; min-width:0; }
.mini .b { width:100%; max-width:46px; background: var(--accent); border-radius:4px 4px 0 0; }
.mini .b.p { background: var(--accent-soft); }
.mini .v { font-size:.7rem; font-variant-numeric: tabular-nums; margin-bottom:3px; white-space:nowrap; }
.mini .m { font-size:.7rem; color: var(--muted); margin-top:5px; text-align:center; }
@media (max-width: 640px) { .mini .v { display:none; } .mini .col:nth-child(even) .m { visibility:hidden; } }
.sources a { overflow-wrap: anywhere; }
"""


def base_css() -> str:
    t = (ROOT / "templates" / "index.html").read_text()
    return t[t.index("<style>") + 7:t.index("</style>")] + CSS_EXTRA


def sort_script() -> str:
    return """
document.querySelectorAll("table.sortable").forEach(function(t) {
  var ths = t.querySelectorAll("th");
  ths.forEach(function(th, i) {
    var b = th.querySelector("button"); if (!b) return;
    b.addEventListener("click", function() {
      var asc = th.getAttribute("aria-sort") !== "ascending";
      ths.forEach(function(h) { h.removeAttribute("aria-sort"); });
      th.setAttribute("aria-sort", asc ? "ascending" : "descending");
      var rows = Array.prototype.slice.call(t.tBodies[0].rows);
      rows.sort(function(a, b) {
        var x = a.cells[i], y = b.cells[i];
        var v = (x.dataset.v !== undefined) ? ((+x.dataset.v || -1) - (+y.dataset.v || -1)) : x.textContent.localeCompare(y.textContent);
        return asc ? v : -v;
      });
      rows.forEach(function(r) { t.tBodies[0].appendChild(r); });
    });
  });
});
var f = document.getElementById("state-filter");
if (f) f.addEventListener("input", function() {
  var q = f.value.toLowerCase();
  document.querySelectorAll("#state-table tbody tr").forEach(function(r) { r.hidden = r.cells[0].textContent.toLowerCase().indexOf(q) < 0; });
});
"""


def page(ind: str, live: dict, yearly: dict, cfg: dict, status: dict, changes: list, built_at: str) -> str:
    T = INDUSTRY_TEXT[ind]
    occs = cfg["occupations"]
    hours = cfg.get("full_time_hours", 2080)
    jobs = live.get(f"{ind}_jobs") or {}
    roles_d = live.get(f"{ind}_roles") or {}
    states_d = live.get(f"{ind}_states") or {}
    out_y = yearly.get(T["outlook"], {})
    series = jobs.get("series", {})
    main = series.get(jobs.get("main", ""), {})
    mc = jobs_change(main)

    # ---------- summary and stat cards
    summ, stats = [], []
    if mc:
        s = f"{T['jobs_label'].split(' (')[0]} employed <b>{comma(mc['value'])}</b> people in {month_name(mc['month'])}{p_tag(mc['prelim'])}"
        if "change" in mc:
            s += f", a change of {signed(mc['change'])} (<b>{spct(mc['pct'])}</b>) from {month_name(mc['prev_month'])}"
        summ.append(s + ".")
        stats.append((comma(mc["value"]), f"Jobs, {month_name(mc['month'], True)}{' (p)' if mc['prelim'] else ''}", f'<a href="{CES_TABLE}">BLS CES</a>'))
        if "change" in mc:
            stats.append((spct(mc['pct']), f"Change in jobs over 12 months (calculated)", f'<a href="{CES_TABLE}">BLS CES</a>'))
    if ind == "re":
        sub = {sid: jobs_change(s) for sid, s in series.items()}
        rpm, off = sub.get("CES5553131101"), sub.get("CES5553120001")
        if rpm and off and "change" in rpm and "change" in off:
            summ.append(f"Over the 12 months to {month_name(rpm['month'])}, residential property manager jobs changed by <b>{signed(rpm['change'])}</b> and jobs at offices of real estate agents and brokers by <b>{signed(off['change'])}</b>.")
        if out_y:
            summ.append(f"Brokers and sales agents earned a median <b>{money(out_y['median_pay_annual'])}</b> in {out_y['pay_year']}; {out_y['self_employed_brokers_pct']}% of brokers and {out_y['self_employed_agents_pct']}% of sales agents are self-employed.")
        est = yearly.get("re_establishments", {})
        if est:
            stats.append((comma(est["private_establishments"]), f"Private real estate establishments, {est['quarter']}{' (p)' if est.get('preliminary') else ''}", f'<a href="{esc(est["url"])}">BLS QCEW</a>'))
        if out_y:
            stats += [(comma(out_y["jobs_base"]), f"Real estate brokers and sales agents, {out_y['base_year']}", f'<a href="{esc(out_y["url"])}">BLS OOH</a>'),
                      (money(out_y["median_pay_annual"]), f"Median yearly pay, brokers and agents, {out_y['pay_year']}", f'<a href="{esc(out_y["url"])}">BLS OOH</a>'),
                      (f"+{out_y['growth_pct']}%", f"Projected job growth, brokers and agents, {out_y['base_year']}\u2013{str(out_y['end_year'])[2:]}", f'<a href="{esc(out_y["url"])}">BLS Employment Projections</a>')]
    else:
        if out_y:
            summ.append(f"BLS projects HVAC technician jobs to grow <b>{out_y['growth_pct']}%</b> from {out_y['base_year']} to {out_y['end_year']}, with about <b>{comma(out_y['openings_per_year'])}</b> openings a year.")
            stats += [(comma(out_y["jobs_base"]), f"HVAC mechanics and installers, {out_y['base_year']}", f'<a href="{esc(out_y["url"])}">BLS OOH</a>'),
                      (money(out_y["median_pay_annual"]), f"Median yearly pay, HVAC technicians, {out_y['pay_year']}", f'<a href="{esc(out_y["url"])}">BLS OOH</a>'),
                      (f"+{out_y['growth_pct']}%", f"Projected job growth, HVAC technicians, {out_y['base_year']}\u2013{str(out_y['end_year'])[2:]}", f'<a href="{esc(out_y["url"])}">BLS Employment Projections</a>'),
                      (comma(out_y["openings_per_year"]), "Projected openings a year, HVAC technicians", f'<a href="{esc(out_y["url"])}">BLS Employment Projections</a>')]
    stat_html = "".join(f'<div class="card stat"><span class="num{" sm" if len(a) > 9 else ""}">{esc(a)}</span><span class="label">{esc(b)}</span><span class="src">{c}</span></div>' for a, b, c in stats)

    # ---------- jobs chart (last 13 months)
    chart = '<p class="note">Jobs data not available yet.</p>'
    if main.get("observations"):
        pts = main["observations"][-13:]
        vals = [p["jobs_thousands"] for p in pts]
        lo, hi = min(vals) * 0.99, max(vals)
        rng = (hi - lo) or 1
        cols = "".join(
            f'<div class="col" title="{month_name(p["month"])}: {comma(p["jobs_thousands"] * 1000)}{" (preliminary)" if p["preliminary"] else ""}"><div class="v">{p["jobs_thousands"]:,.1f}</div><div class="b{" p" if p["preliminary"] else ""}" style="height:{(p["jobs_thousands"] - lo) / rng * 80 + 12:.1f}%"></div><div class="m">{month_name(p["month"], True).replace(" ", "<br>")}</div></div>'
            for p in pts)
        chart = f'<div class="mini" role="img" aria-label="{esc(T["jobs_label"])}, jobs by month">{cols}</div><p class="note">Thousands of jobs, seasonally adjusted. Lighter bars are preliminary; BLS revises them over the next two months. Bars start above zero to show the change. <a href="{esc(main.get("source_url", CES_TABLE))}">Series {esc(jobs.get("main", ""))}</a>.</p>'

    sub_html = ""
    others = [(sid, s) for sid, s in series.items() if sid != jobs.get("main")]
    if others:
        rows = []
        for sid, s in others:
            c = jobs_change(s)
            rows.append((s["title"], c))
        mx = max(c["value"] for _, c in rows if c) if rows else 1
        title = "The wider trade" if ind == "hvac" else "Where real estate jobs are"
        sub_html = f'<h3 style="margin:26px 0 10px">{title}</h3><div class="bars">' + "".join(
            f'<div class="bar-row"><span>{esc(t)}</span><span class="bar-val">{comma(c["value"])}</span><div class="track"><div class="fill" style="width:{c["value"] / mx * 100:.1f}%"></div></div><span class="bar-sub">{month_name(c["month"])}{" (p)" if c["prelim"] else ""}' + (f'; {signed(c["change"])} over 12 months (calculated)' if "change" in c else "") + '</span></div>'
            for t, c in rows if c) + f'</div><p class="note">Seasonally adjusted. Source: BLS Current Employment Statistics via the BLS API.</p>'

    # ---------- occupation section
    occ_html = ""
    if out_y:
        if ind == "hvac":
            d = occs["49-9021"]
            cards = [(money(out_y["median_pay_annual"]), f"Median pay, {out_y['pay_year']} ({money(out_y['median_pay_hourly'], 2)}/hr)"),
                     (f"+{comma(out_y['change'])}", f"Projected new jobs, {out_y['base_year']}\u2013{str(out_y['end_year'])[2:]}")] + \
                    [(money(v), f"Median pay in {n.lower()}, {out_y['pay_year']}") for n, v in out_y["median_pay_by_industry"]]
            employers, emp_title = out_y["employers"], "Where HVAC technicians work"
            intro = f"<b>{esc(d['title'])}</b> (SOC 49-9021): {esc(d['description'])}"
        else:
            cards = [(money(out_y["median_pay_brokers"]), f"Median pay, brokers, {out_y['pay_year']}"),
                     (money(out_y["median_pay_agents"]), f"Median pay, sales agents, {out_y['pay_year']}"),
                     (f"+{comma(out_y['change'])}", f"Projected new jobs, {out_y['base_year']}\u2013{str(out_y['end_year'])[2:]}"),
                     (comma(out_y["openings_per_year"]), "Projected openings a year")]
            employers, emp_title = out_y["employers_agents"], "Where sales agents work"
            intro = " ".join(f"<b>{esc(occs[c]['title'])}</b> ({c}): {esc(occs[c]['description'])}" for c in ("41-9021", "41-9022"))
        card_html = "".join(f'<div class="card stat"><span class="num sm">{esc(a)}</span><span class="label">{esc(b)}</span><span class="src">BLS OOH</span></div>' for a, b in cards)
        emp_html = "".join(f'<div class="bar-row"><span>{esc(n)}</span><span class="bar-val">{p}%</span><div class="track"><div class="fill" style="width:{p}%"></div></div></div>' for n, p in employers)
        side = ""
        if ind == "re":
            ctx = {r["soc"]: r for r in roles_d.get("roles", [])}
            prow = [(occs[c]["title"], ctx[c]["hourly_median"]) for c in ("11-9141", "41-9021", "41-9022") if c in ctx and ctx[c].get("hourly_median")]
            if prow:
                side = f'<div class="card"><h3>Median hourly pay inside real estate firms, May {roles_d["year"]}</h3><table><tbody>' + "".join(
                    f'<tr><td>{esc(t)}</td><td class="n">{money(v, 2)}</td></tr>' for t, v in prow) + f'</tbody></table><p class="src" style="margin-top:10px">Employees only. Source: BLS OEWS, {esc(roles_d.get("industry", ""))}.</p></div>'
            note = f"Brokers: {out_y['self_employed_brokers_pct']}% self-employed. "
        else:
            note = ""
        occ_html = f'''<section id="occupation">
  <h2>{esc(T["occ_nav"])}</h2>
  <p class="intro">{intro}</p>
  <div class="grid">{card_html}</div>
  <div class="grid2" style="margin-top:14px">
    <div class="card"><h3>{emp_title}</h3><div class="bars">{emp_html}</div><p class="src" style="margin-top:12px">Share of {out_y["base_year"]} jobs. {note}Source: <a href="{esc(out_y["url"])}">BLS Occupational Outlook Handbook</a> ({esc(out_y["edition"])}).</p></div>
    {side}
  </div>
</section>'''

    # ---------- remote office roles
    roles_html, opp_html = '<p class="note">Office-role data not available yet.</p>', ""
    if roles_d.get("roles"):
        yr = roles_d["year"]
        office = [r for r in roles_d["roles"] if r["soc"] not in CONTEXT_ROLES and r["soc"] in occs]
        remote = [r for r in office if occs[r["soc"]]["remote_score"] == 1 and r.get("employment")]
        left = [r for r in office if occs[r["soc"]]["remote_score"] < 1]
        remote.sort(key=lambda r: -r["employment"])
        rows = "".join(
            f'<tr><td><b>{esc(occs[r["soc"]]["title"])}</b> <span class="note" style="margin:0">{r["soc"]}</span><br><span class="note" style="margin:0;display:block">{esc(occs[r["soc"]]["description"])}</span></td>'
            f'<td class="n" data-v="{r["employment"]}">{comma(r["employment"])}</td>'
            f'<td class="n" data-v="{r.get("hourly_median") or ""}">{money(r["hourly_median"], 2) if r.get("hourly_median") else DASH}</td>'
            f'<td class="n" data-v="{r.get("annual_mean") or ""}">{money(r["annual_mean"]) if r.get("annual_mean") else DASH}</td></tr>'
            for r in remote)
        left_txt = "; ".join(f'{esc(occs[r["soc"]]["title"])} (score {occs[r["soc"]]["remote_score"]:.2f}' + (f', {comma(r["employment"])} jobs' if r.get("employment") else "") + ")" for r in left)
        roles_html = f'''<div class="table-wrap"><table class="role-table sortable">
    <thead><tr><th><button>Job title and official description</button></th><th class="n"><button>Jobs</button></th><th class="n"><button>Median hourly</button></th><th class="n"><button>Average yearly pay</button></th></tr></thead>
    <tbody>{rows}</tbody></table></div>
  <p class="note"><b>Which roles are shown:</b> only office roles that can be done fully remotely, scored 1.0 in the Dingel and Neiman work-from-home classification (Journal of Public Economics, 2020), built from the U.S. Department of Labor's O*NET survey of each job's working conditions. Left out because they can't be done fully remotely: {left_txt}.</p>
  <p class="note">May {yr} estimates for {esc(roles_d.get("industry", ""))}, BLS Occupational Employment and Wage Statistics, via the BLS API. Job titles and descriptions: 2018 Standard Occupational Classification (BLS), shortened in places. Click a column to sort.</p>'''

        pay = [r for r in remote if r.get("annual_mean")]
        for r in pay:
            r["pool"] = r["employment"] * r["annual_mean"]
        pay.sort(key=lambda r: -r["pool"])
        total_emp = sum(r["employment"] for r in remote)
        total_pool = sum(r["pool"] for r in pay)
        mx = max((r["pool"] for r in pay), default=1)
        bars = "".join(
            f'<div class="bar-row"><span>{esc(occs[r["soc"]]["title"])}</span><span class="bar-val">{money(r["pool"] / 1e9, 2)}B</span><div class="track"><div class="fill" style="width:{r["pool"] / mx * 100:.1f}%"></div></div><span class="bar-sub">{comma(r["employment"])} jobs \u00d7 {money(r["annual_mean"])} average pay</span></div>'
            for r in pay)
        trend = ""
        if mc and "change" in mc:
            trend += f"<li>{esc(T['jobs_label'])}: <b>{signed(mc['change'])}</b> jobs ({spct(mc['pct'])}) over the 12 months to {month_name(mc['month'])}{' (p)' if mc['prelim'] else ''}.</li>"
        if ind == "re":
            for sid in ("CES5553131101", "CES5553120001"):
                c = jobs_change(series.get(sid))
                if c and "change" in c:
                    trend += f"<li>{esc(series[sid]['title'])}: <b>{signed(c['change'])}</b> jobs over the 12 months to {month_name(c['month'])}{' (p)' if c['prelim'] else ''}.</li>"
        elif out_y:
            trend += f"<li>HVAC technician jobs projected to grow <b>{out_y['growth_pct']}%</b> from {out_y['base_year']} to {out_y['end_year']}.</li><li>About <b>{comma(out_y['openings_per_year'])}</b> HVAC technician openings a year.</li>"
        calc_data = json.dumps([{"t": occs[r["soc"]]["title"], "h": r["hourly_median"]} for r in remote if r.get("hourly_median")]).replace("<", "\\u003c")
        opp_html = f'''<section id="opportunities">
  <h2>VA opportunities: the numbers</h2>
  <p class="opp-lead">BLS counts <b>{comma(total_emp)}</b> jobs in the {len(remote)} fully remote office roles at {T["firms"]}. Their combined pay is about <b>{money(total_pool / 1e9, 1)} billion</b> a year (calculated: jobs \u00d7 average yearly pay, May {yr}).</p>
  <div class="grid2">
    <div class="card"><h3>Payroll in each remote role <span class="tag data">BLS data, calculated</span></h3><div class="bars">{bars}</div></div>
    <div class="card"><h3>Recent trends <span class="tag data">BLS data</span></h3><ul class="tasks" style="font-size:.95rem">{trend}</ul></div>
  </div>
  <h3 style="margin:26px 0 10px">Savings calculator</h3>
  <p class="note" style="margin:0 0 12px">Enter ClearDesk's hourly rate to compare it with the U.S. median wage for each remote role in this industry. Nothing you type is saved or sent.</p>
  <div class="calc">
    <label>ClearDesk hourly rate (USD)<input type="number" id="calc-rate" min="0" step="0.5" inputmode="decimal" placeholder="e.g. your rate"></label>
    <label>Full-time VAs<input type="number" id="calc-vas" min="1" step="1" value="1"></label>
  </div>
  <div class="table-wrap"><table class="role-table" id="calc-table"><thead><tr><th>Role</th><th class="n">U.S. median hourly</th><th class="n">Yearly difference</th></tr></thead><tbody></tbody></table></div>
  <p class="note" id="calc-note"></p>
  <script>
  (function() {{
    var roles = {calc_data}, hours = {hours};
    var rateIn = document.getElementById("calc-rate"), vasIn = document.getElementById("calc-vas"), tb = document.querySelector("#calc-table tbody"), note = document.getElementById("calc-note");
    function c(n) {{ return Math.round(n).toLocaleString("en-US"); }}
    function calc() {{
      var rate = parseFloat(rateIn.value), n = Math.max(1, Math.round(parseFloat(vasIn.value) || 1)), ok = isFinite(rate);
      tb.innerHTML = "";
      roles.forEach(function(r) {{
        var tr = document.createElement("tr"), d = ok ? (r.h - rate) * hours * n : null;
        tr.innerHTML = "<td></td><td class='n'>$" + r.h.toFixed(2) + "</td><td class='n save'>" + (ok ? (d < 0 ? "\u2212$" : "$") + c(Math.abs(d)) : "\u2014") + "</td>";
        tr.firstChild.textContent = r.t; tb.appendChild(tr);
      }});
      note.textContent = ok ? "Yearly difference = (U.S. median hourly wage \u2212 ClearDesk rate) \u00d7 " + c(hours) + " full-time hours \u00d7 " + n + " VA" + (n > 1 ? "s" : "") + ". U.S. wages exclude benefits and payroll taxes, so an employer's full cost is higher." : "Enter a rate to see the difference for each role.";
    }}
    rateIn.addEventListener("input", calc); vasIn.addEventListener("input", calc); calc();
  }})();
  </script>
</section>'''

    # ---------- states
    st_html = '<p class="note">State data not available yet.</p>'
    if states_d.get("states"):
        nat = states_d.get("national", {})
        rows = "".join(
            f'<tr><td>{esc(s["state"])}</td><td class="n" data-v="{s.get("employment") or ""}">{comma(s["employment"]) if s.get("employment") else DASH}</td>'
            f'<td class="n" data-v="{s.get("annual_median") or ""}">{money(s["annual_median"]) if s.get("annual_median") else DASH}</td>'
            f'<td class="n" data-v="{s.get("hourly_median") or ""}">{money(s["hourly_median"], 2) if s.get("hourly_median") else DASH}</td></tr>'
            for s in sorted(states_d["states"], key=lambda s: -(s.get("employment") or 0)))
        natline = f'U.S. total: {comma(nat["employment"])} jobs, median {money(nat["annual_median"])} a year.' if nat.get("employment") and nat.get("annual_median") else ""
        st_html = f'''<div class="table-tools"><input type="search" id="state-filter" placeholder="Filter states" aria-label="Filter states"></div>
  <div class="table-wrap"><table class="state-table sortable" id="state-table">
    <thead><tr><th><button>State</button></th><th class="n"><button>Jobs</button></th><th class="n"><button>Median yearly pay</button></th><th class="n"><button>Median hourly</button></th></tr></thead>
    <tbody>{rows}</tbody></table></div>
  <p class="note">May {states_d["year"]}, BLS Occupational Employment and Wage Statistics via the BLS API. {natline} \u2014 means BLS did not publish the figure. Click a column to sort.</p>'''

    # ---------- status and changes
    src = (status or {}).get("sources", {})
    mine = [k for k in src if k.startswith(ind + "_")]
    bad = [k for k in mine if not src[k].get("ok")]
    run_at = (status or {}).get("run_at", "")
    status_txt = (f"Checked {esc(run_at[:10])}. " if run_at else "") + ("All sources up to date." if not bad else f"{len(bad)} source(s) could not be reached; showing the previous data.")
    label = "HVAC:" if ind == "hvac" else "Real estate:"
    recent = [(e["date"], n) for e in (changes or [])[:3] for n in e.get("notes", []) if n.startswith(label)]
    ch_html = ""
    if recent:
        ch_html = '<div class="changes"><h3>What changed</h3><ul>' + "".join(f"<li>{esc(d)}: {esc(n[len(label):].strip())}</li>" for d, n in recent[:6]) + "</ul></div>"

    links = [("../", "Home care", False)] + [(f'../{v["slug"]}/', v["crumb"].replace(" statistics", ""), k == ind) for k, v in INDUSTRY_TEXT.items()]
    switch = ('<nav class="ind-switch" aria-label="Choose an industry"><div class="ind-inner"><span class="ind-label">Industry</span>'
              + "".join(f'<a href="{u}"{CUR if cur else ""}>{esc(n)}</a>' for u, n, cur in links) + "</div></nav>")

    yearly_src = [out_y] + ([yearly["re_establishments"]] if ind == "re" and yearly.get("re_establishments") else [])
    sources = [("BLS Current Employment Statistics", "Monthly payroll jobs by industry, via the BLS API, checked every morning.", CES_TABLE),
               ("BLS Occupational Employment and Wage Statistics", "Office-role pay by industry and pay by state, via the BLS API, checked weekly.", "https://www.bls.gov/oes/")] + \
              [(y["source"], f'{y["edition"]}. Copied by hand; a reminder opens when the next edition is due.', y["url"]) for y in yearly_src if y] + \
              [("BLS 2018 SOC definitions", "Official job titles and descriptions.", cfg["soc_definitions_url"]),
               ("Dingel and Neiman, \u201cHow Many Jobs Can Be Done at Home?\u201d", "Which occupations can be done remotely (built from O*NET).", cfg["teleworkable_url"])]
    src_html = "".join(f'<div class="card"><h3>{esc(t)}</h3><p>{esc(w)}</p><p><a href="{esc(u)}" target="_blank" rel="noopener">{esc(u)}</a></p></div>' for t, w, u in sources)

    faq = [
        ("How often does this page update?", "Monthly jobs are checked every morning from the BLS API. Office-role pay and the state table are published once a year and are checked once a week. Projections and the other yearly figures are copied from BLS pages; a reminder opens on GitHub when the next edition is due."),
        ("How do you decide a role can be done remotely?", "We use the Dingel and Neiman classification (Journal of Public Economics, 2020), which rates each U.S. occupation on whether it can be done from home, based on the Department of Labor's O*NET survey of working conditions. Only roles scored 1.0 are listed."),
        ("Does \u201ccan be done remotely\u201d mean it can be done from the Philippines or another country?", "The classification measures whether the work needs a physical presence, not where the worker lives. Whether a U.S. firm can use a worker abroad for a role can also depend on licensing, data-privacy and contract rules, which this page doesn't cover."),
        ("What does \u201c(p)\u201d mean?", "Preliminary. BLS revises each month's jobs figure twice as more survey responses come in."),
    ]
    if ind == "hvac":
        faq.insert(0, ("Why \u201cplumbing, heating and air-conditioning contractors\u201d instead of HVAC?", "BLS groups HVAC and plumbing contractors into one industry (NAICS 238220) and doesn't publish them separately. HVAC technician figures (SOC 49-9021) are counted by occupation, across all industries."))
    else:
        faq.insert(0, ("Why are the agent counts different across this page?", "The Occupational Outlook Handbook counts all brokers and agents, including the self-employed. Industry and state tables from OEWS count only people on a payroll, so they show far fewer."))
    faq_html = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(T["title"])} | ClearDesk Business Insights</title>
<meta name="description" content="{esc(T["meta"])}">
<style>{base_css()}</style>
</head>
<body>
{switch}
<div class="wrap">
<header class="hero" id="top">
  <p class="crumbs">ClearDesk / Business Insights / {esc(T["crumb"])}</p>
  <h1>{esc(T["title"])}</h1>
  <p class="lede">{T["lede"]}</p>
  <p class="summary">{" ".join(summ)}</p>
  {ch_html}
  <div class="statusbar"><span><span class="dot" style="background:var({'--ok' if not bad else '--warn'})"></span>{status_txt}</span><p>Updates automatically every morning from the BLS API. No action needed.</p></div>
  <nav class="toc" aria-label="On this page">
    <a href="#numbers">By the numbers</a><a href="#workforce">Workforce</a><a href="#occupation">{esc(T["occ_nav"])}</a><a href="#roles">Remote roles</a><a href="#opportunities">VA opportunities</a><a href="#states">By state</a><a href="#faq">Questions</a><a href="#sources">Sources</a>
  </nav>
</header>
<section id="numbers"><h2>By the numbers</h2><p class="intro">Headline figures, each with its source and date.</p><div class="grid">{stat_html}</div></section>
<section id="workforce"><h2>Workforce</h2><p class="intro">{esc(T["jobs_intro"])}</p><div class="card"><h3>{esc(T["jobs_label"])}, last 13 months</h3>{chart}</div>{sub_html}</section>
{occ_html}
<section id="roles"><h2>Remote office roles in the industry</h2><p class="intro">{esc(T["remote_intro"])}</p>{roles_html}</section>
{opp_html}
<section id="states"><h2>{esc(T["state_title"])}</h2><p class="intro">{esc(T["state_intro"])}</p>{st_html}</section>
<section id="faq"><h2>Questions</h2>{faq_html}</section>
<section id="sources"><h2>Sources</h2><p class="intro">Free, official sources only. Figures we calculated are marked as such.</p><div class="sources">{src_html}</div><p class="note">Download the data behind this page: <a href="data/jobs_monthly.csv" download>monthly jobs (CSV)</a>, <a href="data/office_roles.csv" download>office roles (CSV)</a>, <a href="data/by_state.csv" download>by state (CSV)</a>, <a href="data/data.json">all data on this page (JSON)</a>.</p></section>
<footer>Built {esc(built_at[:10])}. ClearDesk Business Insights.</footer>
</div>
<script>{sort_script()}</script>
</body>
</html>"""


YEARLY_KEYS = {"hvac": ["hvac_outlook"], "re": ["re_outlook", "re_establishments"]}


def page_data(ind: str, live: dict, yearly: dict) -> dict:
    """Only this industry's data: no other industry's figures are written to its folder."""
    return {"live": {k: v for k, v in live.items() if k.startswith(ind + "_")},
            "yearly": {k: yearly[k] for k in YEARLY_KEYS[ind] if k in yearly}}


def _csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    import csv
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def build_all(out: Path, live: dict, yearly: dict, status: dict, changes: list, built_at: str) -> list[Path]:
    cfg = json.loads((ROOT / "config" / "industry_pages.json").read_text())
    paths = []
    for ind, T in INDUSTRY_TEXT.items():
        d = out / T["slug"]
        (d / "data").mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(page(ind, live, yearly, cfg, status, changes, built_at))
        (d / "data" / "data.json").write_text(json.dumps(page_data(ind, live, yearly), indent=2, ensure_ascii=False))
        rows = []
        for sid, s in ((live.get(f"{ind}_jobs") or {}).get("series") or {}).items():
            rows += [dict(o, series_id=sid, industry=s["title"]) for o in s.get("observations", [])]
        _csv(d / "data" / "jobs_monthly.csv", rows, ["series_id", "industry", "month", "jobs_thousands", "preliminary"])
        office = [dict(r, title=cfg["occupations"].get(r["soc"], {}).get("title", ""), remote_score=cfg["occupations"].get(r["soc"], {}).get("remote_score"))
                  for r in (live.get(f"{ind}_roles") or {}).get("roles", [])]
        _csv(d / "data" / "office_roles.csv", office, ["soc", "title", "employment", "hourly_median", "annual_mean", "remote_score"])
        _csv(d / "data" / "by_state.csv", (live.get(f"{ind}_states") or {}).get("states", []),
             ["state", "abbr", "fips", "employment", "annual_median", "hourly_median"])
        paths.append(d / "index.html")
    return paths
