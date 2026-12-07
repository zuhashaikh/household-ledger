"""Look and feel: the ledger page's palette, type and components, rendered as HTML inside Streamlit."""
from __future__ import annotations

import re

from html import escape

from .logic import DEFAULT_SECTION, PAYER_LABEL, PEOPLE, SECTIONS, Ledger, month_label

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700&family=Public+Sans:wght@400;500;600;700&display=swap');
:root{
  --bg:#F3F5F2; --surface:#FFFFFF; --sunk:#E8ECE7; --line:#D5DBD3;
  --ink:#1C2320; --muted:#5D6862; --accent:#1F5E57;
  --zuha:#7B3FA0; --aneeq:#2560A8; --shared:#C4901A; --none:#9AA39E;
  --good:#2E7D4F; --warn:#B26A00; --bad:#B23A2E;
  --display:"Bricolage Grotesque",ui-sans-serif,system-ui,sans-serif;
  --body:"Public Sans",ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
}
html,body,[class*="css"],.stApp,.stMarkdown,button,input,select,textarea{font-family:var(--body)!important}
.stApp{background:var(--bg)}
[data-testid="stHeader"]{background:transparent}
.block-container{padding-top:2.2rem!important;max-width:1120px}
h1,h2,h3{font-family:var(--display)!important;letter-spacing:-.01em;color:var(--ink)}
[data-testid="stSidebar"]{background:var(--surface);border-right:1px solid var(--line)}
.lg-eyebrow{font-size:13px;letter-spacing:0;color:var(--muted);font-weight:600}
.lg-title{font-family:var(--display);font-size:26px;font-weight:700;color:var(--ink);margin:0 0 6px;line-height:1.15;letter-spacing:-.015em}
.lg-month{font-family:var(--display);font-size:44px;font-weight:700;color:var(--ink);line-height:1;letter-spacing:-.025em;margin:18px 0 14px}
.lg-h2{font-family:var(--display);font-size:19px;font-weight:700;color:var(--ink);margin:22px 0 8px}
.lg-muted{color:var(--muted)}
.lg-rules{margin:0;padding-left:18px;font-size:14px;line-height:1.5}.lg-rules li{margin:3px 0}
.lg-note{color:var(--muted);font-size:13px;margin:8px 0 0;max-width:72ch}
.num{font-variant-numeric:tabular-nums}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:1px}
.d-zuha{background:var(--zuha)}.d-aneeq{background:var(--aneeq)}.d-shared{background:var(--shared)}.d-none,.d-unset{background:var(--none)}

.lg-summary{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1px;background:var(--line);border:1px solid var(--line);border-radius:12px;overflow:hidden;margin:6px 0 4px}
.lg-summary>div{background:var(--surface);padding:16px 18px;display:flex;flex-direction:column;gap:4px;min-width:0}
.lg-summary .big{font-family:var(--display);font-size:28px;font-weight:700;color:var(--ink);line-height:1.1}
@media (max-width:640px){.lg-summary{grid-template-columns:1fr!important}}

.lg-scroll{overflow-x:auto;border:1px solid var(--line);border-radius:12px;background:var(--surface)}
.lg-table{border-collapse:collapse;width:100%;font-size:14px;color:var(--ink);margin:0!important;border:0!important}
.lg-table th,.lg-table td{border-left:0!important;border-right:0!important;border-top:0!important}
.lg-scroll{margin-bottom:2px}
.lg-table th{font-size:12.5px;letter-spacing:0;color:var(--muted);font-weight:600;text-align:left;padding:10px 12px;border-bottom:1px solid var(--line);white-space:nowrap;background:var(--surface)}
.lg-table td{padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:middle}
.lg-table tr:last-child td{border-bottom:0}
.lg-table .r{text-align:right}
.lg-table td.num,.lg-table td.r{white-space:nowrap}
details.how{margin:10px 0 0;max-width:72ch}
details.how summary{cursor:pointer;color:var(--accent);font-weight:600;font-size:14px}
details.how p{margin:6px 0 0}
.lg-table tr.grp td{background:var(--sunk);padding:7px 12px}
.lg-table tr.sub td{font-size:13px;padding-top:5px;padding-bottom:5px;color:var(--muted)}
.lg-table tr.sub td:first-child{padding-left:28px}
.lg-table tr.tot td{font-weight:700;border-top:1px solid var(--line)}
.lg-table .why{display:block;font-size:11px;color:var(--muted);margin-top:2px}
.lg-table .aside{display:block;font-size:11px;color:var(--shared);margin-top:2px;white-space:nowrap}

.bar{position:relative;height:10px;background:var(--sunk);border-radius:99px;min-width:110px;overflow:hidden}
.bar span{position:absolute;top:0;bottom:0}
.s-zuha{background:var(--zuha)}.s-aneeq{background:var(--aneeq)}.s-shared{background:var(--shared)}.s-none{background:var(--none)}
.bar.over{outline:1.5px solid var(--bad);outline-offset:1px}
.pill{font-size:12px;font-weight:600;padding:2px 9px;border-radius:99px;white-space:nowrap;border:1px solid currentColor;display:inline-block}
.pill.exp{color:var(--accent);border-style:dashed}.pill.ok{color:var(--good)}.pill.near{color:var(--warn)}.pill.over{color:var(--bad)}.pill.nobud{color:var(--muted)}

.lg-card{border:1px solid var(--line);border-radius:12px;background:var(--surface);padding:18px;margin:0 0 6px}
.lg-card h3{font-size:21px;margin:0 0 12px;padding:0!important}
.lg-stats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-bottom:14px}
.lg-stats .v{font-family:var(--display);font-size:22px;font-weight:700;color:var(--ink)}
.lg-cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
@media (max-width:820px){.lg-cols{grid-template-columns:1fr}}
.lg-two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:12px 0 4px}
@media (max-width:820px){.lg-two{grid-template-columns:1fr}}
.lg-two .lg-card{margin:0;display:flex;flex-direction:column;gap:8px}
.lg-two .hero{font-family:var(--display);font-size:34px;font-weight:700;color:var(--ink);line-height:1.05}
.lg-two .hero small{font-size:16px;color:var(--muted);font-weight:600}
.lg-two .bar{height:14px}
.lg-two .rowline{display:flex;justify-content:space-between;gap:10px;font-size:13px;color:var(--muted);border-top:1px solid var(--line);padding-top:6px}
.lg-two .rowline b{color:var(--ink);font-weight:600}
details.lc summary{cursor:pointer;list-style:none}
details.lc summary::-webkit-details-marker{display:none}
details.lc summary::before{content:"▸";display:inline-block;width:14px;color:var(--muted)}
details.lc[open] summary::before{content:"▾"}
details.lc .chs{margin-top:6px;border-top:1px solid var(--line);font-size:12.5px}
details.lc .ch{display:grid;grid-template-columns:42px 1fr auto;gap:8px;padding:4px 0;border-bottom:1px dashed var(--line)}
details.lc .ch .nm{min-width:0;overflow-wrap:anywhere}
.lg-group{display:flex;gap:12px;align-items:baseline;margin:16px 0 6px;font-size:15px;color:var(--ink)}
.lg-group .lg-muted{font-size:13px}
.lg-legend{display:flex;flex-wrap:wrap;gap:14px;font-size:13px;color:var(--muted);margin:2px 0 8px}

/* Streamlit widgets, nudged toward the same look */
.stButton>button,.stDownloadButton>button,.stFormSubmitButton>button{border-radius:8px;font-weight:600}
.stButton>button[kind="primary"],.stFormSubmitButton>button[kind="primary"]{background:var(--accent);border-color:var(--accent)}
[data-testid="stDataFrame"],[data-testid="stDataEditor"]{border:1px solid var(--line);border-radius:12px;overflow:hidden}
[data-testid="stExpander"] details{border-radius:12px;border-color:var(--line);background:var(--surface)}
div[data-testid="stSegmentedControl"] button{font-weight:600}

/* Top navigation: one pill track; the three pages and the Manage menu look the same */
.st-key-nav{background:var(--sunk);padding:4px!important;border-radius:999px;width:fit-content!important;max-width:100%;gap:2px!important;flex-wrap:wrap}
.st-key-nav .stButton>button,.st-key-nav .stButton>button[kind="primary"]{border:0!important;background:transparent!important;color:var(--muted)!important;
  border-radius:999px!important;min-height:36px!important;height:36px;padding:0 18px!important;font-weight:600;font-size:14.5px;box-shadow:none!important}
.st-key-nav .stButton>button:hover{color:var(--ink)!important;background:rgba(255,255,255,.55)!important}
.st-key-nav .stButton>button[kind="primary"]{background:var(--surface)!important;color:var(--ink)!important;box-shadow:0 1px 2px rgba(28,35,32,.14)!important}
.st-key-nav .stButton>button:focus-visible{outline:2px solid var(--accent)!important;outline-offset:1px}
.st-key-nav [data-testid="stSelectbox"]{width:auto!important}
.st-key-nav [data-testid="stSelectbox"] div{border-color:transparent!important;outline:none}
.st-key-nav [data-baseweb="select"]>div,.st-key-nav [data-testid="stSelectbox"]>div>div{background:transparent!important;border:0!important;border-radius:999px!important;min-height:36px;
  font-weight:600;font-size:14.5px;color:var(--muted);box-shadow:none!important;padding-left:8px;cursor:pointer}
