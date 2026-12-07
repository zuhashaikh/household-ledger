"""Zuha & Aneeq Ledger — Streamlit app.

Run locally:  streamlit run app.py
Secrets (see .streamlit/secrets.toml.example): [auth] Google sign-in, [people] who may sign in,
[google] where the sheet and statements live, [anthropic] for reading PDFs.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid

import pandas as pd
import streamlit as st

from ledger.logic import (DONT_COUNT, MONEY_IN, rename_line, learn_key, merchant_key, DEFAULT_EXCLUDE, DEFAULT_SECTION, PAYER_LABEL, PEOPLE, SECTIONS, Ledger, month_label)
from ledger import bankfeed, ui
from ledger.store import TX_COLS, GoogleStore, LocalStore, now_iso

# ---- The app's name. Change it here and it updates the page heading, sign-in screen and browser tab. ----
APP_TITLE = "Gherbaar - Zuha & Aneeq"

st.set_page_config(page_title=APP_TITLE, page_icon="💳", layout="wide", initial_sidebar_state="collapsed")

# Who may sign in. [people] in the secrets overrides this.
DEFAULT_PEOPLE = {"zuha": "zuha.m.shaikh@gmail.com", "aneeq": "aneeqc@gmail.com"}

PAGES = ["This month", "Big-ticket fund", "Settle up", "Income", "Manage"]
MAIN = PAGES[:4]
MANAGE = ["Budget lines", "Rules", "Bank sync"]
# The three colours used everywhere: purple = Zuha, blue = Aneeq, gold = Shared.
WHO_NAME = {"zuha": "🟣 Zuha", "aneeq": "🔵 Aneeq", "shared": "🟡 Shared"}
WHO_OPTS = [""] + list(WHO_NAME.values())
WHO_KEY = {"": None, "Zuha": "zuha", "Aneeq": "aneeq", "Shared": "shared", **{v: k for k, v in WHO_NAME.items()}}
PAID_NAME = {"zuha": "🟣 Zuha", "aneeq": "🔵 Aneeq", "shared": "🟡 Joint"}
UNSET, NO_ITEM, NO_LINE = "⚪ Not set", "—", "—"
# "Apply to" choices for an edit, and "What is this money?" choices for transfers.
APPLY_ALL, APPLY_ONE = "Every charge from this merchant", "Just this charge"
MONEY_BETWEEN, MONEY_INCOME, MONEY_NOT = "Money between you", "Zuha's income", "Not between us"
MONEY_LOAN = "Loan (Zuha to Aneeq, or him paying it back)"
PAYER_OPTS = {"": None, "Zuha (Chase)": "zuha", "Aneeq (Wells Fargo)": "aneeq", "Joint": "shared"}


def money(x: float, cents: bool = False) -> str:
    s = f"${abs(x):,.2f}" if cents else f"${abs(x):,.0f}"
    return ("−" if x < -0.004 else "") + s


def secret(section: str) -> dict:
    """A secrets section as a dict, or {} when it (or the whole secrets file) is missing."""
    try:
        return dict(st.secrets[section]) if section in st.secrets else {}
    except Exception:  # noqa: BLE001 — no secrets file at all
        return {}


# ---------------------------------------------------------------- sign-in
def current_person() -> tuple[str, str]:
    people = {str(v).strip().lower(): k for k, v in (secret("people") or DEFAULT_PEOPLE).items()}
    if not secret("auth"):
        # Open access only for testing on your own computer: LEDGER_LOCAL=1 streamlit run app.py
        if os.environ.get("LEDGER_LOCAL") == "1":
            st.sidebar.warning("Local test mode: no sign-in.")
            return "zuha", "local"
        html(f'<div class="lg-title">{ui.e(APP_TITLE)}</div>')
        st.error("Sign-in isn't set up yet, so the ledger stays locked. Add the [auth] and [auth.google] sections to this app's secrets.")
        st.stop()
    if not st.user.is_logged_in:
        html(f'<div class="lg-title" style="margin-top:8vh">{ui.e(APP_TITLE)}</div><p class="lg-note" style="font-size:15px">Sign in with your Google account to see the household ledger.</p>')
        st.button("Sign in with Google", type="primary", on_click=st.login, args=("google",))
        st.stop()
    email = str(st.user.get("email", "")).lower()
    if email not in people:
        st.error(f"{email} isn't one of the ledger's accounts.")
        st.button("Sign out", on_click=st.logout)
        st.stop()
    return people[email], email


# ---------------------------------------------------------------- data
def get_store():
    # Keyed by the column list and the storage code, so an app update that adds a column gets a fresh connection instead of one still
    # holding the old code (which silently dropped new fields such as a Loan mark on save).
    import ledger.store as _st
    try:
        code = hashlib.md5(open(_st.__file__, "rb").read()).hexdigest()
    except OSError:
        code = ""
    return _store_for(tuple(TX_COLS), code)


@st.cache_resource
def _store_for(schema: tuple, code: str):
    if secret("google"):
        return GoogleStore(secret("google"))
    return LocalStore()


@st.cache_data(ttl=60, show_spinner="Loading the ledger…")
def load_data(_store, version: int) -> dict:
    return _store.load()


def ledger_from(d: dict) -> Ledger:
    cfg = d["config"]
    return Ledger(rules=cfg.get("rules") or {}, plan=cfg.get("plan") or {"budgets": {}, "byMonth": {}, "groups": {}},
                  projects=cfg.get("projects") or [], txns=d["txns"], fund_cfg=cfg.get("fund") or {})


def ek(key: str) -> str:
    """Key for an editable table. It changes after every save, so edits typed before a save are never re-applied to a
    table whose rows have since moved (which could put a number on the wrong line)."""
    return f"{key}~{st.session_state.get('v', 0)}"


def bump():
    st.session_state["v"] = st.session_state.get("v", 0) + 1
    load_data.clear()


def fresh() -> tuple[dict, Ledger]:
    """Read straight from storage before a write, so one person's save doesn't undo the other's."""
    d = get_store().load()
    return d, ledger_from(d)


def save_config(key: str, value):
    get_store().save_config(key, value)
    bump()


DROP = object()  # marks a remembered field to forget


def remember_choices(learn: dict[str, dict], m: str) -> int:
    """Save remembered merchant choices (line / who / big expense). A new choice applies to every month; changing or
    forgetting an existing one only applies from month m on: earlier months keep what they had. Returns charges affected."""
    d, LL = fresh()
    rules = LL.rules
    rules.setdefault("learn", {})
    pinned: dict[str, dict] = {}
    for key, upd in learn.items():
        old = dict(rules["learn"].get(key) or {})
        changing = {f for f, v in upd.items() if f in old and (v is DROP or v != old[f])}
        if changing:
            for t in LL.txns:
                if learn_key(t.get("desc", "")) != key or LL.month_of(t) >= m:
                    continue
                pin = {}
                if {"line", "project"} & changing and not t.get("cat_override") and not t.get("project"):
                    pj = LL.proj_of(t)
                    if pj and old.get("project"):
                        pin["project"] = pj["id"]
                    elif old.get("line"):
                        pin["cat_override"] = LL.cat_of(t)
                if "who" in changing and not t.get("person") and old.get("who"):
                    pin["person"] = old["who"]
                if pin:
                    pinned.setdefault(t["id"], {}).update(pin)
        new = {**old}
        for f, v in upd.items():
            if v is DROP or v in (None, ""):
                new.pop(f, None)
            else:
                new[f] = v
        if new:
            rules["learn"][key] = new
        else:
            rules["learn"].pop(key, None)
    get_store().save_config("rules", rules)
    if pinned:
        for t in d["txns"]:
            if t["id"] in pinned:
                t.update(pinned[t["id"]])
        get_store().save_txns(d["txns"])
    bump()
    return sum(1 for t in LL.txns if learn_key(t.get("desc", "")) in learn and LL.month_of(t) >= m)


def keep_past_plans(plan: dict, months_with_data: list[str], m: str):
    """Before changing the standard plan from month m on, give earlier months that used it their own copy,
    so their budgets don't change after the fact."""
    for k in months_with_data:
        if k < m and k not in plan["byMonth"]:
            plan["byMonth"][k] = dict(plan["budgets"])


def update_txns(changes: dict[str, dict]):
    d, _ = fresh()
    for t in d["txns"]:
        for k, v in changes.get(t["id"], {}).items():
            if v in (None, ""):
                t.pop(k, None)
            else:
                t[k] = v
    get_store().save_txns(d["txns"])
    bump()


# ---------------------------------------------------------------- pages
def html(x: str):
    st.markdown(x, unsafe_allow_html=True)


def close_month_toggle(L: Ledger, m: str, key: str):
    """Past months count as closed on their own (late statements still update them); this lets you close the
    current month early, or keep a past month open while its statements are still missing."""
    import datetime as _dt
    past = m < _dt.date.today().strftime("%Y-%m")
    closed = L.is_closed(m)
    label = (f"Count {month_label(m)}'s Regulars leftover toward the big-ticket fund"
             + (" (on automatically now that the month is over; untick if statements are still missing)" if past else " now (it's added automatically once the month is over)"))
    miss = L.missing_statements(m) if past and m not in (L.fund_settings().get("open") or []) else []
    if miss and not closed:
        label = (f"Count {month_label(m)}'s Regulars leftover toward the big-ticket fund "
                 f"(waiting: nothing from {' or '.join(PEOPLE[w] + chr(39) + 's accounts' for w in miss)} this month yet)")
    val = st.checkbox(label, value=closed, key=key)
    if val != closed:
        f = fresh()[1].fund_settings()
        f["closed"] = [x for x in f["closed"] if x != m] + ([m] if val and (not past or miss) else [])
        f["open"] = [x for x in (f.get("open") or []) if x != m] + ([m] if past and not val else [])
        f.pop("monthly_auto", None)
        if f.get("monthly") and abs(float(f["monthly"]) - sum(float(v or 0) for c, v in L.plan["budgets"].items()
                                                              if L.plan["groups"].get(c) == DEFAULT_SECTION and not L.is_excluded(c))) < .5:
            f.pop("monthly")  # keep following the budget sheet unless it was set by hand
        save_config("fund", f)
        st.rerun()


