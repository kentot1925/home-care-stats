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
from datetime import date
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
        "short": "HVAC",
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
        "short": "Real estate",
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
.chart.svgwrap { overflow-x: auto; }
.chart.svgwrap svg { min-width: 620px; }
"""


READING_JS = """
(function () {
  document.querySelectorAll("p.note.fold").forEach(function (p) {
    var d = document.createElement("details"); d.className = "more";
    var s = document.createElement("summary"); s.textContent = "About this data"; d.appendChild(s);
    p.parentNode.insertBefore(d, p); d.appendChild(p);
  });
  var nav = document.getElementById("sec-nav"), links = nav ? nav.querySelectorAll("a") : [], tt = document.getElementById("to-top");
  var secs = Array.prototype.map.call(links, function (a) { return document.querySelector(a.getAttribute("href")); });
  function onScroll() {
    var y = window.scrollY + 130, idx = -1;
    secs.forEach(function (s, i) { if (s && s.offsetTop <= y) idx = i; });
    Array.prototype.forEach.call(links, function (a, i) { a.classList.toggle("on", i === idx); });
    if (idx >= 0 && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = links[idx].offsetLeft - 20;
    if (tt) tt.classList.toggle("show", window.scrollY > 900);
  }
  window.addEventListener("scroll", onScroll, { passive: true }); onScroll();
})();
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


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKDAY = {"hvac": 1, "re": 2}


def line_svg(obs: list[dict], key: str, label: str, height: int = 260, fmt=lambda v: f"{v:,.0f}") -> str:
    """A small responsive line chart drawn on the server (no scripts, no external libraries)."""
    if len(obs) < 2:
        return ""
    W, H, L, R, T, B = 900, height, 64, 16, 14, 30
    vals = [o[key] for o in obs]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad

    def x(i):
        return L + (W - L - R) * i / (len(obs) - 1)

    def y(v):
        return T + (H - T - B) * (1 - (v - lo) / (hi - lo))

    grid = ""
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        grid += (f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="var(--grid)"/>'
                 f'<text x="{L - 8}" y="{y(v) + 4:.1f}" text-anchor="end">{esc(fmt(v))}</text>')
    years = ""
    for i, o in enumerate(obs):
        if o["month"].endswith("-01"):
            years += (f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{H - B}" y2="{H - B + 5}" stroke="var(--muted)"/>'
                      f'<text x="{x(i):.1f}" y="{H - 8}" text-anchor="middle">{o["month"][:4]}</text>')
    final = [i for i, o in enumerate(obs) if not o.get("preliminary")]
    n0 = final[-1] if final else 0
    pts = " ".join(f"{x(i):.1f},{y(obs[i][key]):.1f}" for i in final)
    prel = " ".join(f"{x(i):.1f},{y(obs[i][key]):.1f}" for i in range(n0, len(obs)))
    has_p = any(o.get("preliminary") for o in obs)
    dot = f'<circle cx="{x(len(obs) - 1):.1f}" cy="{y(obs[-1][key]):.1f}" r="4" fill="var(--accent)"/>'
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(label)}">'
            f'{grid}{years}<polyline points="{pts}" fill="none" stroke="var(--accent)" stroke-width="2.5"/>'
            + (f'<polyline points="{prel}" fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-dasharray="5 4"/>' if has_p else "")
            + f"{dot}</svg>")


def card(num, label, source, sm=False) -> str:
    return (f'<div class="card stat"><span class="num{" sm" if sm or len(num) > 9 else ""}">{esc(num)}</span>'
            f'<span class="label">{esc(label)}</span><span class="src">{source}</span></div>')


CALC_JS = """
(function() {
  var roles = __ROLES__, hours = __HOURS__;
  var rateIn = document.getElementById("calc-rate"), vasIn = document.getElementById("calc-vas"), tb = document.querySelector("#calc-table tbody"), note = document.getElementById("calc-note");
  if (!rateIn) return;
  function c(n) { return Math.round(n).toLocaleString("en-US"); }
  function m(n) { return (n < 0 ? "\\u2212$" : "$") + Math.abs(n).toFixed(2); }
  function calc() {
    var rate = parseFloat(rateIn.value), n = Math.max(1, Math.round(parseFloat(vasIn.value) || 1)), ok = isFinite(rate);
    tb.innerHTML = "";
    roles.forEach(function(r) {
      var tr = document.createElement("tr"), d = ok ? (r.h - rate) * hours * n : null;
      tr.innerHTML = "<td></td><td class='n'>$" + r.h.toFixed(2) + "</td><td class='n'>" + (ok ? m(r.h - rate) : "\\u2014") + "</td><td class='n save'>" + (ok ? (d < 0 ? "\\u2212$" : "$") + c(Math.abs(d)) : "\\u2014") + "</td>";
      tr.firstChild.textContent = r.t; tb.appendChild(tr);
    });
    note.textContent = ok ? "Yearly difference = (U.S. median hourly wage \\u2212 ClearDesk rate) \\u00d7 " + c(hours) + " full-time hours \\u00d7 " + n + " VA" + (n > 1 ? "s" : "") + ". U.S. wages exclude benefits and payroll taxes, so an employer's full cost is higher." : "Enter a rate to see the difference for each role.";
  }
  rateIn.addEventListener("input", calc); vasIn.addEventListener("input", calc); calc();
})();
"""