.st-key-nav [data-baseweb="select"]>div:hover,.st-key-nav [data-testid="stSelectbox"]>div>div:hover{background:rgba(255,255,255,.55)!important;color:var(--ink)}
.st-key-nav input::placeholder,.st-key-nav [data-baseweb="select"] [class*="placeholder"]{color:var(--muted)!important;opacity:1}
.st-key-nav.mg-on [data-baseweb="select"]>div{background:var(--surface)!important;color:var(--ink);box-shadow:0 1px 2px rgba(28,35,32,.14)!important}
@media (max-width:640px){.st-key-nav{border-radius:14px}.lg-month{font-size:34px}}
</style>
"""


def m(x: float, cents: bool = False) -> str:
    s = f"${abs(x):,.2f}" if cents else f"${abs(x):,.0f}"
    return ("−" if x < -0.004 else "") + s


def e(s) -> str:
    return escape(str(s if s is not None else ""))


def header(person: str, title: str = "Gherbaar - Zuha & Aneeq", sync: tuple[str, bool] | None = None) -> str:
    sync_html = (f'<span style="color:var(--{"muted" if sync[1] else "bad"})">{"" if sync[1] else "⚠ "}{e(sync[0])}</span>' if sync else "")
    return (f'<div class="lg-title">{e(title)}</div>'
            '<div class="lg-legend" style="margin:0 0 4px"><span><span class="dot d-zuha"></span>Zuha</span>'
            '<span><span class="dot d-aneeq"></span>Aneeq</span><span><span class="dot d-shared"></span>Shared</span>'
            f'{sync_html}</div>')


def top3(L: Ledger, mo: str) -> str:
    """The three numbers at the top of This month: household spent, income, and where Aneeq and Zuha stand."""
    res = L.compute(mo)
    owed, change = L.owed_through(mo)
    mon = e(month_label(mo).split()[0])
    st_ = res["settle"]
    passed = st_.get("income_to_zuha", 0.0)
    sent = {"zuha": st_["zuha_to_aneeq"], "aneeq": st_["aneeq_to_zuha"] - passed}
    joint = res["paid"].get("shared", 0.0) / 2
    paid = {w: res["paid"][w] + joint for w in ("zuha", "aneeq")}
    carried = {"zuha": max(0.0, paid["zuha"] - sent["aneeq"] + sent["zuha"]), "aneeq": max(0.0, paid["aneeq"] - sent["zuha"] + sent["aneeq"])}
    tot = carried["zuha"] + carried["aneeq"]
    zp = carried["zuha"] / tot if tot else 0
    hh = sum(res["paid"].values())
    small = lambda x: f'<span class="lg-muted num" style="font-size:13px">{x}</span>'
    spent = (f'<div><span class="lg-eyebrow">Household spent in {mon}</span><span class="big num">{m(hh)}</span>'
             + (f'<div class="bar" style="margin-top:6px"><span class="s-zuha" style="left:0;width:{zp * 100:.1f}%"></span>'
                f'<span class="s-aneeq" style="left:{zp * 100:.1f}%;width:{(1 - zp) * 100:.1f}%"></span></div>'
                + small(f'<span class="dot d-zuha"></span>Zuha carried {m(carried["zuha"])} · <span class="dot d-aneeq"></span>Aneeq {m(carried["aneeq"])}, after transfers')
                if tot else "") + '</div>')
    inc = L.income(mo)
    if inc["found"]:
        by = " · ".join(f'<span class="dot d-{w}"></span>{PEOPLE[w]} {m(inc["by"][w])}' for w in ("zuha", "aneeq") if abs(inc["by"][w]) >= .5)
        left = inc["left"]
        income = (f'<div><span class="lg-eyebrow">Income in {mon}</span><span class="big num">{m(inc["total"])}</span>'
                  + small(by) + f'<span class="num" style="display:block;margin-top:6px;font-size:14px;color:var(--{"good" if left >= 0 else "bad"})">'
                  f'<b>{m(abs(left))}</b> {"left after spending" if left >= 0 else "more spent than came in"}</span></div>')
    else:
        income = (f'<div><span class="lg-eyebrow">Income in {mon}</span><span class="big num lg-muted">–</span>'
                  + small("No paycheck found yet. If one came in, tick it on the Income tab.") + '</div>')
    if owed > -1:
        owes = f'<div><span class="lg-eyebrow">Aneeq owes Zuha</span><span class="big num" style="color:var(--zuha)">{m(owed if owed >= 1 else 0)}</span>'
    else:
        owes = f'<div><span class="lg-eyebrow">Aneeq&#39;s credit</span><span class="big num" style="color:var(--aneeq)">{m(-owed)}</span>'
    owes += small(("counts toward his next dues · " if owed <= -1 else "") + f'through {mon}'
                  + (f' · {"+" if change > 0 else "−"}{m(abs(change))} this month' if abs(change) >= 1 else "") + ' · details on Settle up') + '</div>'
    return f'<div class="lg-summary" style="grid-template-columns:repeat(3,minmax(0,1fr))">{spent}{income}{owes}</div>'


def summary(L: Ledger, mo: str) -> str:
    res = L.compute(mo)
    owed, change = L.owed_through(mo)
    sr = next((r for r in L.settle_rows() if r["month"] == mo), None)
    ahead_txt = ""
    pay = {"zuha": 0.0, "aneeq": 0.0}
    for t in L.deduction_txns(mo) if L.month_txns(mo, with_deductions=False) else []:
        pay[t["payer"]] = pay.get(t["payer"], 0) + t["spend"]

    st_ = res["settle"]
    income = st_.get("income_to_zuha", 0.0)   # money from Aneeq marked as Zuha's income (e.g. a tax refund)
    # money each sent the other this month; income passed on doesn't count as Aneeq carrying household spending
    sent = {"zuha": st_["zuha_to_aneeq"], "aneeq": st_["aneeq_to_zuha"] - income}
    joint = res["paid"].get("shared", 0.0) / 2
    paid = {w: res["paid"][w] + joint for w in ("zuha", "aneeq")}
    carried = {"zuha": paid["zuha"] - sent["aneeq"] + sent["zuha"], "aneeq": paid["aneeq"] - sent["zuha"] + sent["aneeq"]}
    other = {"zuha": "aneeq", "aneeq": "zuha"}
    exp_amt = sum(abs(t["spend"]) for t in L.transfers(mo) if t.get("expected"))

    def cell(who, name, bank):
        bits = [f'Paid {m(paid[who])} from {bank}' + (f' and pay' if pay[who] else "")]
        if sent[who] >= .5:
            bits.append(f'+ {m(sent[who])} sent to {PEOPLE[other[who]]}' + (" (expected)" if who == "aneeq" and exp_amt >= .5 else ""))
        if sent[other[who]] >= .5:
            bits.append(f'− {m(sent[other[who]])} from {PEOPLE[other[who]]}' + (" (expected)" if other[who] == "aneeq" and exp_amt >= .5 else ""))
        if who == "zuha" and income >= .5:
            bits.append(f'(plus {m(income)} of her tax refund passed on by Aneeq, not counted here)')
        return (f'<div><span class="lg-eyebrow" title="What {name} paid, after money sent between you"><span class="dot d-{who}"></span>{name} carried, after transfers</span>'
                f'<span class="big num">{m(carried[who])}</span><span class="lg-muted num" style="font-size:13px">{" ".join(bits)}</span></div>')
    hh = sum(res["paid"].values())
    tot = max(carried["zuha"], 0) + max(carried["aneeq"], 0)
    zp = (max(carried["zuha"], 0) / tot) if tot else 0
    weight = (f'<div class="bar" style="margin-top:6px"><span class="s-zuha" style="left:0;width:{zp * 100:.1f}%"></span>'
              f'<span class="s-aneeq" style="left:{zp * 100:.1f}%;width:{(1 - zp) * 100:.1f}%"></span></div>'
              f'<span class="lg-muted num" style="font-size:13px">Zuha {zp * 100:.0f}%, Aneeq {(1 - zp) * 100:.0f}% of the weight</span>') if tot else ""
    unset = res["paid"].get("unset", 0.0)
    hh_cell = (f'<div><span class="lg-eyebrow">Household spent in {e(month_label(mo).split()[0])}</span><span class="big num">{m(hh)}</span>'
               + weight + (f'<span class="lg-muted" style="font-size:13px">{m(unset)} from an account with no owner set</span>' if abs(unset) >= .5 else "")
               + '</div>')
    return ('<div class="lg-summary" style="grid-template-columns:repeat(4,minmax(0,1fr))">' + hh_cell + cell("zuha", "Zuha", "Chase") + cell("aneeq", "Aneeq", "Wells Fargo")
            + (f'<div><span class="lg-eyebrow">Aneeq owes Zuha</span><span class="big num" style="color:var(--zuha)">{m(owed if owed >= 1 else 0)}</span>'
               if owed > -1 else
               f'<div><span class="lg-eyebrow">Aneeq&#39;s credit</span><span class="big num" style="color:var(--aneeq)">{m(-owed)}</span>')
            + f'<span class="lg-muted num" style="font-size:13px">{"counts toward his next dues · " if owed <= -1 else ""}through {e(month_label(mo).split()[0])}'
            + (f' · {"+" if change > 0 else "−"}{m(abs(change))} this month' if abs(change) >= 1 else "") + ahead_txt + '</span></div>'
            '</div>')


def _state(spent: float, budget: float | None) -> str:
    if budget is None:
        return ""
    if budget < 0:
        return f'<span class="pill over">{m(spent - budget)} short</span>'
    if not budget:
        return '<span class="pill over">no budget</span>' if spent >= .5 else ""
    if spent > budget + .5:
        return f'<span class="pill over">{m(spent - budget)} over</span>'
    if spent > budget * .85:
        return f'<span class="pill near">{m(budget - spent)} left</span>'
    return f'<span class="pill ok">{m(budget - spent)} left</span>'


def sections(L: Ledger, mo: str) -> str:
    sm = L.section_matrix(mo)
    rows = sm["rows"]
    zero = dict(zuha=0.0, aneeq=0.0, shared=0.0, unset=0.0)
    cols = ["zuha", "aneeq"] + [k for k in ("shared", "unset") if any(abs(r.get(k, 0)) >= .5 for r in rows.values())]
    out = []
    # Extras is a running fund: what's available this month is the fund balance carried in plus this month's budget.
    budgets = dict(sm["budget"])
    x2_why = ""
    fr = next((r for r in L.fund(through=mo)["rows"] if r["month"] == mo), None)
    if fr:
        carried = fr["balance"] - fr["net"]
        added = fr["x2"] + fr["leftover"] + fr["topups"]
        budgets[DEFAULT_SECTION] = carried + added
        if abs(carried) >= .5:
            x2_why = f'{m(added)} this month {"+" if carried >= 0 else "−"} {m(abs(carried))} {"saved" if carried >= 0 else "already spent"} from earlier months'

    def line(label, r, budget=None, cls="", why=""):
        r = r or zero
        tot = sum(r.get(k, 0) for k in cols)
        cells = "".join(f'<td class="r num" style="color:var(--{"muted" if k == "unset" else k})">{m(r.get(k, 0)) if abs(r.get(k, 0)) >= .5 else "–"}</td>' for k in cols)
        bud = "" if budget is None else ((m(budget) if budget else "–") + (f'<span class="why">{why}</span>' if why else ""))
        name = e(label) if cls else f"<b>{e(label)}</b>"
        out.append(f'<tr class="{cls}"><td>{name}</td>{cells}<td class="r num"><b>{m(tot)}</b></td><td class="r num">{bud}</td><td>{_state(tot, budget)}</td></tr>')

    for k, label in SECTIONS:
        reg, big = rows.get(k, zero), rows.get("big:" + k)
        both = {c: reg.get(c, 0) + (big or {}).get(c, 0) for c in zero}
        line(label, both, budgets.get(k, 0), why=x2_why if k == DEFAULT_SECTION else "")
        if big:
            line("regular spending", reg, cls="sub")
            for p in L.projects:
                if (p.get("section") or DEFAULT_SECTION) == k and rows.get("proj:" + p["id"]):
                    line(p["name"], rows["proj:" + p["id"]], cls="sub")
    if rows.get("other"):
        line("Not in the budget", rows["other"])
    allr = {c: sum(r.get(c, 0) for key, r in rows.items() if not key.startswith("proj:")) for c in zero}
    tot = sum(allr[c] for c in cols)
    btot = sum(budgets.get(k, 0) for k, _ in SECTIONS)
    out.append(f'<tr class="tot"><td>Total</td>{"".join(f"<td class=r>{m(allr[c])}</td>" for c in cols)}<td class="r num">{m(tot)}</td><td class="r num">{m(btot) if btot else "–"}</td><td></td></tr>')
    head = "".join(f'<th class="r">{e(PAYER_LABEL[k])}</th>' for k in cols)
    note = ('Big expenses count under Extras in the month they&#39;re charged. Extras works as a running fund: '
            'what isn&#39;t spent carries forward, and leftover Regulars money is added once a month is closed. '
            'So the Extras budget shown here is what&#39;s really available this month: this month&#39;s Extras budget plus the fund '
            'balance from earlier months (less, if earlier months already spent into it).')
    return (f'<div class="lg-h2">By section and account, {e(month_label(mo))}</div>'
            f'<div class="lg-scroll"><table class="lg-table"><thead><tr><th>Section</th>{head}<th class="r">Total</th><th class="r">Budget</th><th></th></tr></thead>'
            f'<tbody>{"".join(out)}</tbody></table></div><p class="lg-note">{note}</p>')


def line_charges(L: Ledger, mo: str) -> dict[str, list[dict]]:
    """The charges counted on each budget line in a month (as they count: split, spread over months, refunds netted)."""
    out: dict[str, list[dict]] = {}
    for t in L.month_txns(mo):
        if L.contrib_of(t) or L.proj_of(t):
            continue
        c = L.cat_of(t)
        if L.is_excluded(c):
            continue
        out.setdefault(c, []).append(t)
    for v in out.values():
        v.sort(key=lambda t: (t.get("paid_on") or t.get("date") or ""), reverse=True)
    return out


def _charge_list(L: Ledger, ts: list[dict], raw: dict[str, dict]) -> str:
    bank = {"zuha": "Chase", "aneeq": "Wells Fargo", "shared": "Joint"}
    items = []
    for t in ts:
        notes = []
        src = raw.get(t.get("split_of") or t.get("catchup_of") or "")
        if t.get("split_of") and src:
            notes.append(f'part of {m(src["spend"], True)}')
        if t.get("catchup_of") and t.get("paid_on") and str(t["paid_on"])[:7] != t.get("month"):
            notes.append(f'paid {e(str(t["paid_on"]))}')
        if t.get("synthetic"):
            notes.append("taken from pay")
        if t["spend"] < 0:
            notes.append("refund")
        pay = L.payer_of(t)
        who = L.resolve(t)[0]
        acct = bank.get(pay or "", "account not set") if not t.get("synthetic") else "pay"
        items.append(f'<div class="ch"><span class="num lg-muted">{e(str(t.get("paid_on") or t.get("date") or "")[5:])}</span>'
                     f'<span class="nm">{e(t.get("desc", ""))}<span class="lg-muted"> · <span class="dot d-{pay or "none"}"></span>{acct}'
                     f'{" · counts toward " + PEOPLE[who] if who and who != L.rules["category"].get(L.cat_of(t)) else ""}'
                     f'{" · " + ", ".join(notes) if notes else ""}</span></span>'
                     f'<span class="num">{m(t["spend"], True)}</span></div>')
    return "".join(items)


def budget(L: Ledger, mo: str) -> str:
    """Line by line: what the household spent against each line's budget, and which account it was paid from.
    The line's owner is shown under its name; when the other person paid for it, that's called out."""
    rows = L.budget_rows(mo)
    charges = line_charges(L, mo)
    raw = {t["id"]: t for t in L.txns}
    out, last = [], None
    by_group: dict[str, list] = {}
    for r in rows:
        by_group.setdefault(r["section"], []).append(r)
    bank = {"zuha": "Chase", "aneeq": "Wells Fargo", "shared": "Shared", "unset": "Not set"}
    for r in rows:
        g = r["section"]
        if g != last:
            last = g
            gs = sum(x["all"] for x in by_group[g])
            gb = sum(x["available"] for x in by_group[g]) if g != DEFAULT_SECTION else 0
            label = dict(SECTIONS).get(g, g)
            out.append(f'<tr class="grp"><td colspan="5"><span class="lg-eyebrow">{e(label)}</span> <span class="lg-muted num" style="font-size:13px;margin-left:8px">{m(gs)} spent{(" of " + m(gb)) if gb else ""}</span></td></tr>')
        b = r["available"] if g != DEFAULT_SECTION else 0.0
        paid = r["paid"]
        scale = max(b, r["all"], 1)
        x, segs = 0.0, ""
        for k in ("zuha", "aneeq", "shared", "unset"):
            w = max(0.0, paid.get(k, 0)) / scale * 100
            segs += f'<span class="s-{"none" if k == "unset" else k}" style="left:{x:.2f}%;width:{w:.2f}%"></span>'
            x += w
        if b and r["all"] > b:
            segs += f'<span style="left:{b/scale*100:.2f}%;width:2px;background:var(--ink)"></span>'
        owner = r["owner"]
        own = (f'<span class="why"><span class="dot d-{owner}"></span>{"Shared 50:50" if owner == "shared" else PEOPLE[owner] + "&#39;s line"}</span>'
               if owner else '<span class="why">no owner yet</span>')
        payers = " ".join(f'<span class="num" style="white-space:nowrap;margin-right:8px"><span class="dot d-{"none" if k == "unset" else k}"></span>{bank[k]} {m(paid[k])}</span>'
                          for k in ("zuha", "aneeq", "shared", "unset") if abs(paid.get(k, 0)) >= .5)
        late: dict[str, float] = {}
        for t in L.month_txns(mo):
            if t.get("catchup_of") and t.get("moved_from") and t["moved_from"] != mo and L.cat_of(t) == r["cat"]:
                late[t["moved_from"]] = late.get(t["moved_from"], 0.0) + t["spend"]
        cross = "".join(f'<span class="why">{m(v)} of it paid in {e(month_label(k).split()[0])}</span>' for k, v in sorted(late.items()) if v >= .5)
        if owner in ("zuha", "aneeq"):
            other = "aneeq" if owner == "zuha" else "zuha"
            amt = paid.get(other, 0) + paid.get("shared", 0) / 2
            if amt >= .5:
                cross += (f'<span class="why" style="color:var(--{other})"><b>{PEOPLE[other]} paid {m(amt)}</b> of {PEOPLE[owner]}&#39;s line</span>')
        if g == DEFAULT_SECTION:
            st = ""
        elif not b and not r["all"]:
            st = '<span class="pill nobud">No budget</span>'
        elif not b:
            st = '<span class="pill over">no budget</span>'
        else:
            st = _state(r["all"], b)
        ch = charges.get(r["cat"], [])
        name = (f'<details class="lc"><summary><b>{e(r["cat"])}</b> <span class="lg-muted" style="font-size:12px">· {len(ch)} charge{"s" if len(ch) != 1 else ""}</span>{own}</summary>'
                f'<div class="chs">{_charge_list(L, ch, raw)}</div></details>' if ch else f'<b>{e(r["cat"])}</b>{own}')
        out.append(f'<tr><td style="min-width:260px">{name}</td><td class="r num">{m(r["planned"]) if r["planned"] and g != DEFAULT_SECTION else "–"}</td>'
                   f'<td class="r num"><b>{m(r["all"])}</b></td>'
                   + (f'<td style="min-width:220px"><div class="bar {"over" if b and r["all"] > b else ""}">{segs}</div>'
                      f'<div style="margin-top:4px;font-size:13px">{payers}</div>{cross}</td>' if payers else '<td></td>')
                   + f'<td>{st}</td></tr>')
    legend = ('<div class="lg-legend"><span>Paid from:</span><span><span class="dot d-zuha"></span>Zuha (Chase)</span>'
              '<span><span class="dot d-aneeq"></span>Aneeq (Wells Fargo)</span><span><span class="dot d-none"></span>Account not set</span></div>')
    return (f'<div class="lg-h2">Budget vs. spent by line, {e(month_label(mo))}</div>{legend}'
            '<p class="lg-note" style="margin:0 0 8px">Spent is what the household spent on the line. The bar shows which account paid. '
            'Under each line: whose line it is, and when the other person paid for it (Settle up trues that up). Click a line to see its charges.</p>'
            '<div class="lg-scroll"><table class="lg-table"><thead><tr><th>Line</th><th class="r">Budget</th><th class="r">Spent</th>'
            '<th>Paid from</th><th>Status</th></tr></thead>'
            f'<tbody>{"".join(out) or "<tr><td colspan=5 class=lg-muted>No budget or spending this month.</td></tr>"}</tbody></table></div>')


def big_card(L: Ledger, p: dict) -> str:
    s = L.proj_stats(p)
    names = {"zuha": "Zuha", "aneeq": "Aneeq", "shared": "50:50"}
    item_rows = []
    for i in p.get("items") or []:
        who = (f'<span class="dot d-{i["who"]}"></span>{names[i["who"]]}' if i.get("who") else '<span class="lg-muted">project split</span>')
        est = m(float(i.get("est") or 0)) if i.get("est") else "–"
        sp = s["by_item"].get(i["name"], 0)
        item_rows.append(f'<tr><td>{e(i["name"])}</td><td>{who}</td><td class="r num">{est}</td><td class="r num">{m(sp, True) if sp else "–"}</td></tr>')
    items = "".join(item_rows)
    if abs(s["unmatched"]) >= .5:
        items += f'<tr class="sub"><td>Not matched to an item</td><td></td><td></td><td class="r num">{m(s["unmatched"], True)}</td></tr>'
    z = s["z_pct"]
    split_txt = "50:50" if abs(z - .5) < 1e-9 else ("All Zuha" if z >= .999 else "All Aneeq" if z <= .001 else f"{z*100:.0f}% Zuha / {100 - z*100:.0f}% Aneeq")
    owners = sorted({i["who"] for i in p.get("items") or [] if i.get("who")})
    fhead = f'Split {split_txt} · paid from the big-ticket fund' + (" · some items belong to one person" if owners else "")
    ps = L.proj_settle(p)
    an = (f'<p class="lg-note" style="margin:8px 0 0"><span class="dot d-aneeq"></span><b>Aneeq&#39;s share of charges so far: {m(ps["share"])}</b>'
          f' · paid on his own cards {m(ps["direct"])}.</p>') if abs(ps["share"]) >= 1 else ""
    charges = "".join(f'<tr><td class="num lg-muted" style="white-space:nowrap">{e(t["date"])}</td><td><b>{e(t["desc"])}</b><span class="why">{e(t.get("account",""))} · {e(PAYER_LABEL.get(L.payer_of(t) or "unset"))}{(" · " + e(t["proj_item"])) if t.get("proj_item") else ""}</span></td><td class="r num">{m(t["spend"], True)}</td></tr>' for t in s["txns"])
    charges_html = (f'<div class="lg-eyebrow" style="margin:14px 0 6px">Charges</div><div class="lg-scroll"><table class="lg-table"><tbody>{charges}</tbody></table></div>'
                    if charges else f'<p class="lg-note">No charges yet. On This month, choose “★ {e(p["name"])}” as a charge&#39;s line.</p>')
    return (f'<div class="lg-card"><h3>{e(p["name"])}</h3>'
            f'<div class="lg-stats"><div><span class="lg-eyebrow">Estimated</span><div class="v num">{m(s["est"])}</div></div>'
            f'<div><span class="lg-eyebrow">Spent so far (in statements)</span><div class="v num">{m(s["spent"])}</div><span class="lg-muted" style="font-size:13px">{len(s["txns"])} transaction{"s" if len(s["txns"]) != 1 else ""}</span></div></div>'
            '<div class="lg-cols">'
            f'<div><div class="lg-eyebrow" style="margin-bottom:6px">Items</div><div class="lg-scroll"><table class="lg-table"><thead><tr><th>Item</th><th>Whose</th><th class="r">Estimated</th><th class="r">Spent so far</th></tr></thead><tbody>{items or "<tr><td colspan=4 class=lg-muted>No items yet.</td></tr>"}</tbody></table></div></div>'
            f'<div><div class="lg-eyebrow" style="margin-bottom:6px">How it&#39;s paid for</div><p class="lg-note" style="margin:0">{fhead}. '
            'Each charge comes out of the big-ticket fund. In the settle-up, Aneeq covers his share of charges Zuha paid after Regulars; '
            'if he sends more, it counts as him paying more of Extras, before any credit.</p>' + an + '</div>'
            f'</div>{charges_html}</div>')


def settle(L: Ledger, mo: str | None = None, parts: bool = False):
    """Settle up. With parts=True, returns (top: total, this month's dues and the loan; rest: month by month)."""
    rows = L.settle_rows()
    if not rows:
        empty = '<p class="lg-note">Add a statement to see what&#39;s owed.</p>'
        return (empty + loan_html(L, L.loan()), "") if parts else empty
    run = rows[-1]["running"]
    ahead_html = ""
    if run >= 1:
        verdict, col = f"Aneeq owes Zuha {m(run)}", "zuha"
    elif run <= -1:
        verdict, col = f"Aneeq has {m(-run)} credit toward his next dues", "aneeq"
    else:
        verdict, col = "All settled", "good"
    bal = lambda x: (f'<b style="color:var(--zuha)">owes {m(x)}</b>' if x >= 1 else
                     f'<b style="color:var(--aneeq)">credit {m(-x)}</b>' if x <= -1 else '<b class="lg-muted">settled</b>')
    body_rows = []
    for r in reversed(rows):
        skipped = f'<span class="why">{m(r["skipped"])} not assigned</span>' if r["skipped"] >= 1 else ""
        you = ("+" + m(r["you_sent"])) if r["you_sent"] >= .5 else "–"
        he = ("−" + m(r["he_sent"])) if r["he_sent"] >= .5 else "–"
        absorbed = f'<span style="color:var(--aneeq)">{m(r["support_credit"])}</span>' if r["support_credit"] >= 1 else "–"
        pct = f'{m(r["x2_his"])} of {m(r["x2_total"])}' if r["x2_total"] >= 1 else "–"
        body_rows.append(f'<tr><td><b>{e(month_label(r["month"]))}</b>{skipped}</td><td class="r num">{bal(r["start"])}</td>'
                         f'<td class="r num">{m(r["gross"])}</td><td class="r num">{you}</td><td class="r num">{absorbed}</td>'
                         f'<td class="r num"><b>{m(r["due"])}</b></td><td class="r num">{he}</td><td class="r num">{pct}</td><td class="r num">{bal(r["running"])}</td></tr>')
    body = "".join(body_rows)

    # One plain line per month: what he owed, what he sent, where it ended.
    simple = []
    for r in reversed(rows):
        tx = L.transfers(r["month"])
        exp = sum(abs(t["spend"]) for t in tx if t.get("expected") and t["dir"] == "aneeq")
        share_note = []
        if r["you_sent"] >= .5:
            share_note.append(f'incl. {m(r["you_sent"])} Zuha sent him')
        if r["support_credit"] >= 1:
            share_note.append(f'{m(r["support_credit"])} he paid toward Zuha&#39;s side beyond his dues, carried as credit')
        extra = r.get("x2_extra", 0) + r.get("x2_to_deficit", 0)
        sent_note = (f'<span class="why"><span class="pill exp">expected</span> {m(exp)} not in the bank feed yet</span>' if exp >= .5 else "") + \
                    (f'<span class="why">{m(extra)} went to more than his half of Extras</span>' if extra >= .5 else "")
        simple.append(f'<tr><td><b>{e(month_label(r["month"]))}</b></td><td class="r num">{bal(r["start"])}</td>'
                      f'<td class="r num">{m(r["due"])}' + (f'<span class="why">{", ".join(share_note)}</span>' if share_note else "") + '</td>'
                      f'<td class="r num">{m(r["he_sent"]) if r["he_sent"] >= .5 else "–"}{sent_note}</td>'
                      f'<td class="r num">{bal(r["running"])}</td></tr>')
    simple_html = ('<div class="lg-scroll" style="margin-top:12px"><table class="lg-table"><thead><tr><th>Month</th>'
                   '<th class="r">From last month</th><th class="r">His share this month</th><th class="r">He sent</th>'
                   f'<th class="r">End of month</th></tr></thead><tbody>{"".join(simple)}</tbody></table></div>'
                   '<p class="lg-note">His share = his lines, his half of Extras and big expenses that Zuha paid, and money Zuha sent him. '
                   'End of month = from last month + his share − what he sent − what he paid toward Zuha&#39;s side (leaving out any part of '
                   'what he sent that paid more than his half of Extras).</p>')
    how = ('<details class="how"><summary>How this is worked out</summary><ol class="lg-rules" style="margin-top:6px">'
           '<li><b>His share each month</b>: Aneeq&#39;s lines, his half of Extras and big expenses that Zuha paid, plus money Zuha sent him.</li>'
           '<li><b>Zuha&#39;s side</b> is her half of shared lines plus the lines on her name. Some of those are really Aneeq&#39;s '
           'responsibility that Zuha has taken on to support him. When he pays any of them himself, that comes off his dues: first this '
           'month&#39;s, then anything owed from earlier months. Whatever is left is carried as <b>credit toward next month&#39;s dues</b>. '
           'Zuha never owes him money; it only ever becomes credit.</li>'
           '<li><b>Money he sends</b> pays, in order: anything owed from earlier months → Regulars → his half of Extras and big expenses → '
           'other charges → money Zuha sent him.</li>'
           '<li>Anything beyond that pays more of that month&#39;s Extras, then Extras Zuha paid in earlier months while the big-ticket fund is short.</li>'
           '<li>Whatever is left is credit toward next month.</li>'
           '<li>Money marked Zuha&#39;s tax refund or Not between us, and the amounts listed on the Rules tab, never count here.</li></ol></details>')
    detail = ('<details class="how" style="max-width:none"><summary>Show the full math for every month</summary>'
              '<div class="lg-scroll" style="margin-top:8px"><table class="lg-table"><thead><tr><th>Month</th><th class="r">Start of month</th>'
              '<th class="r">His share Zuha paid</th><th class="r">Zuha sent him</th><th class="r">Support he paid beyond his dues → credit</th><th class="r">Due this month</th>'
              '<th class="r">He sent</th><th class="r">Extras he covered</th><th class="r">End of month</th></tr></thead>'
              f'<tbody>{body}</tbody></table></div></details>')
    ln = L.loan()
    owed = max(0.0, run) + max(0.0, ln["balance"])
    total = (f"Aneeq owes Zuha {m(owed)} in total" if owed >= 1 else "Aneeq owes Zuha nothing right now")
    dues_txt = (f'owes {m(run)}' if run >= 1 else f'{m(-run)} credit toward his next dues' if run <= -1 else 'all settled')
    loan_txt = (f'{m(ln["balance"])} left' if ln["balance"] >= 1 else "nothing owed" if ln["rows"] else "none")
    loan_sub = (f'lent {m(ln["lent"])} · paid back {m(ln["repaid"])}' if ln["rows"] else
                'Set a transfer to Loan under Money between you to track it here')
    head = ('<div class="lg-summary" style="grid-template-columns:2fr 1fr 1fr"><div><span class="lg-eyebrow">Settle-up</span>'
            f'<span class="big num" style="color:var(--{"zuha" if owed >= 1 else "good"})">{total}</span>'
            '<span class="lg-muted" style="font-size:13px">monthly dues + loan, kept apart below</span></div>'
            f'<div><span class="lg-eyebrow">Monthly dues</span><span class="big num" style="color:var(--{col})">{m(abs(run)) if abs(run) >= 1 else m(0)}</span>'
            f'<span class="lg-muted" style="font-size:13px">{dues_txt}</span></div>'
            f'<div><span class="lg-eyebrow">Loan</span><span class="big num">{m(max(0.0, ln["balance"]))}</span>'
            f'<span class="lg-muted" style="font-size:13px">{loan_txt} · {loan_sub}</span></div></div>')
    top = head + dues_math(L, rows, mo) + loan_html(L, ln)
    rest = '<div class="lg-h2">Monthly dues, month by month</div>' + how + simple_html + detail + settle_breakdown(L, rows, mo)
    return (top, rest) if parts else top + rest


def dues_math(L: Ledger, rows: list, mo: str | None) -> str:
    """One month's dues as plain arithmetic: every line and big expense where one of you paid the other's share,
    then money sent each way, then the carry-over, ending at the balance Settle up shows."""
    r = next((x for x in rows if x["month"] == mo), rows[-1] if rows else None)
    if not r:
        return ""
    s = L.compute(r["month"])["settle"]
    mon = month_label(r["month"])
    groups: dict[str, dict] = {}
    for it in s["items"]:
        g = groups.setdefault(it["label"], {"plus": 0.0, "minus": 0.0, "n": 0, "items": []})
        g["plus" if it["delta"] > 0 else "minus"] += it["delta"]
        g["n"] += 1
        g["items"].append(it)
    sign = lambda x: ("+" if x >= 0 else "−") + m(abs(x), True)
    trs = []
    for label, g in sorted(groups.items(), key=lambda kv: -abs(kv[1]["plus"] + kv[1]["minus"])):
        net = g["plus"] + g["minus"]
        if abs(net) < .005 and not g["n"]:
            continue
        charges = "".join(f'<div class="why">{e(it["t"]["date"])} · {e(it["t"]["desc"][:48])} · {m(it["t"]["spend"], True)} · {e(it["how"])} → {sign(it["delta"])}</div>'
                          for it in sorted(g["items"], key=lambda it: it["t"]["date"]))
        trs.append(f'<tr><td><details><summary><b>{e(label)}</b> <span class="lg-muted">{g["n"]} charge{"s" if g["n"] != 1 else ""}</span></summary>{charges}</details></td>'
                   f'<td class="r num">{m(g["plus"], True) if g["plus"] >= .005 else "–"}</td>'
                   f'<td class="r num">{m(-g["minus"], True) if g["minus"] <= -.005 else "–"}</td>'
                   f'<td class="r num"><b>{sign(net)}</b></td></tr>')
    spend_net = sum(it["delta"] for it in s["items"])
    lines = [("His share of what Zuha paid, less what he paid toward Zuha&#39;s side", spend_net, "the lines above")]
    if s["zuha_to_aneeq"] >= .005:
        lines.append(("Money Zuha sent him", s["zuha_to_aneeq"], "counts as owed back"))
    if s["aneeq_to_zuha"] >= .005:
        lines.append(("Money Aneeq sent Zuha", -s["aneeq_to_zuha"], "pays his dues"))
    lines.append(("From last month", r["start"], "owed" if r["start"] >= 0 else "credit he had"))
    extra = r["x2_extra"] + r["x2_to_deficit"]
    if extra >= .005:
        lines.append(("Money he sent that went to more than his half of Extras", extra,
                      "paid toward Extras and big expenses (or the fund&#39;s shortfall), so it isn&#39;t credit"))
    other = r["running"] - sum(v for _, v, _ in lines)
    if abs(other) >= .5:
        lines.append(("Other adjustment", other, "see Show the full math for every month"))
    calc = "".join(f'<tr><td><b>{lab}</b><span class="why">{why}</span></td><td class="r num">{sign(v)}</td></tr>' for lab, v, why in lines)
    end = (f'<b style="color:var(--zuha)">Aneeq owes {m(r["running"], True)}</b>' if r["running"] >= .5 else
           f'<b style="color:var(--aneeq)">Aneeq has {m(-r["running"], True)} credit</b>' if r["running"] <= -.5 else '<b class="good-t">Settled</b>')
    skipped = (f'<p class="lg-note">{m(s["skipped"])} of charges this month have no person or no payer yet, so they don&#39;t count here. '
               'Fix them on This month.</p>') if s["skipped"] >= 1 else ""
    table = (f'<div class="lg-scroll"><table class="lg-table"><thead><tr><th>Line or big expense</th><th class="r">Zuha paid his share</th>'
             f'<th class="r">Aneeq paid toward Zuha&#39;s side</th><th class="r">Adds to his dues</th></tr></thead><tbody>'
             + ("".join(trs) or '<tr><td colspan=4 class=lg-muted>Neither of you paid the other&#39;s share of anything this month.</td></tr>')
             + '</tbody></table></div>')
    sup = (f'<p class="lg-note">That includes {m(r["support_credit"], True)} Aneeq paid toward Zuha&#39;s side beyond what he owed, '
           'carried as credit toward next month&#39;s dues.</p>') if r["support_credit"] >= .5 else ""
    return (f'<div class="lg-h2">How {e(mon)}&#39;s dues add up</div>'
            '<p class="lg-note" style="margin:0 0 8px">Every charge where one of you paid for the other&#39;s side. A shared line counts half; '
            'a line on one person&#39;s name counts in full; big expenses use their split. <b>Zuha&#39;s side</b> includes lines she has taken '
            'on to support Aneeq although they&#39;re really his: when he pays one himself, it comes off his dues, and anything beyond them '
            'is credit toward next month. Open a line to see its charges.</p>'
            + table +
            '<div class="lg-scroll" style="margin-top:10px"><table class="lg-table"><tbody>' + calc +
            f'<tr class="tot"><td><b>End of {e(mon)}</b></td><td class="r num">{end}</td></tr></tbody></table></div>' + sup + skipped)


def loan_html(L: Ledger, ln: dict) -> str:
    """The loan, apart from the monthly dues: each amount lent and paid back, with the balance after it."""
    if not ln["rows"]:
        return ('<div class="lg-h2">Loan</div><p class="lg-note">No loan yet. In <b>Money between you</b> just below, set the transfer&#39;s '
                'Counts as to Loan and Save (pick its month at the top), or add it by hand if it isn&#39;t in the ledger yet.</p>')
    trs = "".join(f'<tr><td class="num lg-muted" style="white-space:nowrap">{e(x["t"]["date"])}</td><td><b>{e(x["t"]["desc"])}</b>'
                  f'<span class="why">{e(x["t"].get("account", ""))}{" · Aneeq&#39;s copy (Zuha&#39;s isn&#39;t in the ledger)" if x["side"] == "aneeq" else ""}</span></td>'
                  f'<td>{"Zuha lent" if x["kind"] == "lent" else "Aneeq paid back"}</td>'
                  f'<td class="r num">{("+" if x["kind"] == "lent" else "−") + m(x["amount"], True)}</td>'
                  f'<td class="r num"><b>{m(x["balance"], True)}</b></td></tr>' for x in reversed(ln["rows"]))
    return ('<div class="lg-h2">Loan</div><p class="lg-note" style="margin:0 0 8px">Kept apart from the monthly dues: money he sends '
            'only pays the loan when you mark it Loan.</p>'
            '<div class="lg-scroll"><table class="lg-table"><thead><tr><th>Date</th><th>Transfer</th><th></th><th class="r">Amount</th>'
            f'<th class="r">Still owed</th></tr></thead><tbody>{trs}</tbody></table></div>')


def settle_breakdown(L: Ledger, rows: list, mo: str | None) -> str:
    r = next((x for x in rows if x["month"] == mo), rows[-1] if rows else None)
    if not r:
        return ""
    trs = []
    step = 0
    for a in r["alloc"]:
        if a["due"] < .005:
            continue
        step += 1
        unpaid = (f'<b style="color:var(--zuha)">{m(a["unpaid"], True)}</b>' if a["unpaid"] >= .005 else '<span class="good-t">paid</span>')
        trs.append(f'<tr><td><b>{step}. {e(a["label"])}</b></td><td class="r num">{m(a["due"], True)}</td>'
                   f'<td class="r num">{m(a["covered_by_spending"], True) if a["covered_by_spending"] >= .005 else "–"}</td>'
                   f'<td class="r num">{m(a["paid"], True) if a["paid"] >= .005 else "–"}</td><td class="r num">{unpaid}</td></tr>')
    if r["running"] <= -1:
        end = f'<b style="color:var(--aneeq)">{m(-r["running"], True)} left over → credit toward next month</b>'
    elif r["running"] >= 1:
        end = f'<b style="color:var(--zuha)">{m(r["running"], True)} still owed at the end of the month</b>'
    else:
        end = '<b class="good-t">All paid</b>'
    if r["x2_extra"] >= .005:
        step += 1
        trs.append(f'<tr><td><b>{step}. More of Extras and big expenses</b><span class="why">beyond his half</span></td><td class="r num">–</td><td class="r num">–</td>'
                   f'<td class="r num">{m(r["x2_extra"], True)}</td><td class="r num"><span class="good-t">paid</span></td></tr>')
    if r["x2_to_deficit"] >= .005:
        step += 1
        trs.append(f'<tr><td><b>{step}. Extras overspending from earlier months</b><span class="why">fund was {m(r["x2_deficit"])} in deficit</span></td>'
                   f'<td class="r num">–</td><td class="r num">–</td><td class="r num">{m(r["x2_to_deficit"], True)}</td><td class="r num"><span class="good-t">paid</span></td></tr>')
    if r["x2_pct"] is not None and r["x2_total"] >= 1:
        half = r["x2_total"] / 2
        more = max(0.0, r["x2_his"] - half)
        end += (f'<br><span class="dot d-aneeq"></span>Of {e(month_label(r["month"]).split()[0])}&#39;s {m(r["x2_total"], True)} of Extras and big expenses, '
                f'<b>Aneeq covered {m(r["x2_his"], True)}</b>'
                + (f' <span class="lg-muted">(his half, {m(half, True)}, plus {m(more, True)} of yours)</span>' if more >= .5 else
                   (f' <span class="lg-muted">(his half is {m(half, True)})</span>' if r["x2_his"] < half - .5 else ' <span class="lg-muted">(his half)</span>')))
    sent = f'He sent {m(r["he_sent"], True)}' + (f' and had {m(-r["start"], True)} credit from earlier' if r["start"] <= -1 else "")
    ab = (f' He also paid {m(r["support_credit"], True)} toward Zuha&#39;s side beyond his dues; that is carried as credit toward next month.'
          if r["support_credit"] >= 1 else "")
    his_for_her = [t for t in L.month_txns(r["month"], with_deductions=False)
                   if L.payer_of(t) == "aneeq" and not L.contrib_of(t) and not L.proj_of(t)
                   and not L.is_excluded(L.cat_of(t)) and L.resolve(t)[0] in ("zuha", "shared")]
    hf_rows = "".join(f'<tr><td class="num lg-muted" style="white-space:nowrap">{e(t["date"])}</td><td><b>{e(t["desc"])}</b><span class="why">{e(t.get("account", ""))}</span></td>'
                      f'<td>{e(L.cat_of(t))} · {"on Zuha&#39;s name, support she covers for him" if L.resolve(t)[0] == "zuha" else "shared, Zuha&#39;s half"}</td>'
                      f'<td class="r num">{m(t["spend"] if L.resolve(t)[0] == "zuha" else t["spend"] / 2, True)}</td></tr>'
                      for t in sorted(his_for_her, key=lambda t: t["date"]))
    hf_html = (f'<div class="lg-eyebrow" style="margin:14px 0 6px">Aneeq paid toward Zuha&#39;s side in {e(month_label(r["month"]))}</div>'
               f'<div class="lg-scroll"><table class="lg-table"><tbody>{hf_rows}</tbody></table></div>'
               '<p class="lg-note">These count in the “Covered by what he paid toward Zuha&#39;s side” column above. Anything beyond his dues is credit toward next month.</p>') if hf_rows else ""
    tx = L.transfers(r["month"])
    DIR_LABEL = {"aneeq": '<span class="dot d-aneeq"></span>Aneeq to Zuha', "zuha": '<span class="dot d-zuha"></span>Zuha to Aneeq'}
    tx_rows = "".join(f'<tr><td class="num lg-muted" style="white-space:nowrap">{e(t["date"])}</td><td><b>{e(t["desc"])}</b><span class="why">{e(t.get("account", ""))}</span></td>'
                      f'<td>{DIR_LABEL[t["dir"]]}{" · Zuha&#39;s tax refund" if t.get("income") else ""}{" <span class=\'pill exp\'>expected</span>" if t.get("expected") else ""}</td>'
                      f'<td class="r num">{m(abs(t["spend"]), True)}</td></tr>' for t in sorted(tx, key=lambda t: t["date"]))
    tx_html = (f'<div class="lg-eyebrow" style="margin:14px 0 6px">Money counted between you in {e(month_label(r["month"]))}</div>'
               f'<div class="lg-scroll"><table class="lg-table"><tbody>{tx_rows}</tbody></table></div>'
               '<p class="lg-note">If something here isn&#39;t really money between you, change <b>Counts as</b> for it in the Money between you table above '
               '(Zuha&#39;s tax refund, Loan, or Not between us).</p>') if tx_rows else ""
    return (f'<div class="lg-h2">Where Aneeq&#39;s money went, {e(month_label(r["month"]))}</div>'
            f'<p class="lg-note" style="margin:0 0 8px">{sent}. It pays the rows below in order, top to bottom. '
            f'Only what&#39;s left after the last row is credit for next month.{ab}</p>'
            '<div class="lg-scroll"><table class="lg-table"><thead><tr><th>In order</th><th class="r">He owed</th>'
            '<th class="r">Covered by what he paid toward Zuha&#39;s side</th><th class="r">Paid from money he sent</th><th class="r">Still owed</th></tr></thead>'
            f'<tbody>{"".join(trs) or "<tr><td colspan=5 class=lg-muted>Nothing owed this month.</td></tr>"}'
            f'<tr class="tot"><td colspan="5">{end}</td></tr></tbody></table></div>' + hf_html + tx_html)


def person_budget(L: Ledger, mo: str, who: str) -> str:
    """Budget check for one person: their lines + half of shared lines vs the spending that counts toward them."""
    pb = L.person_budget(mo, who)
    name = PEOPLE[who]
    left = pb["left"]
    col = "good" if left >= 0 else "bad"
    head = (f'<div class="lg-summary"><div><span class="lg-eyebrow"><span class="dot d-{who}"></span>{name}&#39;s budget</span>'
            f'<span class="big num">{m(pb["budget"])}</span><span class="lg-muted" style="font-size:13px">own lines + half of shared</span></div>'
            f'<div><span class="lg-eyebrow">Spent on {name}&#39;s lines</span><span class="big num">{m(pb["spent"])}</span>'
            f'<span class="lg-muted" style="font-size:13px">whoever paid; big expenses not included</span></div>'
            f'<div><span class="lg-eyebrow">{"Left" if left >= 0 else "Over"}</span><span class="big num" style="color:var(--{col})">{m(abs(left))}</span></div></div>')
    order = {k: i for i, (k, _) in enumerate(SECTIONS)}
    rows = sorted(pb["rows"], key=lambda r: (order.get(r["section"], 9), -r["budget"], r["line"].lower()))
    out, last = [], None
    for r in rows:
        if r["section"] != last:
            last = r["section"]
            out.append(f'<tr class="grp"><td colspan="5"><span class="lg-eyebrow">{e(dict(SECTIONS).get(last, last))}</span></td></tr>')
        b, sp = r["budget"], r["spent"]
        scale = max(b, sp, 1)
        bar = (f'<div class="bar {"over" if sp > b + .5 else ""}"><span class="s-{who}" style="left:0;width:{max(0, sp) / scale * 100:.1f}%"></span>'
               + (f'<span style="left:{b / scale * 100:.1f}%;width:2px;background:var(--ink)"></span>' if b and sp > b else "") + '</div>')
        tag = "half" if r["share"] == .5 else ("own" if r["share"] == 1 else "")
        out.append(f'<tr><td><b>{e(r["line"])}</b><span class="why">'
                   f'{"Shared line, " + name + "&#39;s half" if tag == "half" else ("Not on the budget" if not r["on_plan"] else name + "&#39;s line")}</span></td>'
                   f'<td class="r num">{m(b) if b else "–"}</td><td class="r num">{m(sp, True) if abs(sp) >= .5 else "–"}</td>'
                   f'<td style="width:28%">{bar}</td><td>{_state(sp, b) if (b or abs(sp) >= .5) else ""}</td></tr>')
    note = ""
    if who == "aneeq" and pb["paid_by_them"] < .5:
        note = ('<p class="lg-note" style="color:var(--warn)">Aneeq&#39;s accounts aren&#39;t in the ledger yet, so this only shows what was '
                'paid from Zuha&#39;s accounts on his lines. It fills in once his Wells Fargo is synced or uploaded.</p>')
    note += ('<p class="lg-note">Regulars only. Extras are paid from the shared big-ticket fund: see the Big-ticket fund tab.</p>')
    if pb["unassigned"] >= 1:
        note += (f'<p class="lg-note">{m(pb["unassigned"])} of spending this month has no person yet and isn&#39;t counted for anyone. '
                 'Assign it on This month under Charges → Outside the budget.</p>')
    return (f'{head}{note}<div class="lg-scroll" style="margin-top:10px"><table class="lg-table"><thead><tr><th>Line</th><th class="r">{e(name)}&#39;s budget</th>'
            f'<th class="r">Spent</th><th></th><th>Status</th></tr></thead><tbody>{"".join(out)}</tbody></table></div>')


def fund_panel(L: Ledger, mo: str | None = None, compact: bool = False, table_only: bool = False) -> str:
    F = L.fund()
    rows = F["rows"]
    if not rows:
        return ""
    cur = next((r for r in rows if r["month"] == mo), rows[-1])
    bal = cur["balance"]
    col = "good" if bal >= 0 else "bad"
    outlook = ""
    if F["low"] < 0:
        when = f'about {F["months_to_zero"]} month{"s" if F["months_to_zero"] != 1 else ""} to refill' if F["months_to_zero"] else "won&#39;t refill at the current pace"
        outlook = (f'<span class="big num" style="color:var(--bad)">{m(F["low"])}</span><span class="lg-muted" style="font-size:13px">'
                   f'low point after planned big expenses · {when}</span>')
    else:
        outlook = (f'<span class="big num" style="color:var(--good)">{m(F["low"])}</span><span class="lg-muted" style="font-size:13px">'
                   'after planned big expenses</span>')
    head = ('<div class="lg-summary">'
            f'<div><span class="lg-eyebrow">Big-ticket fund, end of {e(month_label(cur["month"]).split()[0])}</span>'
            f'<span class="big num" style="color:var(--{col})">{m(bal)}</span><span class="lg-muted" style="font-size:13px">'
            f'{"saved up" if bal >= 0 else "spent ahead of future months"}</span></div>'
            f'<div><span class="lg-eyebrow">{e(month_label(cur["month"]).split()[0])}: in / out</span>'
            f'<span class="big num">+{m(cur["x2"] + cur["leftover"] + cur["topups"])} <span class="lg-muted" style="font-size:20px">/</span> −{m(cur["regular"] + cur["big"])}</span>'
            f'<span class="lg-muted" style="font-size:13px">{"leftover from Regulars counted" if cur["closed"] else "Regulars leftover counts once the month is over"}</span></div>'
            f'<div><span class="lg-eyebrow">Outlook</span>{outlook}</div></div>')
    if compact:
        return head
    trs = []
    for r in reversed(rows):
        lo = (m(r["leftover"]) if r["closed"] else f'<span class="lg-muted" title="Counts once the month is over">{m(max(0, r["leftover_raw"]))} pending</span>') if r["leftover_raw"] > .5 or r["closed"] else "–"
        big = ", ".join(f'{e(k)} {m(v)}' for k, v in r["by_proj"].items()) or "–"
        trs.append(f'<tr><td><b>{e(month_label(r["month"]))}</b></td><td class="r num">+{m(r["x2"])}</td><td class="r num">{lo}</td>'
                   f'<td class="r num">{("+" + m(r["topups"])) if r["topups"] else "–"}</td><td class="r num">−{m(r["regular"])}</td>'
                   f'<td style="font-size:13px">{big}</td><td class="r num"><b style="color:var(--{"good" if r["balance"] >= 0 else "bad"})">{m(r["balance"])}</b></td></tr>')
    plan = " · ".join(f'{e(k)} {m(v)}' for k, v in F["planned"].items())
    proj = (f'<p class="lg-note">Outlook: the standard Extras budget is {m(F["std"])}/month and recurring Extras spending has averaged '
            f'{m(F["everyday"])}, so about {m(F["per_month"])}/month is left for big expenses. Still planned (estimate less spent so far): {plan or "nothing"}'
            + (f'; undated top-ups {m(F["undated_topups"])}' if F["undated_topups"] else "") + '. Leftover from Regulars comes on top of this.</p>')
    pending = [r for r in F["pending"]]
    warn = ('<p class="lg-note">The current month&#39;s Regulars leftover is added once the month is over. Statements that come in '
            'later still update it.</p>' if pending else "")
    if table_only:
        head = proj = ""
    return (head + proj + warn +
            '<div class="lg-scroll" style="margin-top:10px"><table class="lg-table"><thead><tr><th>Month</th><th class="r">Goes in</th>'
            '<th class="r">Regulars leftover</th><th class="r">Top-ups</th><th class="r">Everyday Extras spent</th><th>Big expenses spent</th><th class="r">Fund balance</th></tr></thead>'
            f'<tbody>{"".join(trs)}</tbody></table></div>')

def budget_cards(L: Ledger, mo: str) -> str:
    """Two cards for a quick check: regular spending (Regulars) against its budget, and Extras / big-ticket
    spending against what the big-ticket fund has for this month."""
    sm = L.section_matrix(mo)
    rows, bud = sm["rows"], sm["budget"]
    z = dict(zuha=0.0, aneeq=0.0, shared=0.0, unset=0.0)

    def add(*keys):
        out = dict(z)
        for k in keys:
            for c, v in (rows.get(k) or {}).items():
                out[c] = out.get(c, 0.0) + v
        return out

    def bar(paid, budget, total):
        scale = max(budget, total, 1)
        x, segs = 0.0, ""
        for k in ("zuha", "aneeq", "shared", "unset"):
            w = max(0.0, paid.get(k, 0)) / scale * 100
            segs += f'<span class="s-{"none" if k == "unset" else k}" style="left:{x:.2f}%;width:{w:.2f}%"></span>'
            x += w
        if budget > 0 and total > budget:
            segs += f'<span style="left:{budget / scale * 100:.2f}%;width:2px;background:var(--ink)"></span>'
        return f'<div class="bar {"over" if budget > 0 and total > budget + .5 else ""}">{segs}</div>'

    def payers(paid):
        names = {"zuha": "Chase", "aneeq": "Wells Fargo", "shared": "Shared", "unset": "Account not set"}
        return " ".join(f'<span style="white-space:nowrap;margin-right:10px"><span class="dot d-{"none" if k == "unset" else k}"></span>{names[k]} <b class="num">{m(paid[k])}</b></span>'
                        for k in ("zuha", "aneeq", "shared", "unset") if abs(paid.get(k, 0)) >= .5)

    def pill(spent, budget):
        if budget < 0:
            return f'<span class="pill over">{m(spent - budget)} short</span>'
        if spent > budget + .5:
            return f'<span class="pill over">{m(spent - budget)} over</span>'
        return f'<span class="pill {"near" if spent > budget * .85 else "ok"}">{m(budget - spent)} left</span>'

    # Regulars
    reg = add("Home Budget", "Extras I")
    reg_tot = sum(reg.values())
    reg_bud = bud.get("Home Budget", 0) + bud.get("Extras I", 0)
    other = sum(add("other").values())
    br = {r["cat"]: r for r in L.budget_rows(mo)}
    plan = L.plan_for(mo)
    reg_lines = sorted({c for c in plan if L.plan["groups"].get(c) in ("Home Budget", "Extras I") and not L.is_excluded(c)}
                       | {c for c, r in br.items() if L.plan["groups"].get(c) in ("Home Budget", "Extras I") and abs(r["all"]) >= .5},
                       key=lambda c: (L.plan["groups"].get(c) != "Home Budget", -float(plan.get(c) or 0), c.lower()))
    line_rows = "".join(f'<div class="rowline"><span>{e(c)}</span>'
                        f'<span><b class="num">{m(br[c]["all"]) if c in br else "$0"}</b> of {m(float(plan.get(c) or 0))}</span></div>' for c in reg_lines)
    details = (f'<details style="font-size:13px"><summary style="cursor:pointer;color:var(--muted)">Show all {len(reg_lines)} lines in this budget</summary>'
               f'{line_rows}</details>')
    # Extras position (needed to say where the regulars' leftover goes)
    _fr = next((r for r in L.fund(through=mo)["rows"] if r["month"] == mo), None)
    closed = bool(_fr and _fr["closed"])
    x2_spent_now = sum(add(DEFAULT_SECTION, "big:" + DEFAULT_SECTION).values())
    x2_avail_now = ((_fr["balance"] - _fr["net"]) + _fr["x2"] + _fr["leftover"] + _fr["topups"]) if _fr else bud.get(DEFAULT_SECTION, 0)
    x2_short = max(0.0, x2_spent_now - x2_avail_now)
    reg_left = reg_bud - reg_tot
    if reg_left > .5 and closed:
        reg_pill = f'<span class="pill nobud">{m(reg_left)} under · moved to Extras</span>'
        reg_note = (f'<div class="rowline" style="color:var(--ink)"><span>{m(reg_left)} under budget</span>'
                    '<span>already added to the big-ticket fund (month closed)</span></div>')
    elif reg_left > .5 and x2_short > .5:
        used = min(reg_left, x2_short)
        rest = reg_left - used
        reg_pill = (f'<span class="pill over">{m(reg_left)} under · all used by Extras</span>' if rest < .5 else
                    f'<span class="pill near">{m(rest)} truly left</span>')
        reg_note = (f'<div class="rowline" style="color:var(--ink)"><span>{m(reg_left)} under budget</span>'
                    f'<span>{m(used)} of it covers Extras overspending{(", " + m(rest) + " left") if rest >= .5 else ""}</span></div>')
    else:
        reg_pill = pill(reg_tot, reg_bud)
        reg_note = ""
    reg_card = (f'<div class="lg-card"><span class="lg-eyebrow">Regulars</span>'
                f'<div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px">'
                f'<span class="hero num">{m(reg_tot)} <small>spent</small></span></div>'
                f'<div title="Full bar = this month&#39;s Regulars budget">{bar(reg, reg_bud, reg_tot)}</div>'
                f'<div style="font-size:13px">{payers(reg)}</div>'
                + (f'<div class="rowline"><span>Not on a budget line</span><span><b class="num">{m(other)}</b> · see Not in budget</span></div>' if abs(other) >= .5 else "")
                + details + '</div>')

    # Extras / big-ticket
    x2 = add(DEFAULT_SECTION, "big:" + DEFAULT_SECTION)
    x2_tot = sum(x2.values())
    everyday = sum(add(DEFAULT_SECTION).values())
    fr = next((r for r in L.fund(through=mo)["rows"] if r["month"] == mo), None)
    if fr:
        carried = fr["balance"] - fr["net"]
        added = fr["x2"] + fr["leftover"] + fr["topups"]
        avail, end = carried + added, fr["balance"]
    else:
        carried, added = 0.0, bud.get(DEFAULT_SECTION, 0)
        avail, end = added, None
    big_lines = "".join(f'<div class="rowline"><span>★ {e(p["name"])}</span><span><b class="num">{m(sum(rows["proj:" + p["id"]].values()))}</b></span></div>'
                        for p in L.projects if rows.get("proj:" + p["id"]) and abs(sum(rows["proj:" + p["id"]].values())) >= .5)
    avail_txt = (f'<b class="num">{m(avail)}</b> = {m(added)} this month {"+" if carried >= 0 else "−"} {m(abs(carried))} {"saved" if carried >= 0 else "already spent"} before'
                 if abs(carried) >= .5 else f'<b class="num">{m(avail)}</b> this month')
    x2_card = (f'<div class="lg-card"><span class="lg-eyebrow">Extras · paid from the big-ticket fund</span>'
               f'<div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px">'
               f'<span class="hero num">{m(x2_tot)} <small>{("of " + m(avail) + " available") if avail > 0 else "spent"}</small></span>{pill(x2_tot, avail)}</div>'
               f'{bar(x2, max(avail, 0), x2_tot)}<div style="font-size:13px">{payers(x2)}</div>'
               f'<div class="rowline"><span>Available</span><span>{avail_txt}</span></div>'
               + (f'<div class="rowline"><span>Everyday Extras lines</span><span><b class="num">{m(everyday)}</b></span></div>' if abs(everyday) >= .5 else "")
               + big_lines
               + (f'<div class="rowline"><span>Big-ticket fund after {e(month_label(mo).split()[0])}</span><span><b class="num" style="color:var(--{"good" if end >= 0 else "bad"})">{m(end)}</b></span></div>' if end is not None else "")
               + '</div>')
    net = (reg_left if not closed else 0.0) + (x2_avail_now - x2_spent_now)
    overall = (f'<div class="lg-card" style="margin-top:12px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">'
               f'<span><span class="lg-eyebrow">Overall, {e(month_label(mo).split()[0])}</span><br>'
               f'<span class="lg-muted" style="font-size:13px">Regulars left over, plus what the big-ticket fund has left'
               f'{" (it already includes the regulars leftover)" if closed else ""}</span></span>'
               f'<span class="hero num" style="font-family:var(--display);font-size:26px;font-weight:700;color:var(--{"good" if net >= 0 else "bad"})">'
               f'{m(abs(net))} {"ahead" if net >= 0 else "behind"}</span></div>')
    return f'<div class="lg-two">{reg_card}{x2_card}</div>'


def _mon(mo: str) -> str:
    return month_label(mo).split()[0][:3] + " " + mo[2:4]


def fund_chart(rows: list[dict], path: list[dict], when: dict) -> str:
    """Bars for the fund balance: solid for months that happened, faded for the outlook."""
    pts = [(r["month"], r["balance"], False) for r in rows] + [(p["month"], p["balance"], True) for p in path]
    if not pts:
        return ""
    pts = pts[:36]
    hi = max(0.0, max(v for _, v, _ in pts))
    lo = min(0.0, min(v for _, v, _ in pts))
    span = (hi - lo) or 1.0
    W, H, top, bottom = 760, 230, 16, 40
    ih = H - top - bottom
    y0 = top + hi / span * ih
    bw = W / len(pts)
    bars, labels = [], []
    marks = {v: k for k, v in when.items()}
    step = max(1, len(pts) // 12)
    for i, (mo, v, proj) in enumerate(pts):
        x = i * bw + bw * .15
        h = abs(v) / span * ih
        y = y0 - h if v >= 0 else y0
        col = "var(--good)" if v >= 0 else "var(--bad)"
        bars.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw * .7:.1f}" height="{max(h, 1):.1f}" rx="2" fill="{col}" opacity="{.35 if proj else .9}">'
                    f'<title>{e(month_label(mo))}: {m(v)}{" (outlook)" if proj else ""}</title></rect>')
        if i % step == 0:
            labels.append(f'<text x="{x + bw * .35:.1f}" y="{H - 22}" text-anchor="middle" font-size="10" fill="var(--muted)">{e(_mon(mo))}</text>')
        if mo in marks:
            labels.append(f'<text x="{x + bw * .35:.1f}" y="{H - 8}" text-anchor="middle" font-size="10" fill="var(--ink)">★</text>')
    zero = f'<line x1="0" x2="{W}" y1="{y0:.1f}" y2="{y0:.1f}" stroke="var(--ink)" stroke-width="1" opacity=".5"/>'
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Big-ticket fund balance by month" '
            f'style="display:block;background:var(--surface);border:1px solid var(--line);border-radius:12px">{zero}{"".join(bars)}{"".join(labels)}</svg>')