def page_month(L: Ledger, m: str, person: str = "zuha"):
    """This month: totals and the month at a glance, what needs a look, budget lines with spending, then one list of charges."""
    html(f'<div class="lg-month">{ui.e(month_label(m))}</div>')
    html(ui.summary(L, m))
    html(ui.income_strip(L, m))
    html(ui.big_lifts(L, m, compact=True))
    html(ui.budget_cards(L, m))
    groups = ui.line_groups(L, m)
    recs_all = tx_records(L, L.month_txns(m, with_deductions=False, split=False))
    attention = lambda r: r["flags"]["nib"] or not (r["flags"]["who"] or r["flags"]["ex"] or r["flags"]["cb"] or r["flags"]["pj"] or r["flags"]["sp"])
    cpu = [r for r in recs_all if r["flags"]["cpu"]]
    off = [r for r in recs_all if attention(r) and not (r["flags"]["cb"] or L.is_loan(r["t"]) or r["flags"]["cpu"])]   # spending not on any budget line; it counts toward whoever's account paid
    off_by = {w: sum(r["t"]["spend"] for r in off if (r["flags"]["who"] or L.payer_of(r["t"])) == w) for w in ("zuha", "aneeq", "shared")}
    dups = L.possible_duplicates(m)
    extra = [f'<b>{ui.m(sum(r["t"]["spend"] for r in cpu))} paid to {"a card" if len(cpu) == 1 else str(len(cpu)) + " cards"} with no '
             'statements in the ledger</b>, so those purchases aren&#39;t counted. Add the card&#39;s statements, or count the payment: '
             'see Charges → Outside the budget.'] if cpu else []
    mi = [r for r in recs_all if r["flags"]["mi"] and not (L.is_loan(r["t"]) or r["t"].get("between") or r["t"].get("income"))]
    if mi:
        extra.append(f'<b>{ui.m(-sum(r["t"]["spend"] for r in mi))} came in that the app can&#39;t place</b> '
                     f'({len(mi)} credit{"s" if len(mi) != 1 else ""}), so it isn&#39;t lowering spending yet. Say what it is: '
                     'see Charges → Outside the budget.')
    html(ui.review_box(groups, len(off), sum(r["t"]["spend"] for r in off), off_by, len(dups), extra))
    close_month_toggle(L, m, f"close-ov-{m}")
    if st.session_state.get("flash"):
        st.success(st.session_state.pop("flash"))
    if dups:
        duplicates_panel(m, dups)

    income_lines_table(L, m)

    # ---- Budget lines: only lines with spending; click one to see its charges below
    lines = [ln for g in groups for ln in g["lines"]]
    active = [(g, ln) for g in groups for ln in g["lines"] if ln["charges"] or abs(ln["spent"]) >= .5 or ln.get("flag")]
    idle = [ln for g in groups for ln in g["lines"] if not (ln["charges"] or abs(ln["spent"]) >= .5 or ln.get("flag"))]
    html('<div class="lg-h2">Budget lines</div><p class="lg-note" style="margin:0 0 8px">Lines with spending this month. '
         'Click a row to see its charges in the list below; click it again to go back to all charges.</p>')
    sel_line = None
    if active:
        dot = {"zuha": "🟣", "aneeq": "🔵", "shared": "🟡"}
        df = pd.DataFrame([{"": dot.get(L.rules["category"].get(ln["cat"]), "⚪"), "Line": ln["cat"],
                            "Section": {"Home Budget": "Regulars", DEFAULT_SECTION: "Extras"}.get(g["key"], g["label"]),
                            "Spent": ln["spent"], "Budget": ui.m(ln["budget"]) if ln["budget"] else "–",
                            "Used": min(1.5, max(0.0, ln["spent"] / ln["budget"])) if ln["budget"] else None,
                            "Status": ui.line_status(ln), "Charges": (lambda n, syn: (str(n) if n else "") + (" + pay" if syn and n else "from pay" if syn else "") or "0")(
                                len({t.get("split_of") or t.get("catchup_of") or t["id"] for t in ln["charges"] if not t.get("synthetic")}),
                                any(t.get("synthetic") for t in ln["charges"]))}
                           for g, ln in active])
        df = df[["", "Line", "Spent", "Budget", "Used", "Status", "Charges", "Section"]]
        ev = st.dataframe(df, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key=f"lines-{m}",
                          column_config={"": st.column_config.TextColumn(width=30),
                                         "Spent": st.column_config.NumberColumn(format="dollar"),
                                         "Budget": st.column_config.TextColumn(width="small"),
                                         "Used": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1.5, width="small"),
                                         "Status": st.column_config.TextColumn(width="large"),
                                         "Charges": st.column_config.TextColumn()})
        picked = (ev.selection.rows if ev and getattr(ev, "selection", None) else []) or []
        if picked:
            sel_line = active[picked[0]][1]
    else:
        html('<p class="lg-note">No spending on any line yet this month.</p>')
    if idle:
        html(f'<details class="how"><summary>{len(idle)} line{"s" if len(idle) != 1 else ""} with nothing spent yet</summary>'
             '<p class="lg-note" style="margin:6px 0 0">' + " · ".join(f'{ui.e(ln["cat"])}' + (f' ({ui.m(ln["budget"])})' if ln["budget"] else "")
                                                                for ln in idle) + '</p></details>')

    # ---- Charges: one list, one home per charge
    html('<div class="lg-h2">Charges</div>')
    on_settle = lambda r: r["flags"]["cb"] or L.is_loan(r["t"]) or r["t"].get("between") or r["t"].get("income") or L.income_of(r["t"])   # lives on Settle up or the Income tab
    FILTERS = {"Outside the budget": lambda r: (attention(r) or r["flags"]["cpu"] or r["flags"]["mi"]) and not on_settle(r), "All": lambda r: not on_settle(r),
               "Big expenses": lambda r: (r["flags"]["pj"] or r["flags"]["hp"]) and not on_settle(r),
               "Not counted": lambda r: r["flags"]["ex"] and not on_settle(r) and not r["flags"]["cpu"] and not r["flags"]["mi"]}
    n_between = len(L.between_rows(m))
    counts = {k: sum(1 for r in recs_all if f(r)) for k, f in FILTERS.items()}
    if sel_line:
        byid = {t["id"]: t for t in L.txns}
        raw_ids = []
        for t in sel_line["charges"]:
            rid = t.get("split_of") or t.get("catchup_of") or t["id"]
            if not t.get("synthetic") and rid not in raw_ids:
                raw_ids.append(rid)
        rows = tx_records(L, [byid[i] for i in raw_ids if i in byid])
        html(f'<p class="lg-note" style="margin:0 0 8px">' + (f'Showing the {len(rows)} charge{"s" if len(rows) != 1 else ""} on <b>{ui.e(sel_line["cat"])}</b>. '
             if rows else f'No statement charges on <b>{ui.e(sel_line["cat"])}</b>. ') + 'Click the line again above to see all charges.</p>')
        synth = [t for t in sel_line["charges"] if t.get("synthetic")]
        if synth:
            html('<p class="lg-note" style="margin:0 0 8px">Also counted here: ' + " · ".join(f'{ui.e(t["desc"])} {ui.m(t["spend"])}' for t in synth)
                 + '. Change that under Rules → Taken from pay.</p>')
        view, compact = "line", True
    else:
        default = "Outside the budget" if counts["Outside the budget"] else "All"
        view = st.segmented_control("Show", list(FILTERS), default=default, key=f"cf-{m}", label_visibility="collapsed",
                                    format_func=lambda k: f"{k} · {counts[k]}") or default
        q = st.text_input("Search", key=f"srch-{m}", placeholder="Search all charges: merchant, line, account",
                          label_visibility="collapsed").lower().strip()
        if q:
            rows = [r for r in recs_all if q in f"{r['t']['desc']} {r['c']} {r['t'].get('account', '')}".lower()]
        else:
            rows = [r for r in recs_all if FILTERS[view](r)]
        if n_between:
            html(f'<p class="lg-note" style="margin:4px 0">Money between you ({n_between} transfer{"s" if n_between != 1 else ""} this month) '
                 'is on the <b>Settle up</b> tab: say there whether each one is dues, a loan, or neither.</p>')
        notes = {"Outside the budget": "Money one of you spent on something that isn&#39;t on any budget line. It counts toward whoever&#39;s account "
                                      "paid. If it belongs on a line, set its Line (or ★ for a big expense, or 🚫 if it isn&#39;t really spending); "
                                      "otherwise it stays here as unplanned spending.",
                 "Not counted": "These aren&#39;t household spending, so they stay out of the totals on purpose: card payments (their purchases are "
                                "counted from the card&#39;s own statement), transfers between your own accounts, and anything set to 🚫. Income isn&#39;t listed "
                                "here: it&#39;s on the Income tab."}
        if not q and notes.get(view):
            html(f'<p class="lg-note" style="margin:4px 0 8px">{notes[view]}</p>')
        compact = q == "" and view not in ("Not counted", "All")
    if rows:
        top = st.columns([4, 1])
        with top[1].popover("✂ Split a charge", use_container_width=True):
            split_panel(L, m, [r["t"] for r in rows])
        tx_editor(L, m, rows, key=f"charges-{m}-{view}-{sel_line['cat'] if sel_line else ''}", save_key=f"save-charges-{m}",
                  compact=compact, in_line=bool(sel_line))
    else:
        if not sel_line:
            html('<p class="lg-note">✓ Nothing here.</p>' if view == "Outside the budget" else '<p class="lg-note">No charges here.</p>')


def duplicates_panel(m: str, dups: list):
    with st.expander(f"**Possible duplicates** · {len(dups)} pair{'s' if len(dups) != 1 else ''}", expanded=True):
        html('<p class="lg-note" style="margin:0 0 8px">Each pair has the same account (last 4 digits), the same amount and dates '
             'within 3 days, and came from different sources (a PDF and the bank feed, or two different PDFs), so it&#39;s '
             'probably one charge counted twice. Leaving out the second copy sets it to 🚫 Don&#39;t count; you can undo that '
             'any time by giving it a Line again.</p>')
        rows_html = "".join(
            f'<tr><td class="num">{ui.e(k["date"])}<br><span class="lg-muted">{ui.e(x["date"])}</span></td>'
            f'<td><b>{ui.e(k["desc"])}</b><span class="why">keep · {ui.e(k.get("account", ""))} · {"bank feed" if k.get("ext_id") else "PDF"}</span>'
            f'<span style="display:block;margin-top:4px">{ui.e(x["desc"])}</span><span class="why">leave out · {ui.e(x.get("account", ""))} · {"bank feed" if x.get("ext_id") else "PDF"}</span></td>'
            f'<td class="r num">{money(k["spend"], True)}</td></tr>' for k, x in dups)
        html(f'<div class="lg-scroll"><table class="lg-table"><tbody>{rows_html}</tbody></table></div>')
        if st.button(f"Leave out the {len(dups)} extra cop{'ies' if len(dups) != 1 else 'y'}", type="primary", key=f"dedupe-{m}"):
            update_txns({x["id"]: {"cat_override": DONT_COUNT} for _, x in dups})
            st.session_state["flash"] = f"Left out {len(dups)} duplicate charge{'s' if len(dups) != 1 else ''}. Each is now under Not counted as 🚫 Don't count."
            st.rerun()