def page(ind: str, live: dict, yearly: dict, cfg: dict, status: dict, changes: list, built_at: str) -> str:
    T = INDUSTRY_TEXT[ind]
    occs = cfg["occupations"]
    hours = cfg.get("full_time_hours", 2080)
    jobs = live.get(f"{ind}_jobs") or {}
    roles_d = live.get(f"{ind}_roles") or {}
    states_d = live.get(f"{ind}_states") or {}
    qcew = live.get(f"{ind}_qcew") or {}
    ppi = live.get(f"{ind}_ppi") or {}
    out_y = yearly.get(T["outlook"], {})
    series = jobs.get("series", {})
    main = series.get(jobs.get("main", ""), {})
    mc = jobs_change(main)
    q_us = qcew.get("us") or {}
    nat = states_d.get("national") or {}
    occ_name = "HVAC technicians" if ind == "hvac" else "Real estate sales agents"
    src = (status or {}).get("sources", {})
    oo_link = f'<a href="{esc(out_y.get("url", ""))}">BLS Occupational Outlook Handbook</a>' if out_y else ""
    q_link = '<a href="https://www.bls.gov/cew/">BLS QCEW</a>'
    span = f"{out_y.get('base_year')}\u2013{str(out_y.get('end_year', ''))[2:]}" if out_y else ""
    who = "HVAC mechanics and installers" if ind == "hvac" else "Real estate brokers and sales agents"
    who_l = "HVAC mechanics and installers" if ind == "hvac" else "real estate brokers and sales agents"

    # ---------- summary
    summ = []
    if mc:
        s = (f"{T['jobs_label'].split(' (')[0]} employed <b>{comma(mc['value'])}</b> people in "
             f"{month_name(mc['month'])}{p_tag(mc['prelim'])}")
        if "change" in mc:
            s += f", a change of {signed(mc['change'])} (<b>{spct(mc['pct'])}</b>) from {month_name(mc['prev_month'])}"
        summ.append(s + ".")
    if q_us:
        summ.append(f"In {qcew['year']}, <b>{comma(q_us['establishments'])}</b> private establishments paid an average of "
                    f"<b>{money(q_us['avg_annual_pay'])}</b> a year per employee.")
    if out_y:
        if ind == "hvac":
            summ.append(f"BLS projects HVAC technician jobs to grow <b>{out_y['growth_pct']}%</b> from {out_y['base_year']} to "
                        f"{out_y['end_year']}, with about <b>{comma(out_y['openings_per_year'])}</b> openings a year.")
        else:
            summ.append(f"Brokers and sales agents earned a median <b>{money(out_y['median_pay_annual'])}</b> in {out_y['pay_year']}; "
                        f"{out_y['self_employed_brokers_pct']}% of brokers and {out_y['self_employed_agents_pct']}% of sales agents are self-employed.")

    # ---------- by the numbers
    cards = []
    if mc:
        cards.append(card(comma(mc["value"]), f"Jobs, {month_name(mc['month'], True)}{' (p)' if mc['prelim'] else ''}", f'<a href="{CES_TABLE}">BLS CES</a>'))
        if "change" in mc:
            cards.append(card(spct(mc["pct"]), "Change in jobs over 12 months (calculated)", f'<a href="{CES_TABLE}">BLS CES</a>'))
    if q_us:
        cards.append(card(comma(q_us["establishments"]), f"Private establishments, {qcew['year']}", q_link))
        cards.append(card(money(q_us["avg_annual_pay"]), f"Average yearly pay in the industry, {qcew['year']}", q_link))
    if out_y:
        cards.append(card(comma(out_y["jobs_base"]), f"{who}, {out_y['base_year']}", oo_link))
        cards.append(card(money(out_y["median_pay_annual"]), f"Median yearly pay, {who_l}, {out_y['pay_year']}", oo_link))
        cards.append(card(f"+{out_y['growth_pct']}%", f"Projected job growth, {who_l}, {span}", oo_link))
        cards.append(card(comma(out_y["openings_per_year"]), f"Projected openings a year, {who_l}", oo_link))
    numbers = (f'<section id="numbers"><h2>{esc(T["short"])} by the numbers</h2><p class="intro">Headline figures, each from a federal '
               f'source. The period under each label is the latest the source has published.</p><div class="grid">{"".join(cards)}</div></section>')

    # ---------- industry size and growth (mirrors "Spending and growth")
    size = ""
    if q_us:
        def chg(pct):
            return f"; {spct(pct)} from {qcew['year'] - 1}" if pct is not None else ""
        scards = [card(comma(q_us["establishments"]), f"Establishments{chg(q_us.get('estab_pct_chg'))}", q_link, True),
                  card(comma(q_us["employment"]), f"Average employment{chg(q_us.get('employment_pct_chg'))}", q_link, True),
                  card(f"{money(q_us['total_wages'] / 1e9, 1)}B", f"Total wages paid{chg(q_us.get('wages_pct_chg'))}", q_link, True),
                  card(money(q_us["avg_annual_pay"]), f"Average yearly pay{chg(q_us.get('pay_pct_chg'))}", q_link, True)]
        top = sorted([s for s in qcew.get("states", []) if s.get("employment")], key=lambda s: -s["employment"])[:10]
        mx = top[0]["employment"] if top else 1
        bars = "".join(
            f'<div class="bar-row"><span>{esc(s["state"])}</span><span class="bar-val">{comma(s["employment"])}</span>'
            f'<div class="track"><div class="fill" style="width:{s["employment"] / mx * 100:.1f}%"></div></div>'
            f'<span class="bar-sub">{comma(s["establishments"]) if s.get("establishments") else DASH} establishments \u00b7 '
            f'{money(s["avg_annual_pay"]) if s.get("avg_annual_pay") else DASH} average yearly pay</span></div>' for s in top)
        size = f"""<section id="size">
  <h2>Industry size and growth</h2>
  <p class="intro">The BLS Quarterly Census of Employment and Wages counts every establishment that reports to state unemployment insurance programs, so it covers nearly all private employers in {esc(qcew.get("industry", ""))}. Figures are {qcew["year"]} annual averages for the private sector; changes are from {qcew["year"] - 1} as published by BLS.</p>
  <div class="grid">{"".join(scards)}</div>
  <div class="card" style="margin-top:14px"><h3>Employment by state, {qcew["year"]} (top 10)</h3><div class="bars">{bars}</div><p class="note">Private sector, annual average. A dash means BLS did not publish the figure. All states are in the industry-by-state download below.</p></div>
  <div class="callout"><p><strong>Why there is no revenue figure.</strong> Industry revenue comes from the Census Bureau's Economic Census, whose data service requires a registered key. This page shows employment and wages from BLS instead.</p></div>
</section>"""

    # ---------- workforce
    wf_chart, wf_cards = '<p class="note">Jobs data not available yet.</p>', ""
    if main.get("observations"):
        obs = main["observations"]
        wf_chart = '<div class="chart svgwrap">' + line_svg(obs, "jobs_thousands", T["jobs_label"] + " jobs by month", fmt=lambda v: f"{v:,.0f}k") + "</div>"
        feb20 = next((o for o in obs if o["month"] == "2020-02"), None)
        c = [card(comma(mc["value"]), f"Jobs, {month_name(mc['month'])}{' (preliminary)' if mc['prelim'] else ''}", "BLS CES", True)]
        if "change" in mc:
            c.append(card(signed(mc["change"]), f"Change over 12 months ({spct(mc['pct'])}, calculated)", "BLS CES", True))
        if feb20:
            d = mc["value"] - feb20["jobs_thousands"] * 1000
            c.append(card(signed(d), f"Change since February 2020 ({spct(d / (feb20['jobs_thousands'] * 1000) * 100)}, calculated)", "BLS CES", True))
        wf_cards = '<div class="grid" style="margin-top:14px">' + "".join(c) + "</div>"
    sub_html = ""
    others = [(sid, s) for sid, s in series.items() if sid != jobs.get("main")]
    if others:
        rows = [(s["title"], jobs_change(s)) for sid, s in others]
        rows = [(t, c) for t, c in rows if c]
        if rows:
            mx = max(c["value"] for _, c in rows)
            sub_html = ('<div class="card" style="margin-top:14px"><h3>Where real estate jobs are</h3><div class="bars">' + "".join(
                f'<div class="bar-row"><span>{esc(t)}</span><span class="bar-val">{comma(c["value"])}</span><div class="track"><div class="fill" style="width:{c["value"] / mx * 100:.1f}%"></div></div>'
                f'<span class="bar-sub">{month_name(c["month"])}{" (p)" if c["prelim"] else ""}' + (f'; {signed(c["change"])} over 12 months (calculated)' if "change" in c else "") + "</span></div>"
                for t, c in rows) + '</div><p class="note">Seasonally adjusted. Source: BLS Current Employment Statistics.</p></div>')
    emp_card, pay_card = "", ""
    if out_y:
        emp = out_y["employers"] if ind == "hvac" else out_y["employers_agents"]
        emp_html = "".join(f'<div class="bar-row"><span>{esc(n)}</span><span class="bar-val">{p}%</span><div class="track"><div class="fill" style="width:{p}%"></div></div></div>' for n, p in emp)
        extra = "" if ind == "hvac" else f" Brokers: {out_y['self_employed_brokers_pct']}% self-employed."
        emp_card = f'<div class="card"><h3>Where {occ_name.lower() if ind == "re" else occ_name} work</h3><div class="bars">{emp_html}</div><p class="note">Share of {out_y["base_year"]} jobs.{extra} Source: {oo_link}.</p></div>'
    if nat.get("annual_median"):
        hourly = (f'<span class="w">or</span><span class="num sm">{money(nat["hourly_median"], 2)}</span><span class="w">an hour</span>'
                  if nat.get("hourly_median") else "")
        p10 = money(nat["annual_p10"]) if nat.get("annual_p10") else DASH
        p90 = money(nat["annual_p90"]) if nat.get("annual_p90") else DASH
        pay_card = f"""<div class="card"><h3>{esc(occ_name)}: pay, May {states_d["year"]}</h3>
      <div class="vs"><span class="num">{money(nat["annual_median"])}</span><span class="w">median a year</span>{hourly}</div>
      <div class="range">
        <div><div class="num">{p10}</div><div class="src">Lowest 10% earn less</div></div>
        <div class="mid"><div class="num">{money(nat["annual_median"])}</div><div class="src">Median</div></div>
        <div><div class="num">{p90}</div><div class="src">Highest 10% earn more</div></div>
      </div>
      <p class="note">All industries. Wage and salary workers only; the self-employed are not included. Source: BLS OEWS.</p></div>"""
    workforce = f"""<section id="workforce">
  <h2>Workforce</h2>
  <p class="intro">{esc(T["jobs_intro"])}</p>
  <div class="card"><h3>{esc(T["jobs_label"])}: jobs by month</h3>{wf_chart}<p class="note fold">Thousands of jobs, seasonally adjusted. The dashed end of the line is preliminary; BLS revises it over the next two months. Series <a href="{esc(main.get("source_url", CES_TABLE))}">{esc(jobs.get("main", ""))}</a>.</p></div>
  {wf_cards}{sub_html}
  <div class="grid2" style="margin-top:14px">{emp_card}{pay_card}</div>
</section>"""

    # ---------- by state (occupation)
    st_html = '<p class="note">State data not available yet.</p>'
    if states_d.get("states"):
        def td(v, f):
            return f'<td class="n" data-v="{v if v is not None else ""}">{f(v) if v is not None else DASH}</td>'
        rows = "".join(
            f'<tr><td>{esc(s["state"])}</td>' + td(s.get("employment"), comma) + td(s.get("location_quotient"), lambda v: f"{v:.2f}")
            + td(s.get("annual_median"), money) + td(s.get("annual_mean"), money) + "</tr>"
            for s in sorted(states_d["states"], key=lambda s: -(s.get("employment") or 0)))
        natline = f'U.S.: {comma(nat["employment"])} jobs, median {money(nat["annual_median"])} a year.' if nat.get("employment") and nat.get("annual_median") else ""
        st_html = f"""<div class="table-tools"><input type="search" id="state-filter" placeholder="Filter states" aria-label="Filter states"><a class="btn" href="data/by_state.csv" download>Download CSV</a></div>
  <div class="table-wrap"><table class="state-table sortable" id="state-table">
    <thead><tr><th><button>State</button></th><th class="n"><button>Jobs</button></th><th class="n"><button>Concentration vs U.S.</button></th><th class="n"><button>Median annual wage</button></th><th class="n"><button>Mean annual wage</button></th></tr></thead>
    <tbody>{rows}</tbody></table></div>
  <p class="note fold">May {states_d["year"]}, BLS Occupational Employment and Wage Statistics. {natline} \u201cConcentration vs U.S.\u201d is the BLS location quotient: this occupation's share of all jobs in the state divided by its share nationally; above 1.0 means a larger share than average. A dash means BLS did not publish the figure. Select a column heading to sort.</p>"""
    states = f'<section id="states"><h2>{esc(T["state_title"])}</h2><p class="intro">{esc(T["state_intro"])}</p>{st_html}</section>'

    # ---------- remote office roles and VA opportunities
    roles_html, opp_html = '<p class="note">Office-role data not available yet.</p>', ""
    if roles_d.get("roles"):
        yr = roles_d["year"]
        office = [r for r in roles_d["roles"] if r["soc"] not in CONTEXT_ROLES and r["soc"] in occs]
        remote = [r for r in office if occs[r["soc"]]["remote_score"] == 1 and r.get("employment")]
        left = [r for r in office if occs[r["soc"]]["remote_score"] < 1]
        remote.sort(key=lambda r: -r["employment"])
        rows = "".join(
            f'<tr><td><b>{esc(occs[r["soc"]]["title"])}</b> <span class="note" style="margin:0">{r["soc"]}</span><br>'
            f'<span class="note" style="margin:0;display:block">{esc(occs[r["soc"]]["description"])}</span></td>'
            f'<td class="n" data-v="{r["employment"]}">{comma(r["employment"])}</td>'
            f'<td class="n" data-v="{r.get("hourly_median") or ""}">{money(r["hourly_median"], 2) if r.get("hourly_median") else DASH}</td>'
            f'<td class="n" data-v="{r.get("annual_mean") or ""}">{money(r["annual_mean"]) if r.get("annual_mean") else DASH}</td></tr>'
            for r in remote)
        left_txt = "; ".join(f'{esc(occs[r["soc"]]["title"])} (score {occs[r["soc"]]["remote_score"]:.2f}'
                             + (f', {comma(r["employment"])} jobs' if r.get("employment") else "") + ")" for r in left)
        roles_html = f"""<div class="table-tools"><a class="btn" href="data/office_roles.csv" download>Download CSV</a></div><div class="table-wrap"><table class="role-table sortable">
    <thead><tr><th><button>Job title and official description</button></th><th class="n"><button>Jobs</button></th><th class="n"><button>Median hourly</button></th><th class="n"><button>Average yearly pay</button></th></tr></thead>
    <tbody>{rows}</tbody></table></div>
  <p class="note fold"><b>Which roles are shown:</b> only office roles that can be done fully remotely, scored 1.0 in the Dingel and Neiman work-from-home classification (Journal of Public Economics, 2020), built from the U.S. Department of Labor's O*NET survey of each job's working conditions. Left out because they can't be done fully remotely: {left_txt}.</p>
  <p class="note fold">May {yr} estimates for {esc(roles_d.get("industry", ""))}, BLS Occupational Employment and Wage Statistics. Job titles and descriptions: 2018 Standard Occupational Classification (BLS), shortened in places. Wages are before benefits and other employer costs. Select a column heading to sort.</p>"""

        pay = [r for r in remote if r.get("annual_mean")]
        for r in pay:
            r["pool"] = r["employment"] * r["annual_mean"]
        pay.sort(key=lambda r: -r["pool"])
        total_emp = sum(r["employment"] for r in remote)
        total_pool = sum(r["pool"] for r in pay)
        mx = max((r["pool"] for r in pay), default=1)
        bars = "".join(
            f'<div class="bar-row"><span>{esc(occs[r["soc"]]["title"])}</span><span class="bar-val">{money(r["pool"] / 1e9, 2)}B</span>'
            f'<div class="track"><div class="fill" style="width:{r["pool"] / mx * 100:.1f}%"></div></div>'
            f'<span class="bar-sub">{comma(r["employment"])} jobs \u00d7 {money(r["annual_mean"])} average pay</span></div>' for r in pay)
        trend = ""
        if mc and "change" in mc:
            trend += (f"<li>{esc(T['jobs_label'])}: <b>{signed(mc['change'])}</b> jobs ({spct(mc['pct'])}) over the 12 months to "
                      f"{month_name(mc['month'])}{' (p)' if mc['prelim'] else ''}.</li>")
        if q_us.get("estab_chg") is not None and q_us.get("estab_pct_chg") is not None:
            trend += f"<li>Private establishments: <b>{signed(q_us['estab_chg'])}</b> ({spct(q_us['estab_pct_chg'])}) from {qcew['year'] - 1} to {qcew['year']}.</li>"
        if ind == "re":
            for sid in ("CES5553131101", "CES5553120001"):
                c = jobs_change(series.get(sid))
                if c and "change" in c:
                    trend += f"<li>{esc(series[sid]['title'])}: <b>{signed(c['change'])}</b> jobs over the 12 months to {month_name(c['month'])}{' (p)' if c['prelim'] else ''}.</li>"
        elif out_y:
            trend += f"<li>HVAC technician jobs projected to grow <b>{out_y['growth_pct']}%</b> from {out_y['base_year']} to {out_y['end_year']}, with about <b>{comma(out_y['openings_per_year'])}</b> openings a year.</li>"
        top5 = sorted([s for s in qcew.get("states", []) if s.get("employment")], key=lambda s: -s["employment"])[:5]
        top5_html = ""
        if top5:
            top5_html = (f'<h3 style="margin:26px 0 10px">Where the industry is biggest <span class="tag data">BLS data</span></h3>'
                         f'<p class="note" style="margin:0 0 12px">States with the most private-sector jobs in {esc(qcew.get("industry", ""))}, {qcew["year"]} (BLS QCEW).</p>'
                         '<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(170px,1fr))">' + "".join(
                             f'<div class="card stat"><span class="label">{esc(s["state"])}</span><span class="num sm">{comma(s["employment"])}</span>'
                             f'<span class="src">jobs \u00b7 {comma(s["establishments"]) if s.get("establishments") else DASH} establishments</span></div>' for s in top5) + "</div>")
        calc_data = json.dumps([{"t": occs[r["soc"]]["title"], "h": r["hourly_median"]} for r in remote if r.get("hourly_median")]).replace("<", "\\u003c")
        calc_js = CALC_JS.replace("__ROLES__", calc_data).replace("__HOURS__", str(hours))
        opp_html = f"""<section id="opportunities">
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
  <div class="table-wrap"><table class="role-table" id="calc-table"><thead><tr><th>Role</th><th class="n">U.S. median hourly</th><th class="n">Difference per hour</th><th class="n">Yearly difference</th></tr></thead><tbody></tbody></table></div>
  <p class="note" id="calc-note"></p>
  {top5_html}
  <script>{calc_js}</script>
</section>"""
    roles = f'<section id="roles"><h2>Remote office roles in the industry</h2><p class="intro">{esc(T["remote_intro"])}</p>{roles_html}</section>'

    # ---------- job outlook
    outlook = ""
    if out_y:
        if ind == "hvac":
            d = occs["49-9021"]
            intro = f"<b>{esc(d['title'])}</b> (SOC 49-9021): {esc(d['description'])}"
            oc = [card(comma(out_y["jobs_base"]), f"Jobs, {out_y['base_year']}", oo_link),
                  card(f"+{comma(out_y['change'])}", f"Projected new jobs, {span}", oo_link),
                  card(f"+{out_y['growth_pct']}%", f"Projected growth, {span}", oo_link),
                  card(comma(out_y["openings_per_year"]), "Projected openings a year", oo_link)] + \
                 [card(money(v), f"Median pay in {n.lower()}, {out_y['pay_year']}", oo_link, True) for n, v in out_y["median_pay_by_industry"]]
        else:
            intro = " ".join(f"<b>{esc(occs[c]['title'])}</b> ({c}): {esc(occs[c]['description'])}" for c in ("41-9021", "41-9022"))
            oc = [card(comma(out_y["jobs_base"]), f"Brokers and sales agents, {out_y['base_year']}", oo_link),
                  card(f"+{comma(out_y['change'])}", f"Projected new jobs, {span}", oo_link),
                  card(f"+{out_y['growth_pct']}%", f"Projected growth, {span}", oo_link),
                  card(comma(out_y["openings_per_year"]), "Projected openings a year", oo_link),
                  card(money(out_y["median_pay_brokers"]), f"Median pay, brokers, {out_y['pay_year']}", oo_link, True),
                  card(money(out_y["median_pay_agents"]), f"Median pay, sales agents, {out_y['pay_year']}", oo_link, True)]
            ctx = {r["soc"]: r for r in roles_d.get("roles", [])}
            pm = ctx.get("11-9141")
            if pm and pm.get("employment") and pm.get("hourly_median"):
                oc.append(card(comma(pm["employment"]), f"Property managers employed at real estate firms, May {roles_d['year']} (median {money(pm['hourly_median'], 2)}/hr)", "BLS OEWS", True))
        outlook = (f'<section id="outlook"><h2>Job outlook</h2><p class="intro">{intro} BLS projects employment ten years ahead and updates the '
                   f'projections every year ({esc(out_y["edition"])}).</p><div class="grid">{"".join(oc)}</div></section>')

    # ---------- prices (mirrors "Medicare payment and policy")
    prices = ""
    if ppi.get("series"):
        pc, first = [], None
        for sid, s in ppi["series"].items():
            o = s["observations"]
            last = o[-1]
            prev = next((x for x in o if x["month"] == f"{int(last['month'][:4]) - 1}{last['month'][4:]}"), None)
            ch = f" {spct((last['index'] - prev['index']) / prev['index'] * 100)} over 12 months (calculated)." if prev else ""
            pc.append(f'<div class="card stat"><span class="label">{esc(s["title"])}</span><span class="num sm">{last["index"]:,.1f}</span>'
                      f'<span class="src">Index, {month_name(last["month"])}{" (p)" if last["preliminary"] else ""}.{ch} '
                      f'<a href="{esc(s["source_url"])}">{esc(sid)}</a></span></div>')
            first = first or s
        chart = line_svg(first["observations"][-60:], "index", first["title"] + " price index", height=220, fmt=lambda v: f"{v:,.0f}")
        prices = f"""<section id="prices">
  <h2>Prices</h2>
  <p class="intro">BLS Producer Price Indexes measure the average change over time in the prices that businesses in this industry receive for their services. An index shows change over time, not a dollar price.</p>
  <div class="grid">{"".join(pc)}</div>
  <div class="card" style="margin-top:14px"><h3>{esc(first["title"])}: price index by month</h3><div class="chart svgwrap">{chart}</div><p class="note fold">Not seasonally adjusted. The dashed end of the line is preliminary; BLS revises producer prices for four months.</p></div>
</section>"""

    # ---------- updates calendar
    def st(keys):
        ss = [src.get(k) for k in keys if src.get(k)]
        if not ss:
            return "\u2014"
        if any(not x.get("ok") for x in ss):
            return '<span class="overdue">Couldn\u2019t reach the source; showing the last good data</span>'
        return "Up to date"
    cal = []
    if mc:
        cal.append(("BLS Current Employment Statistics", "Monthly jobs", "Checked every morning (automatic)",
                    f"{month_name(mc['month'])}{' (preliminary)' if mc['prelim'] else ''}", st([f"{ind}_jobs"])))
    if ppi.get("series"):
        lm = max(s["observations"][-1]["month"] for s in ppi["series"].values())
        cal.append(("BLS Producer Price Index", "Industry prices", "Checked every morning (automatic)", month_name(lm), st([f"{ind}_ppi"])))
    if roles_d or states_d:
        cal.append(("BLS Occupational Employment and Wage Statistics", "Office-role pay; occupation pay and jobs by state",
                    f"Yearly in spring; checked every {DAYS[WEEKDAY[ind]]} (automatic)", f"May {roles_d.get('year') or states_d.get('year')}",
                    st([f"{ind}_roles", f"{ind}_states"])))
    if qcew:
        cal.append(("BLS Quarterly Census of Employment and Wages", "Establishments, employment and wages",
                    f"Annual averages each fall; checked every {DAYS[WEEKDAY[ind]]} (automatic)", str(qcew["year"]), st([f"{ind}_qcew"])))
    if out_y:
        due = date.fromisoformat(out_y["next_due"])
        stat = (f'<span class="overdue">Update due since {esc(out_y["next_due"])}</span>' if due <= date.fromisoformat(built_at[:10])
                else f"Next edition due {esc(out_y['next_due'])}")
        cal.append(("BLS Employment Projections / Occupational Outlook Handbook", "10-year outlook, occupation pay, where they work",
                    "Yearly, late summer; copied by hand with a GitHub reminder", out_y["edition"], stat))
    cal_rows = "".join(f"<tr><td>{esc(a)}</td><td>{esc(b)}</td><td>{esc(c)}</td><td>{esc(d)}</td><td>{e}</td></tr>" for a, b, c, d, e in cal)
    updates = f"""<section id="updates">
  <h2>How this page stays current</h2>
  <p class="intro">Four BLS sources update automatically. The yearly projections have no data feed; their figures are updated by hand in <code>config/yearly_data.json</code>, and GitHub opens a reminder when the next edition is due.</p>
  <div class="table-wrap"><table class="cal-table"><thead><tr><th>Source</th><th>Covers</th><th>How it updates</th><th>Edition on this page</th><th>Status</th></tr></thead><tbody>{cal_rows}</tbody></table></div>
</section>"""

    # ---------- status and changes
    mine = [k for k in src if k.startswith(ind + "_")]
    bad = [k for k in mine if not src[k].get("ok")]
    run_at = (status or {}).get("run_at", "")
    status_txt = ((f"Data checked {esc(run_at[:10])}. " if run_at else "Showing saved data. ")
                  + ("All automatic sources are current." if not bad else f"{len(bad)} source(s) couldn\u2019t be reached; showing the last good data."))
    label = "HVAC:" if ind == "hvac" else "Real estate:"
    recent = [(e["date"], n) for e in (changes or [])[:3] for n in e.get("notes", []) if n.startswith(label)]
    ch_html = ""
    if recent:
        ch_html = ('<div class="changes"><h3>What changed</h3><ul>'
                   + "".join(f"<li>{esc(d)}: {esc(n[len(label):].strip())}</li>" for d, n in recent[:6]) + "</ul></div>")

    links = [("../", "Home care", False)] + [(f'../{v["slug"]}/', v["short"], k == ind) for k, v in INDUSTRY_TEXT.items()]
    switch = ('<nav class="ind-switch" aria-label="Choose an industry"><div class="ind-inner"><span class="ind-label">Industry</span>'
              + "".join(f'<a href="{u}"{CUR if cur else ""}>{esc(n)}</a>' for u, n, cur in links) + "</div></nav>")

    sources = [("BLS Current Employment Statistics", "Monthly payroll jobs by industry, via the BLS API.", CES_TABLE),
               ("BLS Quarterly Census of Employment and Wages", "Establishments, employment and wages by industry and state, from BLS open data files.", "https://www.bls.gov/cew/"),
               ("BLS Occupational Employment and Wage Statistics", "Office-role pay by industry and occupation pay by state, via the BLS API.", "https://www.bls.gov/oes/"),
               ("BLS Producer Price Index", "Prices that businesses in the industry receive, via the BLS API.", "https://www.bls.gov/ppi/")]
    if out_y:
        sources.append((out_y["source"], f'{out_y["edition"]}. Copied by hand; a reminder opens when the next edition is due.', out_y["url"]))
    sources += [("BLS 2018 SOC definitions", "Official job titles and descriptions.", cfg["soc_definitions_url"]),
                ("Dingel and Neiman, \u201cHow Many Jobs Can Be Done at Home?\u201d", "Which occupations can be done remotely (built from O*NET).", cfg["teleworkable_url"])]
    src_html = "".join(f'<div class="card"><h3>{esc(t)}</h3><p>{esc(w)}</p><p><a href="{esc(u)}" target="_blank" rel="noopener">{esc(u)}</a></p></div>' for t, w, u in sources)

    faq = [
        ("How do I get the latest numbers?", "You don\u2019t need to do anything: the page checks BLS every morning and rebuilds itself when BLS publishes something new."),
        ("How do you decide a role can be done remotely?", "We use the Dingel and Neiman classification (Journal of Public Economics, 2020), which rates each U.S. occupation on whether it can be done from home, based on the Department of Labor's O*NET survey of working conditions. Only roles scored 1.0 are listed."),
        ("Does \u201ccan be done remotely\u201d mean it can be done from the Philippines or another country?", "The classification measures whether the work needs a physical presence, not where the worker lives. Whether a U.S. firm can use a worker abroad for a role can also depend on licensing, data-privacy and contract rules, which this page doesn't cover."),
        ("What does this page leave out, and why?", "Anything without a free, official source that works without a registered key: industry revenue (Census Economic Census) and private market-size estimates from paid research firms."),
        ("What does \u201c(p)\u201d mean?", "Preliminary. BLS revises monthly jobs twice and producer prices for four months as more survey responses come in."),
        ("What happens if a source is down?", "The page keeps the last good data for that source and says so in the status at the top and in the table above. It never replaces real figures with estimates."),
    ]
    if ind == "hvac":
        faq.insert(1, ("Why \u201cplumbing, heating and air-conditioning contractors\u201d instead of HVAC?", "BLS groups HVAC and plumbing contractors into one industry (NAICS 238220) and doesn't publish them separately. HVAC technician figures (SOC 49-9021) are counted by occupation, across all industries."))
    else:
        faq.insert(1, ("Why are there different counts of agents on this page?", "The Occupational Outlook Handbook counts all brokers and agents, including the self-employed. Industry and state tables count only people on a payroll, so they show far fewer."))
    faq_html = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)

    toc = [("numbers", "Numbers", numbers), ("size", "Industry size", size), ("workforce", "Workforce", workforce), ("states", "By state", states),
           ("roles", "Remote roles", roles), ("opportunities", "VA opportunities", opp_html), ("outlook", "Outlook", outlook), ("prices", "Prices", prices),
           ("updates", "Updates", updates), ("faq", "Questions", "x"), ("sources", "Sources", "x")]
    toc_html = "".join(f'<a href="#{i}">{t}</a>' for i, t, html in toc if html)
    switch = switch.replace("</div></nav>", f'</div><div class="sec-nav" id="sec-nav" aria-label="Jump to section">{toc_html}</div></nav>'
                            '<a href="#top" class="to-top" id="to-top" aria-label="Back to top">\u2191 Top</a>')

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
  <div class="statusbar"><span><span class="dot" style="background:var({'--ok' if not bad else '--warn'})"></span>{status_txt}</span><p>Updates automatically every morning from BLS. No action needed.</p></div>