def fund_planner(L: Ledger, mo: str | None = None) -> str:
    """Big-ticket planner: today's balance, how fast it refills, when it's back to $0, when each plan fits."""
    F = L.fund()
    rows = [r for r in F["rows"] if not mo or r["month"] <= mo] or F["rows"]
    if not rows:
        return '<p class="lg-note">The fund starts once there are statements from its first month.</p>'
    bal = rows[-1]["balance"]
    cur = rows[-1]["month"]
    pm = F["per_month"]
    btz = F["back_to_zero"]
    col = "good" if bal >= 0 else "bad"
    if bal >= 0:
        btz_txt, btz_sub = "Now", "the fund isn&#39;t in deficit"
    elif btz:
        btz_txt, btz_sub = e(month_label(btz)), f'at about {m(pm)}/month, before any Regulars leftover'
    else:
        btz_txt, btz_sub = "Not at this pace", "everyday Extras spending uses up the monthly amount"
    if bal >= 0:
        badge = ('<div class="lg-card" style="margin:0 0 12px;border-left:4px solid var(--good)"><b style="color:var(--good)">🟢 OK to plan the next big expense.</b> '
                 f'<span class="lg-muted">The fund has {m(bal)} saved up.</span></div>')
    else:
        badge = ('<div class="lg-card" style="margin:0 0 12px;border-left:4px solid var(--bad)"><b style="color:var(--bad)">🔴 Hold off on new big expenses'
                 + (f' until about {e(month_label(btz))}' if btz else "") + '.</b> '
                 f'<span class="lg-muted">The fund is {m(-bal)} short; it&#39;s back above $0 '
                 + (f'around {e(month_label(btz))} at the current pace' if btz else "only if everyday Extras spending comes down") + '.</span></div>')
    head = ('<div class="lg-summary">'
            f'<div><span class="lg-eyebrow">Big-ticket fund, end of {e(month_label(cur).split()[0])}</span>'
            f'<span class="big num" style="color:var(--{col})">{m(bal)}</span>'
            f'<span class="lg-muted" style="font-size:13px">{"saved up" if bal >= 0 else "spent ahead of future months"}</span></div>'
            f'<div><span class="lg-eyebrow">Refills by</span><span class="big num">{m(pm)}<span style="font-size:16px;color:var(--muted)">/month</span></span>'
            f'<span class="lg-muted" style="font-size:13px">{m(F["std"])} goes in · everyday Extras has averaged {m(F["everyday"])} · '
            'plus Regulars leftover once each month is over</span></div>'
            f'<div><span class="lg-eyebrow">Back to $0</span><span class="big">{btz_txt}</span>'
            f'<span class="lg-muted" style="font-size:13px">{btz_sub}</span></div></div>')
    faster = ""
    if bal < 0 and pm > 0:
        import math
        alt = [(x, math.ceil(-bal / (pm + x))) for x in (250, 500, 1000)]
        faster = ('<p class="lg-note">Each month you come in under on Regulars, the leftover goes in too once the month is over: '
                  + " · ".join(f'{m(x)}/month under → about {n} month{"s" if n != 1 else ""}' for x, n in alt)
                  + f' (vs about {math.ceil(-bal / pm)} without).</p>')
    plan_rows = "".join(
        f'<tr><td><b>★ {e(k)}</b></td><td class="r num">{m(v)}</td><td>{e(month_label(F["affordable"][k])) if k in F["affordable"] else "<span class=lg-muted>later</span>"}</td></tr>'
        for k, v in F["planned"].items())
    plans = (f'<div class="lg-h2">Planned big-ticket items</div>'
             '<p class="lg-note" style="margin:0 0 8px">What&#39;s still expected on each (estimate less spent so far), and the month the fund '
             'could cover it if you wait for it to refill first, one after another. Edit estimates below, under “Edit planned big expenses.”</p>'
             '<div class="lg-scroll"><table class="lg-table"><thead><tr><th>Item</th><th class="r">Still to spend</th><th>Fund can cover it around</th></tr></thead>'
             f'<tbody>{plan_rows}</tbody></table></div>') if plan_rows else ""
    return (f'<div class="lg-h2" style="margin-top:4px">Big-ticket fund</div>'
            '<p class="lg-note" style="margin:0 0 10px">Every month the same amount goes in. Actual Extras and big-expense spending comes out. '
            'After a big expense, wait until the fund is back above $0 before the next one.</p>'
            + badge + head + f'<div style="margin:14px 0 4px">{fund_chart(rows, F["path"], F["affordable"])}</div>'
            '<p class="lg-note" style="margin-top:4px">Solid bars: what happened. Faded: the outlook at the current pace. ★ a planned item fits that month.</p>'
            + faster + plans)