def page_budget(L: Ledger, m: str, person: str = "zuha"):
    """Manage → Budget lines: edit amounts, sections and owners; rename; add."""
    html(f'<div class="lg-h2" style="margin-top:4px">Budget lines, {ui.e(month_label(m))}</div>')
    t_edit = st.container()
    own = m in L.plan["byMonth"]
    rows = L.budget_rows(m)
    SEC_LABEL = {k: l for k, l in SECTIONS}
    SEC_KEY = {l: k for k, l in SECTIONS}
    NOT_ON = "Not in the budget"

    exp = t_edit
    exp.markdown("**Edit budget lines: amount, section, whose**")
    exp.caption((f"{month_label(m)} has its own plan from your budget sheet; amount changes apply to this month only."
                 if own else f"This month uses your standard plan; amount changes apply from {month_label(m)} on. Earlier months keep their budgets.")
                + " Section and whose apply to every month. Set an amount to 0 to take a line off this month's budget.")
    df = pd.DataFrame([{
        "Section": SEC_LABEL.get(L.plan["groups"].get(r["cat"]), NOT_ON), "Line": r["cat"],
        "Whose": WHO_NAME.get(r["owner"], "") if r["owner"] else "", "Budget": r["planned"], "Spent": money(r["all"]),
    } for r in rows], columns=["Section", "Line", "Whose", "Budget", "Spent"])
    if not df.empty:
        edited = exp.data_editor(df, hide_index=True, width="stretch", key=ek(f"bud-{m}"),
                                 column_config={"Section": st.column_config.SelectboxColumn(options=[l for _, l in SECTIONS] + [NOT_ON]),
                                                "Line": st.column_config.TextColumn(disabled=True),
                                                "Whose": st.column_config.SelectboxColumn(options=WHO_OPTS),
                                                "Budget": st.column_config.NumberColumn(format="$%.0f", min_value=0),
                                                "Spent": st.column_config.TextColumn(disabled=True)})
        if exp.button("Save budget changes", type="primary", key="bud-save"):
            _, LL = fresh()
            plan, rules = LL.plan, LL.rules
            if not own:
                keep_past_plans(plan, LL.months(), m)
            tgt = plan["byMonth"][m] if own else plan["budgets"]
            for _, r in edited.iterrows():
                line = r["Line"]
                v = float(r["Budget"] or 0)
                if v:
                    tgt[line] = v
                else:
                    tgt.pop(line, None)
                if r["Section"] in SEC_KEY:
                    plan["groups"][line] = SEC_KEY[r["Section"]]
                else:
                    plan["groups"].pop(line, None)
                who = WHO_KEY.get(r["Whose"] or "")
                if who:
                    rules["category"][line] = who
                else:
                    rules["category"].pop(line, None)
            save_config("plan", plan)
            save_config("rules", rules)
            st.session_state["bud-flash"] = "Budget saved."
            st.rerun()

    with t_edit, st.expander("✎ Rename a line, or send a merchant's charges to it"):
        with st.form("rename-line"):
            cur_lines = [l for l in L.budget_lines() if not L.is_excluded(l)]
            c1, c2 = st.columns(2)
            old = c1.selectbox("Line", cur_lines)
            new = c2.text_input("New name (leave blank to keep the name)")
            match = st.text_input("Charges whose description contains (optional)", placeholder="e.g. montessori haven",
                                  help="Every charge with these words goes to this line, in all months, unless you picked a line for that charge by hand.")
            ok_r = st.form_submit_button("Save", type="primary")
        if ok_r:
            new = (new or "").strip()
            existing = {x.lower() for x in L.budget_lines()} | {x.lower() for x in L.plan["groups"]}
            if new and new.lower() != old.lower() and new.lower() in existing:
                st.error(f"There's already a line called “{new}”.")
            elif new and L.is_excluded(new):
                st.error("That name looks like a transfer or payment, which isn't counted as spending. Pick another name.")
            elif not new and not match.strip():
                st.error("Type a new name, or words to match, or both.")
            else:
                d0, LL = fresh()
                plan, rules, projects = LL.plan, LL.rules, LL.projects
                target = new or old
                changes = rename_line(plan, rules, projects, d0["txns"], old, new) if new and new != old else {}
                msg = [f"Renamed “{old}” to “{new}” everywhere"] if changes is not None and new and new != old else []
                words = " ".join(match.lower().split())
                if words:
                    pat = r"\s*".join(re.escape(w) for w in words.split())
                    rules["patcat"] = [r for r in rules.get("patcat") or [] if r.get("match") != pat] + \
                                      [{"match": pat, "cat": target, "label": match.strip().title()}]
                    msg.append(f"charges containing “{match.strip()}” now go to {target}")
                save_config("plan", plan)
                save_config("rules", rules)
                save_config("projects", projects)
                if changes:
                    update_txns(changes)
                flash = "; ".join(msg)
                st.session_state["bud-flash"] = flash[:1].upper() + flash[1:] + "."
                st.rerun()

    with t_edit, st.expander("＋ Add a budget line"):
        with st.form("add-line", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Name", placeholder="e.g. Gym, Car maintenance, Gifts")
            amt = c2.number_input("Monthly amount", min_value=0.0, step=25.0, format="%.2f")
            c3, c4, c5 = st.columns(3)
            sec = c3.selectbox("Section", [l for _, l in SECTIONS], index=0)
            whose = c4.selectbox("Whose", ["🟡 Shared (50:50)", "🟣 Zuha", "🔵 Aneeq"], index=0,
                                 help="Extras lines are shared; Regulars lines usually belong to one of you")
            when = c5.selectbox("Applies", [f"From {month_label(m)} on", f"Only {month_label(m)}"])
            ok = st.form_submit_button("Add line", type="primary")
        if ok:
            name = name.strip()
            existing = {x.lower() for x in L.budget_lines()} | {x.lower() for x in L.plan["groups"]}
            if not name:
                st.error("Give the line a name.")
            elif name.lower() in existing:
                st.error(f"There's already a line called “{name}”. Change its amount in Edit budget lines instead.")
            elif L.is_excluded(name):
                st.error("That name looks like a transfer or payment, which isn't counted as spending. Pick another name.")
            else:
                _, LL = fresh()
                plan, rules = LL.plan, LL.rules
                if when.startswith("Only"):
                    if m not in plan["byMonth"]:
                        plan["byMonth"][m] = dict(plan["budgets"])
                    plan["byMonth"][m][name] = float(amt)
                else:
                    keep_past_plans(plan, LL.months(), m)
                    plan["budgets"][name] = float(amt)
                    for k in plan["byMonth"]:
                        if k >= m:
                            plan["byMonth"][k][name] = float(amt)
                plan["groups"][name] = SEC_KEY[sec]
                rules["category"][name] = {"🟡 Shared (50:50)": "shared", "🟣 Zuha": "zuha", "🔵 Aneeq": "aneeq"}[whose]
                save_config("plan", plan)
                save_config("rules", rules)
                st.session_state["bud-flash"] = (f"Added “{name}” ({ui.m(amt)}/month, {sec}). Charges can be put on it from the "
                                                 "This month (open the line).")
                st.rerun()
    if st.session_state.get("bud-flash"):
        st.success(st.session_state.pop("bud-flash"))
    with st.expander("Budget check by person"):
        names = {"zuha": "🟣 Zuha", "aneeq": "🔵 Aneeq"}
        who_label = st.segmented_control("Person", list(names.values()), default=names.get(person, names["zuha"]),
                                         key="budget-person", label_visibility="collapsed") or names.get(person, names["zuha"])
        who = next(k for k, v in names.items() if v == who_label)
        html(ui.person_budget(L, m, who))
    with st.expander("Detail: by section and account"):
        html(ui.sections(L, m))


def plain_why(L: Ledger, t: dict, line: str, who: str | None, why: str) -> str:
    """Why a charge sits where it does, in plain words."""
    name = PEOPLE.get(who or "", "")
    bits = []
    if t.get("cat_override"):
        bits.append(f"You put this charge on {line}")
    elif L.learned(t).get("line"):
        bits.append(f"{line}: remembered for this store")
    elif L.pat_cat(t):
        bits.append(f"{line}: store rule")
    if not who:
        bits.append("No person yet: pick one under Who")
    elif why == "line owner":
        owner = L.rules["category"].get(line)
        bits.append(f"Shared line: half each" if owner == "shared" else f"Counts toward {name} because {line} is {name}'s line")
    elif why == "this transaction only":
        bits.append(f"Counts toward {name}: you set this charge")
    elif why == "remembered for this merchant":
        bits.append(f"Counts toward {name}: remembered for this store")
    elif why == "merchant rule":
        bits.append(f"Counts toward {name}: store rule")
    elif why == "account rule":
        bits.append(f"Counts toward {name}: everything on this account does")
    elif why == "paid from their account":
        bits.append(f"Counts toward {name}: paid from {name}'s account")
    return " · ".join(bits)


def tx_records(L: Ledger, txns: list[dict]) -> list[dict]:
    """One editable row per charge (as stored), with what the app currently does with it."""
    proj_label = {p["id"]: "★ " + p["name"] for p in L.projects}
    budget_set = set(L.budget_lines())
    out = []
    for t in sorted(txns, key=lambda t: t["date"], reverse=True):
        cb, pj, c = L.contrib_of(t), L.proj_of(t), L.cat_of(t)
        sp = L.split_parts(t)
        ex = L.is_excluded(c) and not cb and not pj
        who, why = L.resolve(t)
        cpu = L.card_payment_unmatched(t)
        if cpu:
            status = ("Card payment, but no card in the ledger shows it arriving, so the card's purchases aren't counted anywhere. "
                      "Add that card's statements, or set a Line to count the payment as spending (🚫 Don't count to dismiss).")
        elif cb:
            to = "Zuha" if cb["from"] == "aneeq" else "Aneeq"
            status = f"Money {PEOPLE[cb['from']]} sent {to}" + (f" for {pj['name']}" if pj else f" for {t['for_line']}" if t.get("for_line") else "") + " · counted in Settle up" + (" · Zuha's income" if t.get("income") else "")
        elif pj:
            status = f"Big expense: {pj['name']}"
        elif sp and L.hand_split(t):
            status = "Split by hand: " + " · ".join(f"{L.part_label(x)} {ui.m(x['spend'], True)}" for x in sp) + " (change it under Split a charge, or set a Line to undo)"
        elif sp:
            status = "Split: " + " · ".join(f"{L.part_label(x)} {ui.m(x['spend'], True)}" for x in sp) + " (set a Line to override)"
        elif ex and L.not_settle_rule(t) and not t.get("cat_override"):
            x = L.not_settle_rule(t)
            status = f"Not counted in Settle up: {ui.m(x['amount'])} from Aneeq" + (f" for {x['label']}" if x.get("label") else "")
        elif L.is_loan(t):
            his_side = L.payer_of(t) == "aneeq"
            lent = (t["spend"] < 0) if his_side else (t["spend"] > 0)
            status = (f"Loan: {'Zuha lent Aneeq' if lent else 'Aneeq paid back'} {ui.m(abs(t['spend']), True)} · tracked under Settle up → Loan, "
                      "not in the monthly dues" + (" (counted once, from Zuha's copy of this transfer)" if his_side and t["id"] not in L._loan_map()["aneeq_only"] else ""))
        elif c == MONEY_IN:
            status = ("Money in, not sorted yet: it doesn't lower spending until you say what it is. A refund? Set its Line. "
                      "Pay or other income? Tick it on the Income tab. Neither? 🚫 Don't count.")
        elif ex and t.get("income"):
            status = "Not spending: marked Zuha's income · doesn't pay down what Aneeq owes"
        elif ex and t.get("not_between"):
            status = "Not spending: marked Not between us" + (f" ({c})" if c else "") + " · set What is this money? to Money between you to count it in Settle up"
        elif ex and L.never_spending(t) and not t.get("cat_override"):
            d = t.get("desc") or ""
            status = ("Not spending: money between you, already counted from Zuha's side" if L.payer_of(t) == "aneeq" and L.never_spending(t) == "Transfer" and ("zuha" in d.lower() or "shaikh" in d.lower())
                      else "Not spending: paying off a card (its charges are already counted)" if L.never_spending(t) == "Credit Card Payment"
                      else "Income: counted on the Income tab, not as spending" if L.never_spending(t) == "Income"
                      else "Not spending: moving money between your own accounts")
        elif ex:
            status = "Not spending"
        else:
            status = plain_why(L, t, c, who, why)
        spread = L.months_paid_for(t)
        if spread:
            status += " · pays for " + ", ".join(f"{month_label(mo).split()[0]} {ui.m(a)}" for mo, a in spread)
        orig = L.refund_matches().get(t["id"]) if t["spend"] < 0 else None
        if orig:
            status = f"Refund of the {orig['date']} charge · counts in {month_label(L.month_of(orig))} · " + status
        elif L.shifted(t):
            status = f"Counts in {month_label(L.month_of(t))} (billed for next month) · " + status
        # Note: only what's unusual about a charge, for the lists inside each budget line
        note = []
        if sp:
            note.append(("Split by hand: " if L.hand_split(t) else "Split: ") + ", ".join(f"{L.part_label(x)} {ui.m(x['spend'])}" for x in sp))
        if spread:
            note.append("Covers " + ", ".join(f"{month_label(mo).split()[0]} {ui.m(a)}" for mo, a in spread))
        if orig:
            note.append(f"Refund of the {orig['date']} charge")
        elif L.shifted(t):
            note.append(f"Counts in {month_label(L.month_of(t))}")
        if t.get("cat_override") and t.get("cat_override") != DONT_COUNT:
            note.append("You moved it to this line")
        if t.get("person") and who:
            note.append(f"You set it to count toward {PEOPLE.get(who, who)}")
        elif not who and not (cb or pj or ex):
            note.append("Pick a person under Who")
        line_val = proj_label.get(pj["id"]) if pj else ((t.get("for_line") or NO_LINE) if cb else (NO_LINE if sp else c))
        if t.get("cat_override") == DONT_COUNT:
            line_val, status = "🚫 " + DONT_COUNT, "Not counted (you chose this) · set a Line to count it again"
        hp = bool(sp) and any(L.proj_of(x) for x in sp)
        out.append({"id": t["id"], "t": t, "c": c, "flags": {"mi": c == MONEY_IN and not cb and not pj, "cpu": cpu, "cb": bool(cb), "pj": bool(pj), "ex": ex, "sp": bool(sp), "hp": hp, "who": who,
                                                              "nib": not (ex or cb or pj or sp) and c not in budget_set},
                    "rec": {"Date": t["date"], "Merchant": t["desc"], "Paid from": PAID_NAME.get(L.payer_of(t) or "", "⚪ not set"),
                            "Amount": t["spend"], "Line": line_val,
                            "Who": (WHO_NAME.get(who, UNSET) if who else UNSET) if not (pj or cb or ex) else NO_ITEM,
                            "Item": t.get("proj_item") or NO_ITEM, "Apply to": APPLY_ALL,
                            "What is this money?": (MONEY_LOAN if L.is_loan(t) else MONEY_INCOME if t.get("income") else MONEY_NOT if t.get("not_between")
                                                    else MONEY_BETWEEN if cb else NO_ITEM),
                            "Why": status, "Note": "; ".join(note)}})
    return out


def page_transactions(L: Ledger, m: str, person: str):
    html(f'<div class="lg-h2" style="margin-top:4px">Fix a charge, {ui.e(month_label(m))}</div>')
    show = st.radio("Show", ["All", "Not in budget", "Needs a person", "Big expenses", "Money between you", "Not spending"],
                    horizontal=True, key="txfilter")
    q = st.text_input("Search merchant, line or account", key="txsearch").lower()
    deds = L.deduction_txns(m) if L.month_txns(m, with_deductions=False) else []
    if deds:
        html('<p class="lg-note" style="margin:0 0 8px">Also counted this month, without a statement: '
             + " · ".join(f'{ui.e(t["desc"])} {ui.m(t["spend"])}' for t in deds) + '. Change these in Rules → Taken from pay.</p>')
    rows = []
    for r in tx_records(L, L.month_txns(m, with_deductions=False, split=False)):
        f, t = r["flags"], r["t"]
        keep = {"Needs a person": not (f["who"] or f["ex"] or f["cb"] or f["pj"]), "All": True, "Big expenses": f["pj"] and not f["cb"],
                "Not in budget": f["nib"], "Money between you": f["cb"], "Not spending": f["ex"]}[show]
        if keep and not (q and q not in f"{t['desc']} {r['c']} {t.get('account','')}".lower()):
            rows.append(r)
    if not rows:
        st.info("Nothing here.")
        return
    html('<p class="lg-note" style="margin:0 0 8px">Change a charge&#39;s <b>Line</b> or <b>Who</b> and press Save. '
         'Choose ★ in Line to put a charge under a big expense.</p>')
    tx_editor(L, m, rows, key=f"tx-{m}-{show}-{q}", save_key="save-tx")
    html('<p class="lg-note" style="margin:6px 0">Changes are remembered for the merchant: this month, later months and future statements. '
         'Earlier months keep what they had. To forget a remembered choice, set Line to — or Who to ⚪ Not set. '
         'Set <b>Apply to</b> to Just this charge for a one-off exception.</p>')
    if st.session_state.get("flash"):
        st.success(st.session_state.pop("flash"))


def tx_editor(L: Ledger, m: str, rows: list[dict], key: str, save_key: str, compact: bool = False, in_line: bool = False):
    """The editable charges table and its Save button."""
    proj_label = {p["id"]: "★ " + p["name"] for p in L.projects}
    label_proj = {v: k for k, v in proj_label.items()}
    line_opts = [NO_LINE] + L.all_categories(m) + list(proj_label.values()) + ["🚫 " + DONT_COUNT]
    items = sorted({i["name"] for p in L.projects for i in p.get("items") or []})
    ids = [r["id"] for r in rows]
    df = pd.DataFrame([r["rec"] for r in rows])
    cols = {
        "Date": st.column_config.TextColumn(disabled=True, width="small"),
        "Merchant": st.column_config.TextColumn(disabled=True, width="medium"),
        "Paid from": st.column_config.TextColumn(disabled=True, width="small"),
        "Amount": st.column_config.NumberColumn(format="dollar", disabled=True, width="small"),
        "Line": st.column_config.SelectboxColumn(options=line_opts, help="Budget line, ★ a big expense, or 🚫 Don't count"),
        "Who": st.column_config.SelectboxColumn(options=[UNSET] + WHO_OPTS[1:] + [NO_ITEM], help="Whose budget this counts toward"),
        "Item": st.column_config.SelectboxColumn(options=[NO_ITEM] + items, help="Big-expense item"),
        "Apply to": st.column_config.SelectboxColumn(options=[APPLY_ALL, APPLY_ONE], width="medium", required=True,
                                                     help="Every charge from this merchant: your change is remembered and applies to its other charges "
                                                          "too, from this month on. Just this charge: only this row changes."),
        "What is this money?": st.column_config.SelectboxColumn(
            options=[NO_ITEM, MONEY_BETWEEN, MONEY_INCOME, MONEY_NOT, MONEY_LOAN], width="medium",
            help="Money between you counts in Settle up. Zuha's income (e.g. a tax refund Aneeq passed on) and Not between us "
                 "(e.g. a payment that just mentions Wells Fargo) never count in Settle up. Loan: money Zuha lent Aneeq, or him "
                 "paying it back; tracked on its own on Settle up, not in the monthly dues."),
        "Why": st.column_config.TextColumn(disabled=True, width="large", help="Why this charge is here and who it counts toward"),
        "Note": st.column_config.TextColumn(disabled=True, width="large", help="Anything unusual about this charge")}
    order = list(df.columns)
    if compact:
        order = ["Date", "Merchant", "Amount", "Paid from", "Line", "Who", "Apply to", "Why"] + (["Note"] if in_line else [])
    else:
        order = [c for c in order if c != "Note"]
    edited = st.data_editor(df, hide_index=True, width="stretch", key=ek(key), column_config=cols, column_order=order)
    if st.button("Save changes", type="primary", key=save_key):
        changes: dict[str, dict] = {}
        learn: dict[str, dict] = {}
        byid = {t["id"]: t for t in L.txns}
        for i, (_, new) in enumerate(edited.iterrows()):
            old, t = df.iloc[i], byid[ids[i]]
            ch = {}
            cb = L.contrib_of(t)
            key = learn_key(t["desc"])
            once = new.get("Apply to") == APPLY_ONE
            if new["Line"] != old["Line"] and t.get("parts"):
                ch["parts"] = None  # a Line chosen for the whole charge replaces its hand split
            if new["Line"] != old["Line"] and new["Line"] == "🚫 " + DONT_COUNT:
                ch["cat_override"] = DONT_COUNT   # always just this charge
                ch["project"] = "none" if L.proj_of({**t, "project": None}) else None
            elif new["Line"] != old["Line"] and new["Line"]:
                if new["Line"] == NO_LINE:
                    if cb:
                        ch["for_line"] = None
                    elif once:
                        ch["cat_override"] = None
                        ch["project"] = None
                    else:
                        learn.setdefault(key, {}).update(line=DROP, project=DROP)
                        ch["cat_override"] = None
                        ch["project"] = None
                elif new["Line"] in label_proj:
                    if cb or once:
                        ch["project"] = label_proj[new["Line"]]
                        if cb:
                            ch["for_line"] = None
                    else:
                        learn.setdefault(key, {}).update(project=label_proj[new["Line"]], line=DROP)
                        ch["project"] = None
                        ch["cat_override"] = None
                else:
                    ch["proj_item"] = None
                    if cb:
                        ch["for_line"] = new["Line"]
                    elif once:
                        ch["cat_override"] = new["Line"]
                        ch["project"] = "none" if L.proj_of({**t, "project": None}) else None
                    else:
                        learn.setdefault(key, {}).update(line=new["Line"], project=DROP)
                        ch["cat_override"] = None
                        ch["project"] = None
            if new["Who"] != old["Who"] and not cb and new["Who"] != NO_ITEM:
                who = WHO_KEY.get(new["Who"] or "") if new["Who"] != UNSET else None
                if once:
                    ch["person"] = who
                else:
                    learn.setdefault(key, {})["who"] = who if who else DROP
                    ch["person"] = None
            kind_new, kind_old = new.get("What is this money?") or NO_ITEM, old.get("What is this money?") or NO_ITEM
            if kind_new != kind_old:
                ch["income"] = "1" if kind_new == MONEY_INCOME else None
                ch["not_between"] = "1" if kind_new == MONEY_NOT else None
                ch["loan"] = "1" if kind_new == MONEY_LOAN else None
            if (new["Item"] or NO_ITEM) != (old["Item"] or NO_ITEM):
                ch["proj_item"] = None if new["Item"] in (None, "", NO_ITEM) else new["Item"]
            if ch:
                changes[t["id"]] = ch
        if changes:
            update_txns(changes)
        n = remember_choices(learn, m) if learn else 0
        if learn or changes:
            st.session_state["flash"] = (f"Saved. Remembered choices updated for {len(learn)} merchant{'s' if len(learn) != 1 else ''}; "
                                         "they apply to future statements too."
                                         if learn else f"Saved {len(changes)} change{'s' if len(changes) != 1 else ''} to just those charges.")
            st.rerun()


def split_panel(L: Ledger, m: str, among: list[dict] | None = None):
    """Split one charge by hand: each amount goes to a budget line or a ★ big expense. `among`: the charges to pick from."""
    html('<p class="lg-note" style="margin:0 0 8px">Pick the charge, then say where each part of it goes: a budget line, or a '
         '★ big expense (even one planned for later). Anything you don&#39;t split stays where the charge was.</p>')
    cands = sorted([t for t in (among if among is not None else L.month_txns(m, with_deductions=False, split=False))
                    if not t.get("synthetic") and abs(t.get("spend", 0)) >= 1 and t.get("cat_override") != DONT_COUNT],
                   key=lambda t: (-abs(t["spend"]), t["date"]))
    if not cands:
        html('<p class="lg-note">No charges this month.</p>')
        return
    label = lambda t: f"{t['date']} · {t['desc'][:60]} · {money(t['spend'], True)}" + (" · split" if L.hand_split(t) else "")
    pick = st.selectbox("Charge", range(len(cands)), format_func=lambda i: label(cands[i]), key=f"split-pick-{m}")
    t = cands[pick]
    proj_label = {p["id"]: "★ " + p["name"] for p in L.projects}
    label_proj = {v: k for k, v in proj_label.items()}
    opts = L.all_categories(m) + list(proj_label.values())
    cur = L.hand_split(t)
    df = pd.DataFrame([{"Amount": abs(x["amt"]), "Goes to": proj_label.get(x.get("project")) or x.get("line")} for x in cur]
                      or [{"Amount": None, "Goes to": None}], columns=["Amount", "Goes to"])
    ed = st.data_editor(df, hide_index=True, width="stretch", num_rows="dynamic", key=ek(f"split-ed-{t['id']}"),
                        column_config={"Amount": st.column_config.NumberColumn(format="dollar", min_value=0.0),
                                       "Goes to": st.column_config.SelectboxColumn(options=opts, help="Budget line or ★ big expense")})
    rows = [(float(r["Amount"]), r["Goes to"]) for _, r in ed.iterrows()
            if r.get("Goes to") and pd.notna(r.get("Amount")) and float(r["Amount"]) > 0]
    total, left = abs(t["spend"]), abs(t["spend"]) - sum(a for a, _ in rows)
    if left < -.005:
        st.error(f"The parts add up to {money(total - left, True)}, more than the charge's {money(total, True)}.")
    else:
        st.caption(f"Charge {money(total, True)} · split {money(total - left, True)}"
                   + (f" · {money(left, True)} stays where it was" if left >= .005 else " · all of it"))
    c1, c2 = st.columns(2)
    if c1.button("Save split", type="primary", key=f"split-save-{t['id']}", disabled=left < -.005 or not rows):
        spec = [{"amt": round(a, 2), **({"project": label_proj[g]} if g in label_proj else {"line": g})} for a, g in rows]
        update_txns({t["id"]: {"parts": json.dumps(spec)}})
        st.session_state["flash"] = f"Split saved: {t['desc'][:40]} · " + ", ".join(f"{g} {money(a)}" for a, g in rows) + "."
        st.rerun()
    if cur and c2.button("Undo split", key=f"split-undo-{t['id']}"):
        update_txns({t["id"]: {"parts": None}})
        st.session_state["flash"] = f"Split removed: {t['desc'][:40]} counts as one charge again."
        st.rerun()


def page_unbudgeted(L: Ledger, m: str | None):
    """Counted spending that isn't on any budget line, with a way to put each charge on one."""
    html('<div class="lg-h2" style="margin-top:4px">Not in the budget</div>'
         '<p class="lg-note" style="margin:0 0 10px">Spending that doesn&#39;t fall on any line of your budget sheet '
         '(e.g. Other, Subscriptions, Charity). Pick a budget line under <b>Assign to</b> and press Save.</p>')
    budget_lines = [l for l in L.budget_lines() if not L.is_excluded(l)]
    scope = st.radio("Show", [f"{month_label(m)}" if m else "This month", "All months"], horizontal=True, key="nib-scope")
    months = L.months() if scope == "All months" or not m else [m]
    rows = []
    for mo in months:
        for t in L.month_txns(mo, with_deductions=False):
            if L.contrib_of(t) or L.proj_of(t):
                continue
            c = L.cat_of(t)
            if L.is_excluded(c) or c in budget_lines:
                continue
            rows.append((t, c))
    rows.sort(key=lambda x: x[0]["date"], reverse=True)
    if not rows:
        st.success("Everything counted as spending is on a budget line.")
        return
    total = sum(t["spend"] for t, _ in rows)
    by_cat: dict[str, float] = {}
    by_who: dict[str, float] = {}
    for t, c in rows:
        by_cat[c] = by_cat.get(c, 0) + t["spend"]
        w = L.payer_of(t) or "unset"
        by_who[w] = by_who.get(w, 0) + t["spend"]
    chips = " · ".join(f'{ui.e(c)} <b class="num">{ui.m(v)}</b>' for c, v in sorted(by_cat.items(), key=lambda x: -x[1]))
    paid = " · ".join(f'<span class="dot d-{w}"></span>{ {"zuha": "Zuha", "aneeq": "Aneeq", "shared": "Joint"}.get(w, "Payer not set") } <b class="num">{ui.m(v)}</b>'
                      for w, v in sorted(by_who.items(), key=lambda x: -x[1]))
    html(f'<div class="lg-summary" style="grid-template-columns:minmax(0,1fr) minmax(0,2fr)">'
         f'<div><span class="lg-eyebrow">Not in the budget</span><span class="big num">{ui.m(total)}</span>'
         f'<span class="lg-muted" style="font-size:13px">{len(rows)} charge{"s" if len(rows) != 1 else ""}</span></div>'
         f'<div><span class="lg-eyebrow">By category</span><span style="font-size:14px">{chips}</span>'
         f'<span class="lg-eyebrow" style="margin-top:6px">Paid from</span><span style="font-size:14px">{paid}</span></div></div>')

    KEEP = "— keep as is —"
    df = pd.DataFrame([{"Date": t["date"], "Merchant": t["desc"], "Amount": t["spend"],
                        "Paid from": PAID_NAME.get(L.payer_of(t) or "", UNSET), "Account": t.get("account", ""),
                        "Category now": c, "Assign to": KEEP, "Apply to": APPLY_ALL} for t, c in rows])
    ids = [t["id"] for t, _ in rows]
    ed = st.data_editor(df, hide_index=True, width="stretch", key=ek(f"nib-{scope}-{m}"),
                        column_config={"Date": st.column_config.TextColumn(disabled=True, width="small"),
                                       "Merchant": st.column_config.TextColumn(disabled=True, width="medium"),
                                       "Amount": st.column_config.NumberColumn(format="dollar", disabled=True, width="small"),
                                       "Paid from": st.column_config.TextColumn(disabled=True, width="small"),
                                       "Account": st.column_config.TextColumn(disabled=True),
                                       "Category now": st.column_config.TextColumn(disabled=True),
                                       "Assign to": st.column_config.SelectboxColumn(options=[KEEP] + budget_lines, help="A line from your budget sheet"),
                                       "Apply to": st.column_config.SelectboxColumn(options=[APPLY_ALL, APPLY_ONE], required=True, width="medium",
                                                                                    help="Every charge from this merchant is remembered from this month on; Just this charge is a one-off.")})
    html('<p class="lg-note" style="margin:6px 0">Assignments are remembered for the merchant from this month on and for future statements; '
         'earlier months keep what they had. Set <b>Apply to</b> to Just this charge for a one-off.</p>')
    if st.button("Save assignments", type="primary", key="nib-save"):
        byid = {t["id"]: t for t in L.txns}
        learn, changes = {}, {}
        for i, (_, r) in enumerate(ed.iterrows()):
            if r["Assign to"] in (None, "", KEEP):
                continue
            t = byid[ids[i]]
            if r.get("Apply to") == APPLY_ONE:
                changes[t["id"]] = {"cat_override": r["Assign to"]}
            else:
                learn.setdefault(learn_key(t["desc"]), {}).update(line=r["Assign to"], project=DROP)
                if t.get("cat_override"):
                    changes[t["id"]] = {"cat_override": None}
        if changes:
            update_txns(changes)
        start = m if (m and scope != "All months") else (min(L.months()) if L.months() else "0000-00")
        n = remember_choices(learn, start) if learn else 0
        if learn or changes:
            st.session_state["nib-flash"] = (f"Assigned and remembered for {len(learn)} merchant{'s' if len(learn) != 1 else ''}; future statements will follow it."
                                             if learn else f"Assigned {len(changes)} charge{'s' if len(changes) != 1 else ''}.")
            st.rerun()
    if st.session_state.get("nib-flash"):
        st.success(st.session_state.pop("nib-flash"))


def page_fund(L: Ledger, m: str | None = None):
    """The big-ticket planner: where the fund stands, when it's back to $0, and when each planned expense fits."""
    html(ui.fund_planner(L, m))
    if m:
        close_month_toggle(L, m, f"close-big-{m}")
    with st.expander("Month by month"):
        html(ui.fund_panel(L, m, table_only=True))
    with st.expander("Edit planned big expenses: estimates, items, splits, add new"):
        page_projects(L)
    with st.expander("Fund settings: monthly amount, start, top-ups, closed months"):
        fs = L.fund_settings()
        c0, c1, c2 = st.columns(3)
        monthly = c0.number_input("Goes in every month", value=float(fs["monthly"] or 0), step=50.0, key="f-monthly",
                                  help="Default: the standard Extras budget. One-off amounts in the budget sheet don't count as money in.")
        start = c1.text_input("Fund starts (YYYY-MM)", value=fs["start"], key="f-start")
        opening = c2.number_input("Balance at the start", value=float(fs["opening"] or 0), step=50.0, key="f-open")
        st.markdown("**Top-ups** (money put into the fund from outside the monthly budget, e.g. Aneeq's Roth). Leave Month blank for planned ones; they count in the outlook only.")
        tdf = pd.DataFrame([{"Month": t.get("month") or "", "Whose money": {"zuha": "🟣 Zuha", "aneeq": "🔵 Aneeq"}.get(t.get("who"), ""),
                             "Amount": float(t.get("amount") or 0), "Note": t.get("note", "")} for t in fs["topups"]],
                           columns=["Month", "Whose money", "Amount", "Note"])
        ted = st.data_editor(tdf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("f-tops"),
                             column_config={"Month": st.column_config.TextColumn(help="YYYY-MM, or blank if not yet received"),
                                            "Whose money": st.column_config.SelectboxColumn(options=["🟣 Zuha", "🔵 Aneeq"]),
                                            "Amount": st.column_config.NumberColumn(format="$%.2f")})
        closed = st.multiselect("Months closed early (past months close on their own)", L.months(), default=[x for x in fs["closed"] if x in L.months()],
                                format_func=month_label, key="f-closed")
        if st.button("Save fund settings", type="primary", key="f-save"):
            import re as _re
            if not _re.fullmatch(r"\d{4}-\d{2}", start.strip()):
                st.error("Start month must look like 2026-09.")
            else:
                std = sum(float(v or 0) for c, v in L.plan["budgets"].items() if L.plan["groups"].get(c) == DEFAULT_SECTION and not L.is_excluded(c))
                save_config("fund", {"start": start.strip(), "opening": float(opening or 0), "closed": sorted(closed), "open": fs.get("open") or [],
                                     **({"monthly": float(monthly)} if abs(float(monthly) - std) >= .5 else {}),
                                     "topups": [{"month": str(r["Month"] or "").strip(), "who": {"🟣 Zuha": "zuha", "🔵 Aneeq": "aneeq"}.get(r["Whose money"]),
                                                 "amount": float(r["Amount"] or 0), "note": str(r["Note"] or "")}
                                                for _, r in ted.iterrows() if float(r["Amount"] or 0)]})
                st.success("Saved.")
                st.rerun()



def page_projects(L: Ledger):
    """Manage → Big expenses: estimates, items, splits; add a new one."""
    html('<div class="lg-h2" style="margin-top:4px">Big expenses</div><p class="lg-note" style="margin:0 0 12px">Paid from the big-ticket fund and split 50:50 unless you change it. '
         'Tag a charge to one on This month by choosing ★ in its Line column.</p>')
    for p in L.projects:
        stt = L.proj_stats(p)
        html(ui.big_card(L, p))
        with st.expander(f"Edit {p['name']}"):

            items = pd.DataFrame([{"Item": i["name"], "Whose": WHO_NAME.get(i.get("who"), "") if i.get("who") else "",
                                   "Estimated": float(i.get("est") or 0), "Spent so far": stt["by_item"].get(i["name"], 0.0)}
                                  for i in p.get("items") or []], columns=["Item", "Whose", "Estimated", "Spent so far"])
            ed = st.data_editor(items[["Item", "Whose", "Estimated"]], hide_index=True, width="stretch", num_rows="dynamic", key=ek(f"items-{p['id']}"),
                                column_config={"Whose": st.column_config.SelectboxColumn(options=WHO_OPTS, help="Blank = project split"),
                                               "Estimated": st.column_config.NumberColumn(format="$%.0f")})

            c1, c2, c3 = st.columns(3)
            split_opts = {"50:50": "even", "Custom": "custom", "All Zuha": "zuha", "All Aneeq": "aneeq"}
            cur_split = p.get("split") if p.get("split") in split_opts.values() else "even"
            split = c1.selectbox("Split", list(split_opts), index=list(split_opts.values()).index(cur_split), key=f"split-{p['id']}")
            zpct = c3.number_input("Zuha's share %", min_value=0, max_value=100, value=int(float(p.get("zuha_pct") or 50)),
                                   key=f"zpct-{p['id']}", disabled=split_opts[split] != "custom")
            sec_names = [l for _, l in SECTIONS]
            cur = next((l for k, l in SECTIONS if k == (p.get("section") or DEFAULT_SECTION)), "Extras")
            sec = c2.selectbox("Counts under", sec_names, index=sec_names.index(cur), key=f"sec-{p['id']}")
            if st.button("Save changes", key=f"save-{p['id']}", type="primary"):
                projects = fresh()[1].projects
                tgt = next(x for x in projects if x["id"] == p["id"])
                tgt["items"] = [{"name": str(r["Item"]), "est": float(r["Estimated"] or 0),
                                 **({"who": WHO_KEY[r["Whose"]]} if r.get("Whose") else {})}
                                for _, r in ed.iterrows() if str(r["Item"] or "").strip()]
                tgt["split"] = split_opts[split]
                if split_opts[split] == "custom":
                    tgt["zuha_pct"] = int(zpct)
                else:
                    tgt.pop("zuha_pct", None)
                tgt["section"] = next(k for k, l in SECTIONS if l == sec)
                save_config("projects", projects)
                st.success("Saved.")
                st.rerun()

    with st.form("new-project", clear_on_submit=True):
        name = st.text_input("New big expense")
        if st.form_submit_button("Add big expense") and name.strip():
            projects = fresh()[1].projects
            pid = "-".join(w for w in "".join(ch.lower() if ch.isalnum() else " " for ch in name).split()) or "big"
            while any(x["id"] == pid for x in projects):
                pid += "-2"
            projects.append({"id": pid, "name": name.strip(), "items": [], "funding": []})
            save_config("projects", projects)
            st.rerun()


def income_lines_table(L: Ledger, m: str):
    """Income, one line per source, laid out like the budget lines: what came in against what usually does."""
    lines = L.income_lines(m)
    if not lines:
        return
    html('<div class="lg-h2">Income lines</div><p class="lg-note" style="margin:0 0 8px">What came in this month, by source, '
         'against what usually does (the average of the last three months it came in). Wrong or missing? Fix it on the Income tab.</p>')
    dot = {"zuha": "🟣", "aneeq": "🔵", "shared": "🟡"}

    def status(x):
        u, a = x["usual"], x["amount"]
        if u is None:
            return "New this month"
        if a < .5:
            return f"Not in yet · usually {ui.m(u)}"
        if u >= 1 and abs(a - u) / u <= .05:
            return "As usual"
        return f"{ui.m(abs(a - u))} {'more' if a > u else 'less'} than usual"

    df = pd.DataFrame([{"": dot.get(x["who"], "⚪"), "Line": x["name"] + (" (taken from pay)" if x["from_pay"] and "from" not in x["name"].lower() else ""),
                        "Received": x["amount"], "Usual": ui.m(x["usual"]) if x["usual"] is not None else "–",
                        "Vs usual": min(1.5, max(0.0, x["amount"] / x["usual"])) if x["usual"] else None,
                        "Status": status(x), "Deposits": "from pay" if x["from_pay"] else str(len(x["rows"])),
                        "Whose": PEOPLE.get(x["who"], "Not set")} for x in lines])
    st.dataframe(df, hide_index=True, width="stretch",
                 column_config={"": st.column_config.TextColumn(width=30),
                                "Received": st.column_config.NumberColumn(format="dollar"),
                                "Usual": st.column_config.TextColumn(width="small"),
                                "Vs usual": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1.5, width="small"),
                                "Status": st.column_config.TextColumn(width="large")})