</header>
{numbers}
{size}
{workforce}
{states}
{roles}
{opp_html}
{outlook}
{prices}
{updates}
<section id="faq"><h2>Common questions</h2>{faq_html}</section>
<section id="sources"><h2>Sources and methods</h2><p class="intro">Every figure is copied exactly from the agency that publishes it. Nothing is estimated or filled in. The few derived numbers, such as changes over time and jobs \u00d7 average pay, are simple arithmetic on the published figures and are marked \u201ccalculated\u201d.</p><div class="sources">{src_html}</div><p class="note">Download the data behind this page: <a href="data/jobs_monthly.csv" download>monthly jobs (CSV)</a>, <a href="data/industry_by_state.csv" download>industry by state (CSV)</a>, <a href="data/by_state.csv" download>occupation by state (CSV)</a>, <a href="data/office_roles.csv" download>office roles (CSV)</a>, <a href="data/prices.csv" download>prices (CSV)</a>, <a href="data/data.json">all data on this page (JSON)</a>.</p></section>
<footer>Built {esc(built_at[:10])}. ClearDesk Business Insights.</footer>
</div>
<script>{sort_script()}</script>
<script>{READING_JS}</script>
</body>
</html>"""


YEARLY_KEYS = {"hvac": ["hvac_outlook"], "re": ["re_outlook"]}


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
             ["state", "abbr", "fips", "employment", "location_quotient", "annual_median", "annual_mean"])
        _csv(d / "data" / "industry_by_state.csv", (live.get(f"{ind}_qcew") or {}).get("states", []),
             ["state", "abbr", "fips", "establishments", "employment", "total_wages", "avg_annual_pay", "lq_employment",
              "estab_pct_chg", "employment_pct_chg"])
        prows = []
        for sid, s in ((live.get(f"{ind}_ppi") or {}).get("series") or {}).items():
            prows += [dict(o, series_id=sid, title=s["title"]) for o in s.get("observations", [])]
        _csv(d / "data" / "prices.csv", prows, ["series_id", "title", "month", "index", "preliminary"])
        paths.append(d / "index.html")
    return paths