def line_status(ln: dict) -> str:
    """A budget line's status in plain words, for the lines table on This month."""
    return ln.get("status_txt") or ""


def big_lifts(L: Ledger, mo: str, n: int = 3, compact: bool = False) -> str:
    """Each person's top three lifts of the month: what they end up carrying once Settle up evens out who paid,
    on budget lines (budgeted) or off them (unexpected), including their share of big expenses.
    A line counts toward whoever it belongs to, whichever account paid; charges with no owner count toward whoever paid.
    Charges on "Other" (no real line) are named by what they were instead, and repeats of the same payee are summed."""
    res = L.compute(mo)
    plan = L.plan_for(mo)
    GENERIC = {"Other", "Uncategorized"}
    clean = lambda d: re.sub(r"\s+(on \d{1,2}/\d{1,2}.*|ref\b.*|#\s*\d+.*|\d{4,}.*)$", "", str(d), flags=re.I).strip()[:40]
    lifts = {"zuha": {}, "aneeq": {}}   # label -> item

    def add(who, label, amt, expected, count=1):
        x = lifts[who].setdefault(label, {"label": label, "amt": 0.0, "expected": expected, "count": 0})
        x["amt"] += amt
        x["count"] += count

    for r in res["cats"]:
        c = r["cat"]
        if L.is_excluded(c) or r["all"] < .5 or c in GENERIC:
            continue
        expected = c in plan and float(plan.get(c) or 0) > 0 and c != "Unexpected Kharcha"
        paid_all = sum(v for v in r["paid"].values()) or 1.0
        for who in ("zuha", "aneeq"):
            amt = r[who] + r["shared"] / 2 + r["none"] * (r["paid"].get(who, 0) + r["paid"].get("shared", 0) / 2) / paid_all
            if amt >= .5:
                add(who, c, amt, expected, 0)
    # "Other": one item per payee, named by what it was; the same payee's charges are summed.
    for t in L.month_txns(mo, with_deductions=False, split=False):
        if t.get("spend", 0) <= 0 or L.contrib_of(t) or L.proj_of(t) or L.hand_split(t) or L.cat_of(t) not in GENERIC:
            continue
        who = L.resolve(t)[0] or L.payer_of(t)
        shares = {"zuha": 1.0} if who == "zuha" else {"aneeq": 1.0} if who == "aneeq" else {"zuha": .5, "aneeq": .5} if who == "shared" else {}
        for w, f in shares.items():
            add(w, clean(t["desc"]), t["spend"] * f, False)
    for p in L.projects:
        tot = {"zuha": 0.0, "aneeq": 0.0}
        for t in L.month_txns(mo, with_deductions=False):
            if (L.proj_of(t) or {}).get("id") == p.get("id"):
                z = L.tx_z_share(t, p) * t["spend"]  # Zuha's dollars of this charge, not her fraction
                tot["zuha"] += z
                tot["aneeq"] += t["spend"] - z
        for who in ("zuha", "aneeq"):
            if tot[who] >= .5:
                add(who, "★ " + p["name"], tot[who], True, 0)

    if compact:
        out = []
        for who in ("zuha", "aneeq"):
            top = sorted((x for x in lifts[who].values() if x["amt"] >= .5), key=lambda x: -x["amt"])[:n]
            items = " · ".join(f'{e(x["label"])} <b class="num">{m(x["amt"])}</b>' + ("" if x["expected"] else ' <span class="lg-muted">(unexpected)</span>')
                               for x in top) or '<span class="lg-muted">nothing yet</span>'
            out.append(f'<div style="margin:2px 0"><span class="dot d-{who}"></span><b>{PEOPLE[who]} carries most:</b> {items}</div>')
        return ('<div class="lg-card" style="margin-top:12px;font-size:14px"><span class="lg-eyebrow">Big lifts</span>' + "".join(out)
                + '<span class="lg-muted" style="font-size:12px;display:block;margin-top:4px">What each of you ends up carrying once Settle up '
                  'evens out who paid: own lines, half of shared lines and big expenses.</span></div>')
    cols = []
    for who in ("zuha", "aneeq"):
        top = sorted((x for x in lifts[who].values() if x["amt"] >= .5), key=lambda x: -x["amt"])[:n]
        rows = "".join(
            f'<div class="rowline"><span>{e(x["label"])}<span style="display:block;font-size:11px;color:var(--muted)">'
            f'{"budgeted" if x["expected"] else "unexpected"}' + (f' · {x["count"]} payments' if x["count"] > 1 else "")
            + f'</span></span><span><b class="num">{m(x["amt"])}</b></span></div>'
            for x in top)
        cols.append(f'<div class="lg-card"><span class="lg-eyebrow"><span class="dot d-{who}"></span>{PEOPLE[who]}&#39;s big lifts</span>'
                    + (rows or f'<span class="lg-muted" style="font-size:13px">Nothing carried yet this month.</span>') + '</div>')
    return (f'<div class="lg-two" style="margin-top:12px">{"".join(cols)}</div>'
            '<p class="lg-note">What each of you carries once Settle up evens out who paid: your own lines, half of shared lines and '
            'big expenses, budgeted or not. Charges not on a budget line are named by payee, with repeat payments to the same payee added up.</p>')