def page_settle(L: Ledger, m: str | None = None):
    top, rest = ui.settle(L, m, parts=True)
    html(top)
    if st.session_state.get("loan-flash"):
        st.success(st.session_state.pop("loan-flash"))
    between_tools(L, m or (L.months()[-1] if L.months() else None))
    html(rest)
    why_changed(L)


def why_changed(L: Ledger):
    """Past months are recalculated whenever a rule changes. This reruns your data with each recent change undone,
    so a balance that moved on its own can be traced to the change that moved it."""
    with st.expander("Why did a past month's amount change?"):
        st.caption("Every month is recalculated from your data each time the app opens, so a rule change can move a past "
                   "month even when you changed nothing. This reruns your data with each recent change undone and shows "
                   "which months it moved. Positive = the change raised what Aneeq owes; negative = it lowered it (or gave him credit).")
        if not st.toggle("Run the check", key="why-run"):
            return
        fmt = lambda x: (f"owes {ui.m(x, True)}" if x > 0.005 else f"credit {ui.m(-x, True)}" if x < -0.005 else "settled")
        any_moved = False
        for w in L.why_changed():
            if not w["months"]:
                continue
            any_moved = any_moved or w["key"] != "all"
            html(f'<div class="lg-h2" style="font-size:15px;margin-top:10px">{ui.e(w["label"])}</div>')
            st.dataframe(pd.DataFrame([{"Month": month_label(x["month"]), "Without this change": fmt(x["before"]),
                                        "Now": fmt(x["now"]), "Moved by": ("+" if x["diff"] > 0 else "−") + ui.m(abs(x["diff"]), True)}
                                       for x in w["months"]]), hide_index=True, width="stretch")
        if not any_moved:
            st.success("None of the recent changes moved any month. If a month still changed, it was data: a new or "
                       "edited transaction, a line or person picked, or a budget change.")


def page_income(L: Ledger, m: str | None):
    """Household income: month by month against spending, and this month's deposits to correct."""
    if not m:
        st.info("Add a statement or sync your banks to get started.")
        return
    rows = []
    for mo in reversed(L.months()):
        inc = L.income(mo)
        ok = inc["found"]
        mm = lambda x: ("−" if x < 0 else "") + ui.m(abs(x), True) if ok else "–"
        rows.append({"Month": month_label(mo), "Zuha": mm(inc["by"]["zuha"]), "Aneeq": mm(inc["by"]["aneeq"]),
                     "Income": mm(inc["total"]), "Spent": ui.m(inc["spent"], True), "Left": mm(inc["left"]),
                     "Kept": f'{inc["left"] / inc["total"] * 100:.0f}%' if ok and inc["total"] >= 1 else "–",
                     "Note": "" if ok else "No paycheck found: open the month and tick it under Income"})
    html('<div class="lg-h2" style="margin-top:4px">Income and spending, month by month</div>'
         '<p class="lg-note" style="margin:0 0 8px">Income is take-home pay as it lands in your accounts, plus what&#39;s taken from pay '
         'before it arrives (it&#39;s counted as spending, so it&#39;s added back here). Left = income − household spending. '
         'Money between you, loans, card payments and refunds are never income.</p>')
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"Kept": st.column_config.TextColumn(help="Share of income left after spending")})
    inc = L.income(m)
    html(f'<div class="lg-h2">Income in {ui.e(month_label(m))}</div><p class="lg-note" style="margin:0 0 8px">Everything that came in '
         'this month (money between you and the loan are on Settle up). Tick <b>Income</b> for what counts (pay, a tax refund, interest) '
         'and untick anything that isn&#39;t, then Save. Ticking a deposit also remembers its payer, so their deposits count by themselves '
         'from then on.</p>')
    deposits = [r["t"] for r in inc["rows"] if r["kind"] == "deposit"] + L.deposit_candidates(m)
    if deposits:
        deposits.sort(key=lambda t: (t["date"], t["id"]), reverse=True)
        df = pd.DataFrame([{"Date": t["date"], "From": t["desc"], "Into": t.get("account", ""),
                            "Whose": PEOPLE.get(L.payer_of(t) or "", "Not set"), "Amount": -t["spend"],
                            "Income": bool(L.income_of(t)),
                            "Why": (("ticked by hand" if str(t.get("is_income") or "") == "1" else
                                     f"always income: {L.income_source(t).get('label') or 'payer you ticked'}" if L.income_source(t) else
                                     "pay, refund or interest, by its description") if L.income_of(t) else "Not counted: " + L.not_income_reason(t))}
                           for t in deposits])
        ed = st.data_editor(df, hide_index=True, width="stretch", key=ek(f"income-{m}"), disabled=["Date", "From", "Into", "Whose", "Amount", "Why"],
                            column_config={"Amount": st.column_config.NumberColumn(format="dollar"),
                                           "Income": st.column_config.CheckboxColumn(help="Counts as household income")})
        if st.button("Save", type="primary", key=f"income-save-{m}"):
            changes = {t["id"]: {"is_income": "1" if bool(ed.iloc[i]["Income"]) else "0"}
                       for i, t in enumerate(deposits) if bool(ed.iloc[i]["Income"]) != bool(df.iloc[i]["Income"])}
            # remember the payer of anything ticked, so their deposits count by themselves from now on
            new_src = []
            for i, t in enumerate(deposits):
                if bool(ed.iloc[i]["Income"]) and not bool(df.iloc[i]["Income"]) and not L.income_source(t):
                    key = learn_key(t["desc"])
                    if key and key not in [x.get("label") for x in new_src]:
                        new_src.append({"match": r"\s*".join(re.escape(w) for w in key.split()), "label": key})
            if new_src:
                rules = fresh()[1].rules
                rules["income_sources"] = [*(rules.get("income_sources") or []), *new_src]
                rules["income_sources_off"] = [k for k in (rules.get("income_sources_off") or []) if k not in {x["match"] for x in new_src}]
                save_config("rules", rules)
            if changes:
                update_txns(changes)
                st.session_state["inc-flash"] = f"Saved {len(changes)} change{'s' if len(changes) != 1 else ''}."
                st.rerun()
    else:
        html('<p class="lg-note">Nothing came in from outside the two of you this month yet.</p>')
    if st.session_state.get("inc-flash"):
        st.success(st.session_state.pop("inc-flash"))
    srcs = L.income_sources()
    if srcs:
        with st.expander(f"Payers whose deposits always count as income · {len(srcs)}"):
            for j, x in enumerate(srcs):
                c1, c2 = st.columns([4, 1])
                c1.markdown(f"**{x.get('label') or x['match']}**")
                if c2.button("Forget", key=f"src-rm-{j}"):
                    rules = fresh()[1].rules
                    rules["income_sources"] = [y for y in (rules.get("income_sources") or []) if y.get("match") != x["match"]]
                    rules["income_sources_off"] = sorted(set(rules.get("income_sources_off") or []) | {x["match"]})
                    save_config("rules", rules)
                    st.rerun()
    pay = [r for r in inc["rows"] if r["kind"] == "from pay"]
    if pay:
        html('<p class="lg-note">Also counted as income, because it&#39;s taken from pay before it arrives: '
             + " · ".join(f'{ui.e(r["t"]["desc"])} {ui.m(r["amount"])}' for r in pay) + '. Change this under Rules → Taken from pay.</p>')


KIND_LABEL = {"dues": "Monthly dues", "loan": "Loan", "income": "Zuha's income", "not": "Not between us"}


def between_tools(L: Ledger, m: str | None):
    """Money between you for the month, all in one place: say what each transfer is, and it counts accordingly."""
    if not m:
        return
    html(f'<div class="lg-h2">Money between you, {ui.e(month_label(m))}</div>'
         '<p class="lg-note" style="margin:0 0 8px">Every transfer between your accounts and his this month. Set <b>Counts as</b> and Save:'
         ' <b>Monthly dues</b> pays or adds to his dues · <b>Loan</b> goes to the loan above, not the dues · <b>Zuha&#39;s income</b> is hers '
         'and doesn&#39;t pay his dues · <b>Not between us</b> isn&#39;t money between you at all.</p>')
    rows = L.between_rows(m)
    if rows:
        def direction(r):
            t = r["t"]
            out_of_hers = (t["spend"] > 0) if not r["his"] else (t["spend"] < 0)
            return "Zuha → Aneeq" if out_of_hers else "Aneeq → Zuha"
        df = pd.DataFrame([{"Date": r["t"]["date"], "Transfer": r["t"]["desc"],
                            "Account": r["t"].get("account", "") + (" (Aneeq's copy)" if r["his"] else ""),
                            "Direction": direction(r), "Amount": abs(r["t"]["spend"]), "Counts as": KIND_LABEL[r["kind"]]} for r in rows])
        ed = st.data_editor(df, hide_index=True, width="stretch", key=ek(f"between-{m}"),
                            disabled=["Date", "Transfer", "Account", "Direction", "Amount"],
                            column_config={"Amount": st.column_config.NumberColumn(format="dollar"),
                                           "Counts as": st.column_config.SelectboxColumn(options=list(KIND_LABEL.values()), required=True)})
        if st.button("Save", type="primary", key=f"between-save-{m}"):
            back = {v: k for k, v in KIND_LABEL.items()}
            changes, msg = {}, []
            import datetime as _d
            day = lambda x: _d.date.fromisoformat(str(x["date"])[:10]).toordinal()
            for i, r in enumerate(rows):
                new = back[ed.iloc[i]["Counts as"]]
                if new == r["kind"]:
                    continue
                t = r["t"]
                ch = {"loan": None, "income": None, "not_between": None, "between": None}
                if new == "loan":
                    ch["loan"] = "1"
                elif new == "income":
                    ch["income"] = "1"
                elif new == "not":
                    ch["not_between"] = "1"
                elif new == "dues" and not r["his"]:
                    ch["between"] = "1"
                changes[t["id"]] = ch
                if r["kind"] == "loan" and new != "loan":   # clear a Loan mark on the other copy too
                    for x in L.txns:
                        if x["id"] != t["id"] and x.get("loan") and abs(abs(x["spend"]) - abs(t["spend"])) < .01 and abs(day(x) - day(t)) <= 5:
                            changes[x["id"]] = {"loan": None}
                msg.append(f"{t['desc'][:30]} {money(abs(t['spend']))} → {KIND_LABEL[new]}")
            if changes:
                update_txns(changes)
                st.session_state["loan-flash"] = "Saved: " + "; ".join(msg) + "."
                st.rerun()
    else:
        html('<p class="lg-note">No transfers between you this month.</p>')
    with st.expander("A loan or repayment that isn't in the ledger yet? Add it by hand"):
        st.caption("If the bank transfer shows up later, remove this entry and set the transfer to Loan instead, so it isn't counted twice.")
        c1, c2, c3 = st.columns([1, 1, 1])
        d = c1.date_input("Date", key="loan-date")
        a = c2.number_input("Amount", min_value=0.0, step=100.0, key="loan-amt")
        k = c3.radio("What", ["Zuha lent Aneeq", "Aneeq paid back"], key="loan-kind")
        note = st.text_input("Note (optional)", key="loan-note", placeholder="e.g. Zelle from savings")
        if st.button("Add", key="loan-add", disabled=a <= 0):
            rules = fresh()[1].rules
            rules["loans"] = list(rules.get("loans") or []) + [{"id": uuid.uuid4().hex[:8], "date": d.isoformat(), "amount": round(a, 2),
                                                               "kind": "repaid" if k == "Aneeq paid back" else "lent", "note": note.strip()}]
            save_config("rules", rules)
            st.session_state["loan-flash"] = f"Added: {k} {money(a, True)} on {d.isoformat()}."
            st.rerun()
        for x in L.manual_loans():
            c1, c2 = st.columns([4, 1])
            c1.markdown(f"{x['date']} · {'Zuha lent Aneeq' if x.get('kind') != 'repaid' else 'Aneeq paid back'} "
                        f"{money(float(x['amount']), True)}" + (f" · {x['note']}" if x.get("note") else "") + " · entered by hand")
            if c2.button("Remove", key=f"loan-rm-{x['id']}"):
                rules = fresh()[1].rules
                rules["loans"] = [y for y in rules.get("loans") or [] if y.get("id") != x["id"]]
                save_config("rules", rules)
                st.rerun()