def income_strip(L: Ledger, mo: str) -> str:
    """Income · Spent · Left for the month, at the top of This month."""
    inc = L.income(mo)
    if not inc["rows"] and inc["spent"] < .5:
        return ""
    by = " · ".join(f'<span class="dot d-{w}"></span>{PEOPLE[w]} {m(inc["by"][w])}' for w in ("zuha", "aneeq") if abs(inc["by"][w]) >= .5)
    left = inc["left"]
    col = "good" if left >= 0 else "bad"
    if not inc["found"]:
        return ('<div class="lg-card" style="margin-top:12px"><span class="lg-eyebrow">Income</span>'
                f'No paycheck found for {e(month_label(mo).split()[0])} yet, so income and what&#39;s left aren&#39;t shown. '
                'If one came in, tick it on the Income tab.</div>')
    note = ("No paychecks found yet this month: see the Income tab." if not inc["rows"] else
            "Income is take-home pay plus what&#39;s taken from pay first (it counts as spending). Fix it on the Income tab.")
    return ('<div class="lg-summary" style="grid-template-columns:repeat(3,minmax(0,1fr));margin-top:12px">'
            f'<div><span class="lg-eyebrow">Income in {e(month_label(mo).split()[0])}</span><span class="big num">{m(inc["total"])}</span>'
            f'<span class="lg-muted" style="font-size:13px">{by or note}</span></div>'
            f'<div><span class="lg-eyebrow">Spent</span><span class="big num">{m(inc["spent"])}</span>'
            '<span class="lg-muted" style="font-size:13px">household spending, big expenses included</span></div>'
            f'<div><span class="lg-eyebrow">{"Left" if left >= 0 else "Overspent"}</span><span class="big num" style="color:var(--{col})">{m(abs(left))}</span>'
            f'<span class="lg-muted" style="font-size:13px">{note if by else ""}</span></div></div>')