# ---------------------------------------------------------------- bank sync (SimpleFIN)
def feed_urls() -> list[str]:
    sec = secret("simplefin")
    urls = sec.get("access_urls") or ([sec["access_url"]] if sec.get("access_url") else [])
    return [str(u) for u in urls if u]


def run_sync(person: str) -> tuple[str, list[str]]:
    """Pull recent transactions from every connected bank and add the ones not already in the ledger."""
    store = get_store()
    d, LL = fresh()
    sync = d["config"].get("sync") or {}
    start, end = bankfeed.window(sync.get("last"), time.time())
    rows, errs, reached = [], [], 0
    for u in feed_urls():
        try:
            data = bankfeed.fetch(u, start, end)
            reached += 1
        except bankfeed.FeedError as e:
            errs.append(str(e))
            continue
        except Exception as e:  # noqa: BLE001 — network trouble: report it, keep going
            errs.append(f"Couldn't reach SimpleFIN ({type(e).__name__}). Try again later.")
            continue
        errs += bankfeed.messages(data)
        rows += bankfeed.to_rows(data, LL.accounts())
    if feed_urls() and not reached:
        # Nothing came back: keep the last good sync time, so the next try covers the same days and none are missed.
        store.save_config("sync", {**sync, "failed_at": now_iso(), "failed_by": person, "errors": errs[:10]})
        bump()
        return "Bank sync didn't finish: " + (errs[0] if errs else "no response.") + " Nothing was missed; it will try again.", errs
    new, dup = LL.add_parsed(rows, "bank-sync", person)
    # Charges you categorized by hand before (one at a time) keep that line when they come in from the bank.
    prior: dict[str, str] = {}
    for t in sorted(LL.txns, key=lambda t: t["date"]):
        if t.get("cat_override"):
            prior[learn_key(t["desc"])] = t["cat_override"]
    for t in new:
        k = learn_key(t["desc"])
        if k in prior and not LL.learned(t).get("line"):
            t["cat_override"] = prior[k]
    # Categorize only what the household's own rules don't already cover.
    unknown = [t for t in new if t["category"] == "Uncategorized" and LL.cat_of(t) == "Uncategorized" and not LL.contrib_of(t)]
    key, model = secret("anthropic").get("api_key"), secret("anthropic").get("model", "claude-sonnet-5-5")
    if unknown and key:
        try:
            from ledger.parse import categorize
            done = categorize([{"desc": t["desc"], "amt": t["spend"], "account": t["account"], "category": t["category"]} for t in unknown],
                              LL, key, model)
            for t, r in zip(unknown, done):
                t["category"] = r["category"]
        except Exception:  # noqa: BLE001 — leave them for the Not in budget tab
            errs.append("Claude couldn't categorize some new charges; they're on This month under Charges → Outside the budget.")
    # New accounts: Chase is Zuha's, Wells Fargo is Aneeq's.
    rules, changed = LL.rules, False
    for a in {t["account"] for t in new}:
        if not rules["payer"].get(a):
            who = "zuha" if "chase" in a.lower() else "aneeq" if "wells" in a.lower() else None
            if who:
                rules["payer"][a] = who
                changed = True
    if new:
        store.save_txns(d["txns"] + new)
    if changed:
        store.save_config("rules", rules)
    store.save_config("sync", {"last": end, "at": now_iso(), "by": person, "added": len(new), "skipped": dup, "errors": errs[:10], "failed_at": None})
    bump()
    msg = f"Bank sync added {len(new)} new transaction{'s' if len(new) != 1 else ''}" + (f" ({dup} already in the ledger)" if dup else "") + "."
    return msg, errs


def ago(ts: float | None) -> str:
    if not ts:
        return "never"
    sec = max(0, time.time() - float(ts))
    if sec < 90:
        return "just now"
    if sec < 3600:
        return f"{int(sec // 60)} min ago"
    if sec < 48 * 3600:
        h = int(sec // 3600)
        return f"{h} hr ago"
    return f"{int(sec // 86400)} days ago"


def iso_ts(x) -> float | None:
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp() if x else None
    except ValueError:
        return None


def sync_status(d: dict) -> tuple[str, bool] | None:
    """One line on how fresh the bank data is, and whether the last try failed. None when no bank is connected."""
    if not feed_urls():
        return None
    sync = d["config"].get("sync") or {}
    good = float(sync["last"]) if sync.get("last") else None
    failed = iso_ts(sync.get("failed_at"))
    if failed and (not good or failed > good):
        return f"Bank sync didn't finish {ago(failed)} · last good sync {ago(good)}", False
    if good and time.time() - good > 3 * 86400:
        return f"Banks last synced {ago(good)}", False
    return (f"Banks synced {ago(good)}", True) if good else ("Banks not synced yet", False)


def reading_error(e: Exception) -> str:
    """Why Claude couldn't read a statement, in plain words."""
    t = f"{type(e).__name__} {e}".lower()
    if "authentication" in t or "401" in t or "x-api-key" in t:
        return ("The app's Anthropic API key isn't valid (it may have been revoked or expired). Create a new key at "
                "console.anthropic.com → API keys, then in Streamlit open Manage app → Settings → Secrets and replace "
                "api_key under [anthropic]. Then upload the statement again.")
    if "credit" in t or "billing" in t or "402" in t:
        return "The Anthropic account is out of credit. Add credit at console.anthropic.com → Billing, then try again."
    if "overloaded" in t or "529" in t or "rate" in t or "429" in t:
        return "Claude is busy right now. Wait a minute and try again."
    if "timeout" in t or "connection" in t:
        return "Couldn't reach Claude. Try again in a few minutes."
    return f"Details: {e}"


def bank_sync_panel(d: dict, person: str):
    urls = feed_urls()
    sync = d["config"].get("sync") or {}
    html('<div class="lg-h2" style="margin-top:4px">Bank sync</div>')
    if urls:
        last = sync.get("at")
        info = (f"Last good sync {ago(sync.get('last'))} by {PEOPLE.get(sync.get('by'), sync.get('by', ''))}: "
                f"{sync.get('added', 0)} new, {sync.get('skipped', 0)} already here." if last else "Not synced yet.")
        failed = iso_ts(sync.get("failed_at"))
        if failed and failed > float(sync.get("last") or 0):
            info += (f" The last try, {ago(failed)}, didn't finish, so the next sync picks up from the last good one: "
                     "nothing is missed.")
        html(f'<p class="lg-note" style="margin:0 0 8px">{ui.e(info)} The app also syncs by itself when someone opens it '
             'and the last sync is more than 20 hours old. Banks update once a day.</p>')
        for e_ in sync.get("errors") or []:
            st.warning(e_)
        recent = sync.get("last") and time.time() - float(sync["last"]) < 15 * 60
        if st.button("Sync banks now", type="primary", key="sync-now", disabled=bool(recent),
                     help="Available again 15 minutes after the last sync" if recent else None):
            with st.spinner("Getting new transactions from your banks…"):
                msg, errs = run_sync(person)
            st.session_state["st-flash"] = msg
            st.rerun()
    else:
        html('<p class="lg-note" style="margin:0 0 8px">Connect Chase and Wells Fargo through SimpleFIN Bridge so new '
             'transactions come in automatically. PDF uploads below keep working either way.</p>')
    with st.expander("Connect banks" if not urls else "Connect another SimpleFIN account"):
        st.markdown("1. In SimpleFIN Bridge, link your banks, then under **Apps** create a new connection and copy the **setup token**.\n"
                    "2. Paste it here and press **Connect**. Each token works once.")
        tok = st.text_input("Setup token", type="password", key="sfin-token")
        if st.button("Connect", key="sfin-connect") and tok.strip():
            try:
                access = bankfeed.claim(tok)
            except bankfeed.FeedError as e:
                st.error(str(e))
            except Exception as e:  # noqa: BLE001
                st.error(f"Couldn't reach SimpleFIN ({type(e).__name__}). Try again.")
            else:
                all_urls = urls + [access]
                block = ("[simplefin]\n" + (f'access_url = "{access}"' if len(all_urls) == 1
                                             else "access_urls = [\n" + ",\n".join(f'  "{u}"' for u in all_urls) + "\n]"))
                st.success("Connected. Last step: save this in the app's secrets (⋮ → Settings → Secrets), "
                           "replacing any existing [simplefin] section, then reboot the app. Keep it private: it reads your bank transactions.")
                st.code(block, language="toml")


def page_statements(L: Ledger, d: dict, person: str):
    bank_sync_panel(d, person)
    html('<div class="lg-h2">Statements</div>')
    api_key = secret("anthropic").get("api_key")
    model = secret("anthropic").get("model", "claude-sonnet-5-5")
    html('<p class="lg-note" style="margin:0 0 10px">Upload PDF statements from Chase, Wells Fargo or any other card. '
         'Claude reads each one; you check the totals and pick whose account it is, then add it to the ledger. '
         'The original PDF is saved to the shared Drive folder.</p>')
    files = st.file_uploader("Bank or card statement PDFs", type=["pdf"], accept_multiple_files=True, key="uploader")
    log = st.session_state.setdefault("upload-log", {})   # file name -> (status, message), kept for this visit
    saved = d.get("statements") or []
    by_hash = {s_.get("file_hash"): s_ for s_ in saved if s_.get("file_hash")}
    if files and st.button("Read statements", type="primary", disabled=not api_key):
        from ledger.parse import read_statement
        pend = st.session_state.setdefault("pending", {})
        pend_hashes = {p_.get("hash") for p_ in pend.values()}
        for f in files:
            pdf = f.getvalue()
            h = hashlib.sha256(pdf).hexdigest()
            if h in by_hash:  # exact same file: don't send it to Claude again
                s_ = by_hash[h]
                log[f.name] = ("done", f"Already in the ledger: added on {str(s_.get('uploaded_at', ''))[:10]} by "
                                       f"{PEOPLE.get(s_.get('uploaded_by'), s_.get('uploaded_by', ''))} ({s_.get('account', '')}, "
                                       f"{s_.get('period_start', '')} to {s_.get('period_end', '')}). Nothing new to add.")
                continue
            if h in pend_hashes:
                continue
            with st.spinner(f"Reading {f.name}… this usually takes under a minute"):
                try:
                    pend[f.name] = {"pdf": pdf, "hash": h, "res": read_statement(pdf, L, api_key, model), "name": f.name}
                    pend_hashes.add(h)
                    log[f.name] = ("wait", "Read, but NOT added yet. Check it below and press Add to ledger.")
                except Exception as e:  # noqa: BLE001 — show the reason and keep going with the others
                    log[f.name] = ("fail", "Not added: it couldn't be read. " + reading_error(e))
    if not api_key:
        st.warning("Add an Anthropic API key under [anthropic] in the app's secrets to read statements.")
    if log:
        icon = {"done": "✅", "wait": "⏳", "fail": "❌"}
        html('<div class="lg-card" style="margin:10px 0"><span class="lg-eyebrow">Upload results</span><ul class="lg-rules">'
             + "".join(f'<li>{icon[stt]} <b>{ui.e(n)}</b>: {ui.e(msg)}</li>' for n, (stt, msg) in log.items()) + '</ul></div>')
        if st.button("Clear this list", key="clear-log"):
            st.session_state["upload-log"] = {}
            st.rerun()

    for name, p in list(st.session_state.get("pending", {}).items()):
        res = p["res"]
        rows = res["rows"]
        out = sum(r["amt"] for r in rows if r["amt"] > 0)
        back = -sum(r["amt"] for r in rows if r["amt"] < 0)
        with st.container(border=True):
            st.markdown(f"**{res['account']}** · {res.get('start') or '?'} to {res.get('end') or '?'} · {len(rows)} transactions · `{name}`")
            tot = res.get("totals") or {}

            def chk(mine, theirs, label):
                if isinstance(theirs, (int, float)) and theirs > 0:
                    return (f":green[✓ {label} {money(mine, True)} matches the statement]" if abs(mine - theirs) < .01
                            else f":orange[{label} {money(mine, True)} vs {money(theirs, True)} on the statement]")
                return f"{label} {money(mine, True)}"
            st.markdown(chk(out, tot.get("purchases"), "Money out") + " · " + chk(back, tot.get("credits"), "Payments & credits"))
            preview_new, preview_dup = L.add_parsed(rows, "preview", person)
            same_period = [s_ for s_ in saved if s_.get("account") == res["account"] and res.get("start") and res.get("end")
                           and s_.get("period_start") == res.get("start") and s_.get("period_end") == res.get("end")]
            if same_period:
                st.warning(f"This looks like a statement already added on {str(same_period[0].get('uploaded_at', ''))[:10]} "
                           f"(same account and dates). Only charges not already in the ledger will be added.")
            st.markdown(":orange[**Not added yet.** Nothing from this statement is in the ledger until you press Add to ledger.]")
            if not preview_new:
                st.markdown(f":green[All {len(rows)} transactions are already in the ledger. Nothing new to add.]")
            elif preview_dup:
                st.markdown(f"**{len(preview_new)} new** transactions will be added; {preview_dup} already in the ledger will be skipped.")
            else:
                st.markdown(f"**{len(preview_new)} new** transactions will be added.")
            cur = L.rules["payer"].get(res["account"])
            labels = list(PAYER_OPTS)
            idx = next((i for i, (k, v) in enumerate(PAYER_OPTS.items()) if v == cur), 0)
            payer = st.selectbox("Whose account is this?", labels, index=idx, key=f"payer-{name}")
            c1, c2 = st.columns([1, 4])
            if c1.button("Add to ledger", key=f"add-{name}", type="primary", disabled=not PAYER_OPTS[payer] or not preview_new):
                store = get_store()
                dd, LL = fresh()
                sid = uuid.uuid4().hex[:12]
                new, dup = LL.add_parsed(rows, sid, person)
                meta = store.add_statement({"id": sid, "filename": name, "account": res["account"],
                                            "period_start": res.get("start") or "", "period_end": res.get("end") or "",
                                            "uploaded_by": person, "uploaded_at": now_iso(), "n_added": len(new),
                                            "n_skipped": dup, "file_hash": p.get("hash", "")}, p["pdf"])
                store.save_txns(dd["txns"] + new)
                if LL.rules["payer"].get(res["account"]) != PAYER_OPTS[payer]:
                    LL.rules["payer"][res["account"]] = PAYER_OPTS[payer]
                    store.save_config("rules", LL.rules)
                st.session_state["pending"].pop(name, None)
                bump()
                log[name] = ("done", f"Added to the ledger: {res['account']}, {res.get('start') or '?'} to {res.get('end') or '?'}. "
                                     f"{len(new)} new transaction{'s' if len(new) != 1 else ''} added"
                                     + (f", {dup} skipped because they were already in the ledger (from the bank feed or another statement)" if dup else "")
                                     + ". Saved under Saved statements below.")
                st.rerun()
            if c2.button("Discard", key=f"drop-{name}"):
                st.session_state["pending"].pop(name, None)
                log[name] = ("fail", "Discarded: nothing from it was added.")
                st.rerun()

    if st.session_state.get("st-flash"):
        st.success(st.session_state.pop("st-flash"))
    sts = sorted(d.get("statements") or [], key=lambda s: s.get("uploaded_at", ""), reverse=True)
    if sts:
        st.markdown("**Saved statements**")
        for s in sts:
            c1, c2 = st.columns([5, 1])
            c1.markdown(f"✅ {s.get('account','')} · {s.get('period_start','')} to {s.get('period_end','')} · "
                        f"{s.get('n_added','?')} added" + (f", {s.get('n_skipped')} already in the ledger skipped" if str(s.get('n_skipped') or '0') not in ('0', '') else "")
                        + f" · uploaded by {PEOPLE.get(s.get('uploaded_by'), s.get('uploaded_by',''))} "
                        f"on {str(s.get('uploaded_at',''))[:10]} · `{s.get('filename','')}`")
            key = f"pdf-{s['id']}"
            if c2.button("Get PDF", key=f"get-{s['id']}"):
                st.session_state[key] = get_store().get_pdf(s)
            if st.session_state.get(key):
                c2.download_button("Download", st.session_state[key], file_name=s.get("filename") or "statement.pdf",
                                   mime="application/pdf", key=f"dl-{s['id']}")


def rules_summary(L: Ledger) -> str:
    """Every rule the app follows, in plain English, grouped by what it decides."""
    e, m = ui.e, money
    rules = L.rules
    pnames = {p["id"]: p["name"] for p in L.projects}

    def day(n):
        n = int(n)
        return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"

    def q(x):
        return f'&ldquo;{e(str(x))}&rdquo;'

    def plain(pat):
        """A matching pattern as words: 'pypl\\s*paymthly|wayfair' -> 'pypl paymthly, or wayfair'."""
        t = re.sub(r"\\s[*+]?|\\b|[\^$()\[\]?]", " ", str(pat))
        t = re.sub(r"\s+", " ", t).strip()
        return q(", ".join(x.strip() for x in t.split("|") if x.strip()).replace(", ", "”, “"))

    def more(items, n=6):
        return items[:n] + ([f'…and {len(items) - n} more, listed below'] if len(items) > n else [])

    groups = []
    between = [f'A transfer whose description contains {q(c["match"])} is money from <b>{e(PEOPLE.get(c["from"], c["from"]))}</b> '
               f'to {"Zuha" if c["from"] == "aneeq" else "Aneeq"}. It&#39;s counted once, on Zuha&#39;s accounts.' for c in rules.get("contrib") or []]
    between += [f'{e(PEOPLE.get(x["from"], x["from"]))} sends <b>{m(float(x["amount"]))}</b>'
                + (f' for {e(x["for_line"])}' if x.get("for_line") else "") + f' on the {day(x.get("day") or 31)} of every month'
                + (f' (from {e(month_label(x["start"]))})' if x.get("start") else "")
                + '. Until it shows up from the bank it counts as <i>expected</i>; when the real one arrives it replaces the expected one, never both.'
                for x in L.expected_transfers()]
    between += [f'A transfer from {e(PEOPLE.get(x.get("from") or "aneeq", "Aneeq"))} of <b>{m(float(x["amount"]))}</b>'
                + (f' ({e(x["label"])})' if x.get("label") else "") + ' never counts in Settle up.' for x in L.not_settle_amounts()]
    between += ['Money marked <b>Zuha&#39;s income</b> or <b>Not between us</b> never counts in Settle up.',
                'Money Aneeq sends pays, in order: anything owed from earlier months, Regulars, his half of Extras and big '
                'expenses, other charges, then money Zuha sent him. Beyond that it covers more of that month&#39;s Extras, '
                'then Extras Zuha paid in earlier months while the big-ticket fund is short. Anything left is credit for next month.']
    groups.append(("Money between you", between))

    line = ['A charge goes to the first of these that applies: a line you picked for that one charge, a payee rule, '
            'a remembered merchant, a store rule, a merchant rule, then the bank&#39;s own category.']
    line += [f'Anything paid to {q(x["match"])} always goes to <b>{e(x["line"])}</b>.' for x in L.payee_rules()]
    line += [f'{e(re.sub(r"(?i)\s*payments?$", "", x.get("label") or x["match"]))} payments are split between {", ".join("<b>" + e(c) + "</b>" for c in x["lines"])} '
             '(a payment equal to one line&#39;s budget goes to that line alone).' for x in L.split_rules()]
    line += more([f'{e(r.get("label") or r["match"])} goes to <b>{e(r["cat"])}</b>' + (f' (except {e(r.get("notLabel") or r["not"])})' if r.get("not") else "") + '.'
                  for r in rules.get("patcat") or [] if r.get("match") and r.get("cat")])
    line += [f'Charges with {plain(x["match"])} in the description always count toward the big expense <b>★ {e(pnames.get(x["project"], ""))}</b>.' for x in L.proj_rules()]
    nlearn = len(rules.get("learn") or {})
    if nlearn:
        line.append(f'{nlearn} merchant{"s are" if nlearn != 1 else " is"} remembered from changes you made on This month (listed below).')
    groups.append(("Which line a charge goes to", line))

    who = [f'Charges on <b>{e(a)}</b> are paid by {e(PEOPLE.get(p, p) if p != "shared" else "both of you (joint)")}.' for a, p in sorted(rules.get("payer", {}).items())]
    owners = {}
    for c, p in sorted((rules.get("category") or {}).items()):
        owners.setdefault(p, []).append(c)
    who += [(f'{e(PEOPLE.get(p, p))}&#39;s lines: ' if p != "shared" else 'Shared lines: ') + f'{e(", ".join(cs))}.' for p, cs in owners.items()]
    who.append('Extras lines are shared 50:50. A charge&#39;s person comes from: a choice for that one charge, a remembered merchant, '
               'a merchant rule, an account rule, then the line&#39;s owner.')
    groups.append(("Whose budget a charge counts toward", who))

    when = [f'{e(x.get("label") or x["match"])} charges on or after the {day(x.get("from_day") or 20)} count in the next month.' for x in L.shift_rules()]
    when += [f'<b>{e(x["line"])}</b> is counted as spent every month' + (f' starting {e(month_label(x["start"]))}' if x.get("start") else "") + (f' to {e(month_label(x["end"]))}' if x.get("end") else "") + f' from {e(PEOPLE.get(x.get("who") or "zuha"))}&#39;s pay'
             + (f' ({m(float(x["amount"]))})' if x.get("amount") else " (that month&#39;s budget)") + ', without a statement.' for x in L.deductions()]
    when.append('A refund counts on the same line, and in the same month, as the charge it undoes.')
    groups.append(("When and how much counts", when))

    groups.append(("Never counted as spending (built in)", [
        'Credit card payments: the purchases are already counted from the card&#39;s own statement.',
        'Transfers between your own accounts, and the other side of money between you on Aneeq&#39;s accounts.',
        'Lines named like income, paycheck, deposit, transfer or payment, unless you made them a budget line. '
        'Anything you set to 🚫 Don&#39;t count.']))

    out = []
    for title, items in groups:
        if items:
            out.append(f'<div class="lg-eyebrow" style="margin:14px 0 4px">{e(title)}</div><ul class="lg-rules">'
                       + "".join(f"<li>{x}</li>" for x in items) + "</ul>")
    return '<div class="lg-card">' + "".join(out) + "</div>"


def page_rules(L: Ledger, d: dict):
    html('<div class="lg-h2" style="margin-top:4px">Rules in effect</div>'
         '<p class="lg-note" style="margin:0 0 10px">Everything the app follows when it sorts a charge or works out Settle up. '
         'Change any of them in the tables below and press <b>Save rules</b>.</p>')
    html(rules_summary(L))
    html('<div class="lg-h2">Change the rules</div>')
    rules = L.rules
    lines_all = L.budget_lines()

    st.markdown("**Expected every month** (money one of you sends the other on a set day; counted as expected until the real transfer shows up)")
    xdf = pd.DataFrame([{"From": PEOPLE.get(x["from"], x["from"]), "Amount": float(x["amount"]), "Day": int(x.get("day") or 31),
                         "For line": x.get("for_line") or "", "Starting": x.get("start") or ""} for x in L.expected_transfers()],
                       columns=["From", "Amount", "Day", "For line", "Starting"])
    xed = st.data_editor(xdf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-expected"),
                         column_config={"From": st.column_config.SelectboxColumn(options=["Aneeq", "Zuha"]),
                                        "Amount": st.column_config.NumberColumn(format="$%.2f", min_value=0),
                                        "Day": st.column_config.NumberColumn(min_value=1, max_value=31, step=1, help="Day of the month it's due"),
                                        "For line": st.column_config.SelectboxColumn(options=[""] + lines_all),
                                        "Starting": st.column_config.TextColumn(help="First month, as YYYY-MM, e.g. 2026-11")})

    st.markdown("**Never counted in Settle up** (transfers of exactly this amount, within $1)")
    ndf = pd.DataFrame([{"From": PEOPLE.get(x.get("from") or "aneeq"), "Amount": float(x["amount"]), "What it is": x.get("label") or ""}
                        for x in L.not_settle_amounts()], columns=["From", "Amount", "What it is"])
    ned = st.data_editor(ndf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-notsettle"),
                         column_config={"From": st.column_config.SelectboxColumn(options=["Aneeq", "Zuha"]),
                                        "Amount": st.column_config.NumberColumn(format="$%.2f", min_value=0)})

    st.markdown("**Payees that always go to one line** (wins over remembered merchants)")
    pldf = pd.DataFrame([{"Paid to (description contains)": x["match"], "Line": x["line"]} for x in L.payee_rules()],
                        columns=["Paid to (description contains)", "Line"])
    pled = st.data_editor(pldf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-payee"),
                          column_config={"Line": st.column_config.SelectboxColumn(options=lines_all)})

    st.markdown("**Split between lines** (one payment that covers more than one line)")
    spdf = pd.DataFrame([{"Name": x.get("label") or "", "Description matches": x["match"], "Lines": ", ".join(x["lines"])} for x in L.split_rules()],
                        columns=["Name", "Description matches", "Lines"])
    sped = st.data_editor(spdf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-split"),
                          column_config={"Lines": st.column_config.TextColumn(help="Line names separated by commas, exactly as on Budget lines"),
                                         "Description matches": st.column_config.TextColumn(help="Words from the description; use | between alternatives")})
    st.caption("Colours: 🟣 Zuha · 🔵 Aneeq · 🟡 Shared. A charge's person comes from the first match: a one-off choice, "
               "a remembered merchant, an older merchant rule, an account rule, then the line's owner.")

    st.markdown("**Accounts**")
    accts = sorted(set(L.accounts()) | set(rules["payer"]))
    inv = {v: k for k, v in PAYER_OPTS.items()}
    adf = pd.DataFrame([{"Account": a, "Paid by": inv.get(rules["payer"].get(a), "")} for a in accts], columns=["Account", "Paid by"])
    aed = st.data_editor(adf, hide_index=True, width="stretch", key=ek("r-acct"),
                         column_config={"Account": st.column_config.TextColumn(disabled=True),
                                        "Paid by": st.column_config.SelectboxColumn(options=list(PAYER_OPTS))})

    st.markdown("**Money between you** (incoming or outgoing transfers whose description contains this text)")
    cdf = pd.DataFrame([{"Description contains": c["match"], "From": PEOPLE[c["from"]]} for c in rules["contrib"]],
                       columns=["Description contains", "From"])
    ced = st.data_editor(cdf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-contrib"),
                         column_config={"From": st.column_config.SelectboxColumn(options=["Aneeq", "Zuha"])})

    lines = L.budget_lines()
    st.markdown("**Remembered merchants** (set on This month when you change a charge; these win over every other rule). "
                "Removing one here forgets it for every month; to stop it only from a month on, set its Line to — on This month.")
    lrn = rules.get("learn") or {}
    lrdf = pd.DataFrame([{"Merchant": k, "Line": v.get("line", "") or ("★ " + pn) if (pn := {p["id"]: p["name"] for p in L.projects}.get(v.get("project"))) else v.get("line", ""),
                          "Who": WHO_NAME.get(v.get("who"), "")} for k, v in sorted(lrn.items())],
                        columns=["Merchant", "Line", "Who"])
    lred = st.data_editor(lrdf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-learn"),
                          column_config={"Merchant": st.column_config.TextColumn(disabled=False),
                                         "Line": st.column_config.SelectboxColumn(options=[""] + L.all_categories() + ["★ " + p["name"] for p in L.projects]),
                                         "Who": st.column_config.SelectboxColumn(options=WHO_OPTS)})

    st.markdown("**Always counts toward a big expense** (descriptions matching this go to the big expense, even payments to PayPal)")
    pnames = {p["id"]: p["name"] for p in L.projects}
    prdf = pd.DataFrame([{"Description matches": x["match"], "Big expense": pnames.get(x["project"], "")} for x in L.proj_rules()],
                        columns=["Description matches", "Big expense"])
    pred = st.data_editor(prdf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-proj"),
                          column_config={"Description matches": st.column_config.TextColumn(help="Words from the description, e.g. wayfair; use | between alternatives"),
                                         "Big expense": st.column_config.SelectboxColumn(options=list(pnames.values()))})

    st.markdown("**Billed for next month** (charges from these merchants on or after the given day count in the following month)")
    sdf = pd.DataFrame([{"Merchant contains": x["match"], "From day": int(x.get("from_day") or 20)} for x in L.shift_rules()],
                       columns=["Merchant contains", "From day"])
    shed = st.data_editor(sdf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-shift"),
                          column_config={"Merchant contains": st.column_config.TextColumn(help="Lowercase words from the merchant name, e.g. ota scuba swim"),
                                         "From day": st.column_config.NumberColumn(min_value=1, max_value=31, step=1)})

    st.markdown("**Taken from pay** (counted as spent every month without a statement, e.g. insurance deducted from a paycheck)")
    ddf = pd.DataFrame([{"Line": x["line"], "Whose pay": PEOPLE.get(x.get("who") or "zuha"), "Amount": float(x["amount"]) if x.get("amount") else None,
                         "Starts": x.get("start") or "", "Ends": x.get("end") or ""}
                        for x in L.deductions()], columns=["Line", "Whose pay", "Amount", "Starts", "Ends"])
    ded = st.data_editor(ddf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-ded"),
                         column_config={"Line": st.column_config.SelectboxColumn(options=L.budget_lines()),
                                        "Whose pay": st.column_config.SelectboxColumn(options=["Zuha", "Aneeq"]),
                                        "Amount": st.column_config.NumberColumn(format="$%.2f", help="Blank = that month's budget for the line"),
                                        "Starts": st.column_config.TextColumn(help="First month it's taken from pay, as YYYY-MM (e.g. 2027-01). Blank = every month",
                                                                              validate=r"^(\d{4}-\d{2})?$"),
                                        "Ends": st.column_config.TextColumn(help="Last month it's taken from pay, as YYYY-MM. Blank = no end",
                                                                            validate=r"^(\d{4}-\d{2})?$")})

    st.markdown("**Store rules** (any charge naming the store goes to the line)")
    pdf = pd.DataFrame([{"Store": r.get("label") or r["match"], "Matches": r["match"], "Except": r.get("not", ""), "Line": r["cat"]}
                        for r in rules["patcat"]], columns=["Store", "Matches", "Except", "Line"])
    ped = st.data_editor(pdf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-pat"),
                         column_config={"Line": st.column_config.SelectboxColumn(options=lines),
                                        "Matches": st.column_config.TextColumn(help="Lowercase word(s), e.g. costco or (walmart|wm supercenter)"),
                                        "Except": st.column_config.TextColumn(help="e.g. costco gas")})

    st.markdown("**Merchant rules**")
    mks = sorted(set(rules["merchant"]) | set(rules["recat"]))
    mdf = pd.DataFrame([{"Merchant": k, "Line": rules["recat"].get(k, ""), "Counts toward": WHO_NAME.get(rules["merchant"].get(k), "") if rules["merchant"].get(k) else ""}
                        for k in mks], columns=["Merchant", "Line", "Counts toward"])
    med = st.data_editor(mdf, hide_index=True, width="stretch", num_rows="dynamic", key=ek("r-merch"),
                         column_config={"Line": st.column_config.SelectboxColumn(options=[""] + L.all_categories()),
                                        "Counts toward": st.column_config.SelectboxColumn(options=WHO_OPTS)})

    st.markdown("**Budget lines**")
    ldf = pd.DataFrame([{"Line": c, "Whose": WHO_NAME.get(rules["category"].get(c), "") if rules["category"].get(c) else "",
                         "Counted as spending": not L.is_excluded(c)} for c in L.all_categories()],
                       columns=["Line", "Whose", "Counted as spending"])
    led = st.data_editor(ldf, hide_index=True, width="stretch", key=ek("r-lines"),
                         column_config={"Line": st.column_config.TextColumn(disabled=True),
                                        "Whose": st.column_config.SelectboxColumn(options=WHO_OPTS)})

    if st.button("Save rules", type="primary"):
        r = fresh()[1].rules
        for _, x in aed.iterrows():
            if PAYER_OPTS.get(x["Paid by"]):
                r["payer"][x["Account"]] = PAYER_OPTS[x["Paid by"]]
            else:
                r["payer"].pop(x["Account"], None)
        r["contrib"] = [{"match": str(x["Description contains"]), "from": x["From"].lower(),
                         "to": "zuha" if x["From"] == "Aneeq" else "aneeq"}
                        for _, x in ced.iterrows() if str(x["Description contains"] or "").strip() and x["From"]]
        old_not = {str(o.get("not", "")).lower(): o.get("notLabel") for o in r.get("patcat") or [] if o.get("not")}
        r["patcat"] = [{"match": str(x["Matches"]).lower(), "cat": x["Line"], "label": x["Store"] or x["Matches"],
                        **({"not": str(x["Except"]).lower(), "notLabel": old_not.get(str(x["Except"]).lower()) or x["Except"]}
                           if str(x["Except"] or "").strip() else {})}
                       for _, x in ped.iterrows() if str(x["Matches"] or "").strip() and x["Line"]]
        r["deductions"] = [{"line": x["Line"], "who": WHO_KEY.get(x["Whose pay"] or "Zuha") or "zuha",
                            **({"amount": float(x["Amount"])} if x["Amount"] == x["Amount"] and x["Amount"] else {}),
                            "start": str(x["Starts"] or "").strip()[:7] if x["Starts"] == x["Starts"] else "",
                            "end": str(x["Ends"] or "").strip()[:7] if x["Ends"] == x["Ends"] else ""}
                           for _, x in ded.iterrows() if x["Line"]]
        name_id = {v: k for k, v in pnames.items()}
        r["projrule"] = [{"match": str(x["Description matches"]).strip().lower(), "project": name_id[x["Big expense"]]}
                         for _, x in pred.iterrows() if str(x["Description matches"] or "").strip() and x["Big expense"] in name_id]
        def num(v):
            try:
                v = float(v)
                return v if v == v else 0.0
            except (TypeError, ValueError):
                return 0.0
        r["expected"] = [{"from": str(x["From"]).lower(), "amount": num(x["Amount"]), "day": int(num(x["Day"]) or 31),
                          **({"for_line": x["For line"]} if x["For line"] else {}),
                          **({"start": str(x["Starting"]).strip()} if str(x["Starting"] or "").strip() else {})}
                         for _, x in xed.iterrows() if x["From"] and num(x["Amount"])]
        r["not_settle"] = [{"from": str(x["From"] or "Aneeq").lower(), "amount": num(x["Amount"]),
                            **({"label": str(x["What it is"]).strip()} if str(x["What it is"] or "").strip() else {})}
                           for _, x in ned.iterrows() if num(x["Amount"])]
        r["payee_line"] = [{"match": str(x["Paid to (description contains)"]).strip().lower(), "line": x["Line"]}
                           for _, x in pled.iterrows() if str(x["Paid to (description contains)"] or "").strip() and x["Line"]]
        r["split"] = [{"match": str(x["Description matches"]).strip().lower(), "label": str(x["Name"] or "").strip() or str(x["Description matches"]),
                       "lines": [c.strip() for c in str(x["Lines"] or "").split(",") if c.strip()]}
                      for _, x in sped.iterrows() if str(x["Description matches"] or "").strip() and str(x["Lines"] or "").strip()]
        r["shift"] = [{"match": str(x["Merchant contains"]).strip().lower(), "from_day": int(x["From day"] or 20)}
                      for _, x in shed.iterrows() if str(x["Merchant contains"] or "").strip() and x["From day"] == x["From day"]]
        r["learn"] = {}
        for _, x in lred.iterrows():
            k = str(x["Merchant"] or "").strip().lower()
            if k and (x["Line"] or x["Who"]):
                star = {"★ " + p["name"]: p["id"] for p in L.projects}
                line = {"project": star[x["Line"]]} if x["Line"] in star else ({"line": x["Line"]} if x["Line"] else {})
                r["learn"][k] = {**line, **({"who": WHO_KEY[x["Who"]]} if x["Who"] else {})}
        r["merchant"], r["recat"] = {}, {}
        for _, x in med.iterrows():
            k = str(x["Merchant"] or "").strip()
            if not k:
                continue
            if x["Line"]:
                r["recat"][k] = x["Line"]
            if x["Counts toward"]:
                r["merchant"][k] = WHO_KEY[x["Counts toward"]]
        for _, x in led.iterrows():
            if x["Whose"]:
                r["category"][x["Line"]] = WHO_KEY[x["Whose"]]
            else:
                r["category"].pop(x["Line"], None)
            default_ex = bool(DEFAULT_EXCLUDE.search(x["Line"]))
            if bool(x["Counted as spending"]) == (not default_ex):
                r["exclude"].pop(x["Line"], None)
            else:
                r["exclude"][x["Line"]] = not bool(x["Counted as spending"])
        save_config("rules", r)
        st.success("Rules saved.")
        st.rerun()


def page_setup(d: dict):
    html('<div class="lg-h2" style="margin-top:4px">Bring in your current ledger</div>')
    st.write("The ledger is empty. Upload `seed_data.json` (exported from the old ledger page) to start with your "
             "budget, rules, big expenses and the transactions already sorted.")
    f = st.file_uploader("seed_data.json", type=["json"])
    if f and st.button("Import", type="primary"):
        seed = json.loads(f.getvalue())
        store = get_store()
        rename = {"catOverride": "cat_override", "projItem": "proj_item", "forLine": "for_line", "movedFrom": "moved_from"}
        txns = [{rename.get(k, k): v for k, v in t.items()} for t in seed.get("transactions", [])]
        store.save_config("rules", seed.get("rules") or {})
        store.save_config("plan", seed.get("plan") or {})
        store.save_config("projects", seed.get("projects") or [])
        store.save_txns(txns)
        bump()
        st.success(f"Imported {len(txns)} transactions.")
        st.rerun()


# ---------------------------------------------------------------- main
def go(page: str, sub: str | None = None):
    """Switch page (and Manage section)."""
    st.session_state["page"] = page
    if sub:
        st.session_state["manage"] = sub


def main():
    html(ui.CSS)
    person, email = current_person()
    store = get_store()
    d = load_data(store, st.session_state.get("v", 0))
    L = ledger_from(d)
    months = L.months()

    top_l, top_m, top_r = st.columns([5, 2, 2], vertical_alignment="center")
    top_l.markdown(ui.header(person, APP_TITLE, sync_status(d)), unsafe_allow_html=True)
    m = top_m.selectbox("Month", list(reversed(months)), format_func=month_label, key="month", label_visibility="collapsed") if months else None
    top_r.button("＋ Upload statement", type="primary", width="stretch", key="go-upload", on_click=go, args=("Manage", "Bank sync"))
    if st.session_state.get("page") not in PAGES:
        st.session_state["page"] = "This month"
    if st.session_state.get("manage") not in MANAGE:
        st.session_state["manage"] = "Budget lines"
    page = st.session_state["page"]
    nav = st.container(horizontal=True, vertical_alignment="center", gap=None, key="nav")
    for p in MAIN:
        nav.button(p, key=f"nav-{p}", type="primary" if page == p else "secondary", on_click=go, args=(p,))
    for sub in MANAGE:
        nav.button(sub, key=f"nav-{sub}", type="primary" if page == "Manage" and st.session_state["manage"] == sub else "secondary",
                   on_click=go, args=("Manage", sub))

    with st.sidebar:
        st.markdown(f"**{PEOPLE.get(person, person)}**  \n{email if email != 'local' else 'Local test mode'}")
        if st.button("Refresh data", width="stretch"):
            bump()
            st.rerun()
        if email != "local":
            st.button("Sign out", on_click=st.logout, width="stretch")
        if store.kind == "local":
            st.caption("Storage: this computer only (Google isn't configured).")

    if not d["txns"] and not d["config"]:
        page_setup(d)
        page_statements(L, d, person)
        return
    if page == "Manage":
        sub = st.session_state["manage"]
        if sub == "Bank sync":
            page_statements(L, d, person)
        elif sub == "Rules":
            page_rules(L, d)
        elif not m:
            st.info("Add a statement or sync your banks to get started.")
        else:
            page_budget(L, m, person)
            html('<p class="lg-note">Rules that decide where each charge goes, and how money between you counts, are on the <b>Rules</b> tab.</p>')
    elif page == "Big-ticket fund":
        page_fund(L, m)
    elif page == "Settle up":
        page_settle(L, m)
    elif page == "Income":
        page_income(L, m)
    elif not m:
        st.info("Upload a statement or sync your banks (Manage → Bank sync) to get started.")
    else:
        page_month(L, m, person)
    auto_sync(d, person)


def auto_sync(d: dict, person: str):
    """Once per visit, after the page is already showing: pull new bank transactions if the last sync is over
    20 hours old, then redraw. The page stays usable while this runs and never breaks if the bank feed is slow."""
    if not feed_urls() or st.session_state.get("autosync-done"):
        return
    st.session_state["autosync-done"] = True
    last = float((d["config"].get("sync") or {}).get("last") or 0)
    if time.time() - last <= 20 * 3600:
        return
    with st.spinner("Checking your banks for new transactions…"):
        try:
            msg, _ = run_sync(person)
        except Exception:  # noqa: BLE001 — never block the app on the feed
            return
    st.session_state["flash-sync"] = msg
    st.rerun()


main()
if st.session_state.get("flash-sync"):
    st.toast(st.session_state.pop("flash-sync"))