def review_box(groups: list[dict], n_off: int, off_total: float, off_by: dict, dups: int = 0, extra: list[str] | None = None) -> str:
    """A short to-do list for the month: lines that look wrong and charges that need a decision."""
    items = []
    for g in groups:
        for ln in g["lines"]:
            if ln.get("flag") == "negative":
                items.append(f'<b>{e(ln["cat"])}</b>: spending is {m(ln["spent"])}, so a refund or deposit is bigger than its charges. Check it&#39;s on the right line.')
            elif ln.get("flag") == "over":
                items.append(f'<b>{e(ln["cat"])}</b>: {m(ln["spent"] - ln["budget"])} over budget.')
            elif ln.get("flag") == "nobudget":
                items.append(f'<b>{e(ln["cat"])}</b>: {m(ln["spent"])} spent with no budget set (set one on Budget lines).')
    if dups:
        items.append(f'<b>{dups} charge{"s" if dups != 1 else ""} may be counted twice</b> (same account, amount and dates from two sources): '
                     'see Possible duplicates just below.')
    if n_off:
        who = " · ".join(f'<span class="dot d-{w}"></span>{"Shared" if w == "shared" else PEOPLE[w]} {m(v)}' for w, v in off_by.items() if abs(v) >= .5)
        items.append(f'<b>{m(off_total)} spent outside the budget</b> ({n_off} charge{"s" if n_off != 1 else ""}): {who}. '
                     'Worth a look: see Charges → Outside the budget.')
    items += extra or []
    if not items:
        return '<div class="lg-card" style="margin-top:12px"><span class="lg-eyebrow">To review</span><span style="color:var(--good)">✓ Nothing to check this month.</span></div>'
    return (f'<div class="lg-card" style="margin-top:12px"><span class="lg-eyebrow">To review · {len(items)}</span>'
            '<ul class="lg-rules">' + "".join(f"<li>{x}</li>" for x in items) + '</ul></div>')


def line_groups(L: Ledger, mo: str) -> list[dict]:
    """Budget lines for the month grouped by section, each with what's needed to show it as an expandable row:
    a short label (spent, budget, status), a detail block (whose line, which account paid) and its charges."""
    rows = L.budget_rows(mo)
    charges = line_charges(L, mo)
    bank = {"zuha": "Chase", "aneeq": "Wells Fargo", "shared": "Shared", "unset": "Not set"}
    dot = {"zuha": "🟣", "aneeq": "🔵", "shared": "🟡"}
    groups: list[dict] = []
    for r in rows:
        g = r["section"]
        if not groups or groups[-1]["key"] != g:
            groups.append({"key": g, "label": dict(SECTIONS).get(g, g), "lines": [], "spent": 0.0, "budget": 0.0})
        grp = groups[-1]
        x2 = g == DEFAULT_SECTION
        b = 0.0 if x2 else r["available"]
        grp["spent"] += r["all"]
        grp["budget"] += b
        paid, owner = r["paid"], r["owner"]
        flag = None
        if r["all"] <= -.5:
            flag, status = ("negative", f":red[⚠ spending is negative]")
        elif x2:
            status = ""
            if not r["planned"] and r["all"] >= .5:
                flag, status = "nobudget", ":orange[⚠ no monthly amount set]"
        elif not b:
            status = ":red[⚠ no budget]" if abs(r["all"]) >= .5 else ""
            flag = "nobudget" if abs(r["all"]) >= .5 and g == "Home Budget" else None   # "Not in the budget" lines are counted separately
        elif r["all"] > b + .5:
            flag, status = "over", f":red[⚠ {m(r['all'] - b)} over]"
        elif r["all"] > b * .85:
            status = f":orange[{m(b - r['all'])} left]"
        else:
            status = f":green[{m(b - r['all'])} left]"
        ch = charges.get(r["cat"], [])
        label = (f'{dot.get(owner, "⚪")} **{r["cat"]}**  ·  {m(r["all"])}' + (f' of {m(b)}' if b else "")
                 + (f'  ·  {status}' if status else "") + (f'  ·  {len(ch)} charge{"s" if len(ch) != 1 else ""}' if ch else ""))
        scale = max(b, r["all"], 1)
        x, segs = 0.0, ""
        for k in ("zuha", "aneeq", "shared", "unset"):
            w = max(0.0, paid.get(k, 0)) / scale * 100
            segs += f'<span class="s-{"none" if k == "unset" else k}" style="left:{x:.2f}%;width:{w:.2f}%"></span>'
            x += w
        if b and r["all"] > b:
            segs += f'<span style="left:{b / scale * 100:.2f}%;width:2px;background:var(--ink)"></span>'
        payers = " ".join(f'<span class="num" style="white-space:nowrap;margin-right:10px"><span class="dot d-{"none" if k == "unset" else k}"></span>{bank[k]} {m(paid[k])}</span>'
                          for k in ("zuha", "aneeq", "shared", "unset") if abs(paid.get(k, 0)) >= .5)
        notes = []
        if owner in ("zuha", "aneeq"):
            other = "aneeq" if owner == "zuha" else "zuha"
            amt = paid.get(other, 0) + paid.get("shared", 0) / 2
            if amt >= .5:
                notes.append(f'<b style="color:var(--{other})">{PEOPLE[other]} paid {m(amt)}</b> of {PEOPLE[owner]}&#39;s line (Settle up trues it up)')
        late: dict[str, float] = {}
        for t in ch:
            if t.get("catchup_of") and t.get("moved_from") and t["moved_from"] != mo:
                late[t["moved_from"]] = late.get(t["moved_from"], 0.0) + t["spend"]
        notes += [f'{m(v)} of it paid in {e(month_label(k).split()[0])}' for k, v in sorted(late.items()) if v >= .5]
        if flag == "negative":
            notes.append('<b style="color:var(--bad)">⚠ Refunds or deposits here are bigger than the charges.</b> If one isn&#39;t a refund '
                         'for this line (e.g. a deposit or transfer), open it below and change its Line.')
        whose = ("Shared 50:50" if owner == "shared" else PEOPLE[owner] + "&#39;s line") if owner else "No owner yet"
        detail = (f'<div style="font-size:13px;color:var(--muted);margin:-4px 0 8px">{whose}'
                  + (f' · budget {m(r["planned"])}' if r["planned"] and not x2 else "") + '</div>'
                  + (f'<div class="bar {"over" if b and r["all"] > b else ""}" style="max-width:520px">{segs}</div>'
                     f'<div style="margin:6px 0 2px;font-size:13px">{payers}</div>' if payers else "")
                  + "".join(f'<div style="font-size:13px;color:var(--muted)">{n}</div>' for n in notes))
        label = label.replace("$", "\\$")  # a bare $ would start math in the expander label
        plain = re.sub(r":\w+\[(.*?)\]", r"\1", status)
        txt_notes = [re.sub(r"<[^>]+>", "", n).replace("&#39;", "'") for n in notes if "⚠ Refunds" not in n]
        status_txt = " · ".join(x for x in [plain] + txt_notes if x)
        grp["lines"].append({"cat": r["cat"], "label": label, "detail": detail, "charges": ch, "flag": flag, "status_txt": status_txt,
                             "spent": r["all"], "budget": b, "planned": r["planned"]})
    return groups

