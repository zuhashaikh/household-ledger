"""Ledger rules and math. Pure functions over plain dicts, ported from the Zuha & Aneeq Ledger page.

Transaction dict fields (snake_case):
  id, month, date (YYYY-MM-DD), desc, spend (+ money out, - money in), category (as imported),
  account, mk (merchant key), cat_override, person, project, proj_item, for_line, moved_from,
  statement_id, added_by
"""
from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass, field

PEOPLE = {"zuha": "Zuha", "aneeq": "Aneeq", "shared": "Shared"}
PAYER_LABEL = {"zuha": "Zuha (Chase + pay)", "aneeq": "Aneeq (Wells Fargo)", "shared": "Joint", "unset": "Payer not set"}
# Two sections: Regulars (what used to be Core + Extras I) and Extras (shared 50:50, paid from the big-ticket fund).
# Lines still saved as "Extras I" are read as Regulars.
SECTIONS = [("Home Budget", "Regulars"), ("Extras II (Split 50:50)", "Extras")]
DEFAULT_SECTION = "Extras II (Split 50:50)"
# Paying off a card: the card's own charges are already counted, so the payment (on the checking side) and the
# payment received (on the card side) are never spending.
CARD_PAYMENT = re.compile(r"payment\s*-?\s*thank\s*you|thank\s*you\s*-?\s*payment|automatic payment|"
                          r"(credit\s*c(ar)?d|crd|card)\s*(auto\s*pay|autopay|e?-?payment|e?pay|pmt)|"
                          r"payment to (chase|wells fargo|wf|amex|citi|discover|capital one)|"
                          r"(chase|wells\s*fargo|wf)\s*(credit\s*)?card\s*(auto\s*pay|autopay|payment|pmt|epay)|"
                          r"payment received|amex epayment|discover e-payment|applecard gsbank|"
                          r"citi\s*(card\s*)?(auto\s*pay|autopay|online\s*payment|payment)|capital\s*one\s*(mobile\s*|online\s*)?(pymt|pmt|payment)|"
                          r"crcardpmt|american\s*express\s*(ach\s*)?(pmt|payment)|amex\s*(auto\s*pay|autopay)|barclaycard\s*(pmt|payment)|"
                          r"synchrony\s*(bank\s*)?(pmt|payment)|bilt\s*(pmt|payment)", re.I)
# Moving money between your own accounts.
OWN_TRANSFER = re.compile(r"\bonline transfer\b|\btransfer (to|from) (sav|chk|check|acct|account|my|share|\S*x{2,}|\S*\d{4})|"
                          r"\bxfer\b|moneyline", re.I)
# Money between Zuha and Aneeq, as it appears on each side. It is counted once, on Zuha's accounts.
SPOUSE_NAME = {"zuha": re.compile(r"zuha|shaikh", re.I), "aneeq": re.compile(r"aneeq|cheema", re.I)}
MONEY_MOVE = re.compile(r"zelle|transfer|xfer|venmo|cash app|paypal\s*\*?\s*(transfer|inst xfer)", re.I)
# A credit that undoes an earlier charge: a reversed or returned Zelle, a cancelled payment, a chargeback.
REVERSAL = re.compile(r"revers|returned|\breturn\b|cancel|chargeback|refund|credit adj", re.I)
DONT_COUNT = "Don't count"
# Money that came in and the app can't tell what it is: not a refund it matched, not pay, not a line you picked.
# It doesn't lower spending until you say what it is.
MONEY_IN = "Money in (not sorted)"
# Old card-payment wording, before Citi, Capital One, Amex and others were recognized (for "Why past months changed").
OLD_CARD_PAYMENT = re.compile(r"payment\s*-?\s*thank\s*you|thank\s*you\s*-?\s*payment|automatic payment|"
                              r"(credit\s*c(ar)?d|crd|card)\s*(auto\s*pay|autopay|e?-?payment|e?pay|pmt)|"
                              r"payment to (chase|wells fargo|wf|amex|citi|discover|capital one)|"
                              r"(chase|wells\s*fargo|wf)\s*(credit\s*)?card\s*(auto\s*pay|autopay|payment|pmt|epay)|"
                              r"payment received|amex epayment|discover e-payment|applecard gsbank", re.I)
# Money coming in from outside the household: pay, tax refunds, interest.
INCOME_PAT = re.compile(r"payroll|payrll|\bdir(ect)?\.?\s*dep|direct\s*deposit|salary|\badp\b|gusto|paychex|\bpay\s*roll|"
                        r"tax\s*ref|treas\s*310|irs\s*treas|interest\s*(paid|payment|earned)|dividend", re.I)
DEFAULT_EXCLUDE = re.compile(r"transfer|credit card payment|payment|paycheck|income|deposit|refund reversal", re.I)


def empty_rules() -> dict:
    return {"merchant": {}, "account": {}, "category": {}, "recat": {}, "exclude": {}, "catmap": {},
            "payer": {}, "contrib": [], "accounts": [], "patcat": []}


def norm_rules(r: dict | None) -> dict:
    out = empty_rules()
    out.update(r or {})
    return out


def account_key(label: str) -> str:
    """The same card or bank account can be named differently by a PDF and by the bank feed
    ("Active Cash Visa Signature ••8449" vs "Wells Fargo Active Cash Visa Signature ••8449"): match on the last 4 digits."""
    digits = re.sub(r"\D", "", str(label or ""))
    return digits[-4:] if len(digits) >= 4 else str(label or "").strip().lower()


def merchant_key(desc: str) -> str:
    d = str(desc or "").lower()
    k = d.split("*")[0]
    k = re.sub(r"#\s*\d+", "", k)
    k = re.sub(r"\d{3,}", "", k)
    k = re.sub(r"[^a-z&' ]+", " ", k)
    k = re.sub(r"\s+", " ", k).strip()
    k = " ".join(k.split(" ")[:3])
    return k or d.strip()


_PREFIXES = re.compile(r"^(card purchase with pin|card purchase|debit card purchase|purchase authorized on|pos purchase|pos|recurring payment|ach debit|online transfer to|online payment to|web pymt|sq|tst|sp|py|dd)\b\s*")


def learn_key(desc: str) -> str:
    """Merchant identity for remembered choices: the merchant's name without store numbers, card prefixes
    or reference codes. Keeps the person in Zelle descriptions, so each payee is remembered separately."""
    d = str(desc or "").lower()
    if "*" in d:
        head, tail = d.split("*", 1)
        # Payment processors put the real merchant after the "*" (PAYPAL *EBAY, SQ *CAFE, TST* GRILL).
        processor = head.strip() in {"paypal", "pp", "sq", "tst", "sp", "py", "dd", "ppl", "gglpay", "google", "apl", "venmo"}
        d = tail if processor or len(head.strip()) < 4 else head
    d = re.sub(r"[^a-z0-9&' ]+", " ", d)
    d = _PREFIXES.sub("", d.strip())
    words = [w for w in d.split() if not re.search(r"\d", w) and len(w) > 1 and w not in {"tx", "ca", "wa", "ny", "nj", "nc", "com", "bill"}]
    return " ".join(words[:5]) or d.strip()


def fnv_id(s: str) -> str:
    """Same id scheme as the original page (FNV-1a 32-bit, base 36), so re-imports dedupe against seeded data."""
    h = 2166136261
    for ch in s:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    if h == 0:
        return "0"
    out = ""
    while h:
        h, r = divmod(h, 36)
        out = digits[r] + out
    return out


def month_label(m: str) -> str:
    import calendar
    y, mo = m.split("-")
    return f"{calendar.month_name[int(mo)]} {y}"


@dataclass
class Ledger:
    rules: dict = field(default_factory=empty_rules)
    plan: dict = field(default_factory=lambda: {"budgets": {}, "byMonth": {}, "groups": {}})
    projects: list = field(default_factory=list)
    txns: list = field(default_factory=list)
    fund_cfg: dict = field(default_factory=dict)
    compat: dict = field(default_factory=dict)   # switch recent rule changes off, to see what each one did to past months

    def __post_init__(self):
        self.rules = norm_rules(self.rules)
        self.plan.setdefault("budgets", {})
        self.plan.setdefault("byMonth", {})
        self.plan.setdefault("groups", {})
        for k, v in list(self.plan["groups"].items()):
            if v == "Extras I":
                self.plan["groups"][k] = "Home Budget"
        for p in self.projects or []:
            if p.get("section") == "Extras I":
                p["section"] = "Home Budget"

    # ---------- lookups ----------
    def shift_rules(self) -> list[dict]:
        """Merchants that bill at the end of a month for the next one (e.g. Ota Swim): charges on or after
        `from_day` count toward the following month."""
        r = self.rules.get("shift")
        if r is None:
            r = [{"match": "ota scuba swim", "from_day": 20, "label": "Ota Swim"}]
        return [x for x in r if x and x.get("match")]

    @staticmethod
    def _merchant_root(desc: str) -> str:
        words = [w for w in learn_key(desc).split() if w not in {"www", "the", "card", "purchase"}]
        return words[0] if words else ""

    def refund_matches(self) -> dict[str, dict]:
        """Refunds paired with the earlier charge they reverse: same account, same amount to the cent, same
        merchant, charged within 60 days before. A refund counts in its charge's month so the two net to zero."""
        sig = (len(self.txns), sum(1 for t in self.txns if t.get("spend", 0) < 0))
        if getattr(self, "_refund_sig", None) == sig:
            return self._refund_map
        import datetime as _dt
        day = lambda d: _dt.date.fromisoformat(d).toordinal()
        charges: dict[tuple, list] = {}
        for t in self.txns:
            if t.get("spend", 0) > 0 and not t.get("synthetic"):
                charges.setdefault((t.get("account"), round(t["spend"], 2), self._merchant_root(t.get("desc", ""))), []).append(t)
        used, out = set(), {}
        refunds = sorted((t for t in self.txns if t.get("spend", 0) < 0 and not t.get("synthetic")), key=lambda t: t["date"])
        by_amt: dict[tuple, list] = {}
        for k, v in charges.items():
            by_amt.setdefault((k[0], k[1]), []).extend(v)
        for r in refunds:
            if self.contrib_of(r):
                continue
            d = str(r.get("desc", ""))
            is_zelle, reversal = "zelle" in d.lower(), bool(REVERSAL.search(d))
            if is_zelle and not reversal:
                continue  # money someone sent you, not a refund
            root = self._merchant_root(d)
            near = lambda c: c["id"] not in used and 0 <= day(r["date"]) - day(c["date"]) <= 60
            cands = [c for c in charges.get((r.get("account"), round(-r["spend"], 2), root), []) if near(c)] if root else []
            if not cands and reversal:
                # A reversal is often worded differently from the charge ("Zelle payment reversal", "returned"):
                # same account and amount; for a Zelle, the charge must be a Zelle too, ideally to the same person.
                pool = [c for c in by_amt.get((r.get("account"), round(-r["spend"], 2)), []) if near(c)
                        and (not is_zelle or "zelle" in str(c.get("desc", "")).lower())]
                words = set(learn_key(d).split()) - {"zelle", "payment", "to", "from", "reversal", "returned", "return", "cancelled", "canceled"}
                named = [c for c in pool if words & set(learn_key(c.get("desc", "")).split())]
                cands = named or pool
            if cands:
                c = max(cands, key=lambda c: c["date"])  # the most recent matching charge
                used.add(c["id"])
                out[r["id"]] = c
        self._refund_sig, self._refund_map = sig, out
        return out

    def month_of(self, t: dict) -> str:
        """The month a charge counts in: its own month, unless it was moved by hand, it's a refund of an earlier
        charge (then it counts with that charge), or a next-month rule applies."""
        if t.get("moved_from") or t.get("synthetic"):
            return t["month"]
        if t.get("spend", 0) < 0:
            c = self.refund_matches().get(t.get("id"))
            if c:
                return self.month_of(c)
        d = str(t.get("date") or "")
        base = d[:7] or t.get("month", "")
        key = learn_key(t.get("desc", ""))
        for x in self.shift_rules():
            if str(x["match"]).lower() in key and len(d) >= 10 and int(d[8:10]) >= int(x.get("from_day") or 20):
                y, mo = int(base[:4]), int(base[5:7]) + 1
                return f"{y + (mo > 12)}-{(mo - 1) % 12 + 1:02d}"
        return base

    def shifted(self, t: dict) -> bool:
        return not t.get("moved_from") and not t.get("synthetic") and self.month_of(t) != str(t.get("date", ""))[:7]

    def months(self) -> list[str]:
        return sorted({self.month_of(t) for t in self.parts()})

    def deductions(self) -> list[dict]:
        """Budget lines paid straight out of someone's paycheck, so they never appear on a statement.
        Each counts as spent every month: the given amount, or that month's budget for the line."""
        d = self.rules.get("deductions")
        if d is None:  # not set yet: Zuha's health insurance comes out of her Remote pay
            d = [{"line": "Health Insurance", "who": "zuha"}]
        return [x for x in d if x and x.get("line")]

    def deduction_txns(self, m: str) -> list[dict]:
        out = []
        for x in self.deductions():
            amt = float(x.get("amount") or 0) or float(self.plan_for(m).get(x["line"]) or 0)
            if amt:
                who = x.get("who") or "zuha"
                out.append({"id": f"ded:{m}:{x['line']}", "month": m, "date": f"{m}-01", "synthetic": True,
                            "desc": f"{x['line']} (taken from {PEOPLE.get(who, who)}'s pay)", "spend": amt,
                            "category": x["line"], "cat_override": x["line"], "account": "Paycheck deduction",
                            "payer": who, "person": who if x.get("counts_toward") == "self" else None, "mk": ""})
        return out

    # ---------- money from Aneeq that is expected, or that never counts in Settle up ----------
    def expected_transfers(self) -> list[dict]:
        """Money one of you sends the other every month on a set day. Until the real transfer shows up in the bank
        feed, the app counts it in Settle up anyway (it has often gone through but not appeared yet); once a real
        transfer of the same amount from the same person appears near that day, the real one is used instead.
        Default: Aneeq sends Zuha $1,200 for groceries on the 29th, from November 2026."""
        r = self.rules.get("expected")
        if r is None:
            r = [{"from": "aneeq", "amount": 1200, "day": 29, "for_line": "Grocery", "start": "2026-11"}]
        return [x for x in r if x and x.get("from") and float(x.get("amount") or 0)]

    def not_settle_amounts(self) -> list[dict]:
        """Transfers from Aneeq of these amounts never count in Settle up (within $1).
        Default: the $1,310 he sends for taxes."""
        r = self.rules.get("not_settle")
        if r is None:
            r = [{"from": "aneeq", "amount": 1310, "label": "taxes"}]
        return [x for x in r if x and float(x.get("amount") or 0)]

    def not_settle_rule(self, t: dict) -> dict | None:
        if t.get("synthetic") or t.get("spend", 0) >= 0:
            return None
        for x in self.not_settle_amounts():
            if abs(abs(t["spend"]) - float(x["amount"])) < 1:
                return x
        return None

    def _expected_dues(self, x: dict, upto: str) -> list[datetime.date]:
        """Due dates of one expected transfer, from its start month through month `upto`."""
        y, mo = (int(v) for v in str(x.get("start") or upto).split("-"))
        out = []
        while f"{y:04d}-{mo:02d}" <= upto:
            nn = datetime.date(y + mo // 12, mo % 12 + 1, 1)
            out.append(datetime.date(y, mo, min(int(x.get("day") or 31), (nn - datetime.timedelta(days=1)).day)))
            y, mo = nn.year, nn.month
        return out

    def expected_txns(self, m: str, today: datetime.date | None = None) -> list[dict]:
        """Placeholders for expected transfers that haven't shown up yet. Real transfers (same person, same amount
        within $1) are matched to due dates in date order: each one fills the oldest due date that is still waiting,
        as long as it came no more than 15 days before that date. So a late payment fills the month it was late for,
        an early one fills the month it was early for, and no month ever counts both the placeholder and the real one."""
        today = today or datetime.date.today()
        out = []
        for x in self.expected_transfers():
            if m < str(x.get("start") or "0000-00"):
                continue
            amt = float(x["amount"])
            dues = [d for d in self._expected_dues(x, max(m, today.strftime("%Y-%m"))) if d <= today or d.strftime("%Y-%m") <= m]
            reals = sorted(str(t.get("date", ""))[:10] for t in self.txns
                           if t.get("spend", 0) < 0 and abs(abs(t["spend"]) - amt) < 1
                           and (self.contrib_of(t) or {}).get("from") == x["from"])
            filled = set()
            for r in reals:
                for d in dues:
                    if d not in filled and (d - datetime.timedelta(days=15)).isoformat() <= r:
                        filled.add(d)
                        break
            for d in dues:
                if d.strftime("%Y-%m") != m or d in filled or d > today:
                    continue
                who = PEOPLE.get(x["from"], x["from"])
                out.append({"id": f"exp:{m}:{x['from']}:{int(amt)}", "month": m, "date": d.isoformat(), "synthetic": True,
                            "expected": x["from"], "desc": f"Expected: {who}'s ${amt:,.0f}" + (f" for {x['for_line']}" if x.get("for_line") else "")
                            + " (not in the bank feed yet)", "spend": -amt, "category": "Transfer", "account": "Expected transfer",
                            "payer": "zuha", "for_line": x.get("for_line"), "mk": ""})
        return out

    def split_rules(self) -> list[dict]:
        """Charges that pay for more than one line. Default: Blackbend pays both girls' schools."""
        r = self.rules.get("split")
        if r is None:
            r = [{"match": r"black\s*bend", "lines": ["Khadeeja", "Haniya's School"], "label": "Blackbend school payments"}]
        return [x for x in r if x and x.get("match") and x.get("lines")]

    def split_parts(self, t: dict) -> list[dict] | None:
        """If a split rule applies, the charge's parts, one per line. A charge equal to one line's budget (within $5)
        goes to that line alone; otherwise it's divided in proportion to the lines' budgets that month.
        A line chosen by hand for the charge, or remembered for the merchant, wins over the split.
        A split set by hand on the charge (its "parts") wins over everything."""
        hand = self.hand_parts(t)
        if hand:
            return hand
        if t.get("synthetic") or t.get("cat_override") or t.get("project") or self.learned(t).get("line") or self.learned(t).get("project"):
            return None
        d = str(t.get("desc") or "").lower()
        for x in self.split_rules():
            try:
                if not re.search(x["match"], d):
                    continue
            except re.error:
                continue
            have = set(self.budget_lines())
            lines = [l for l in x["lines"] if l in have]
            if not lines:
                return None
            plan = self.plan_for(self.month_of(t))
            bud = {l: float(plan.get(l) or 0) for l in lines}
            amt = float(t["spend"])
            exact = [l for l in lines if bud[l] and abs(abs(amt) - bud[l]) <= 5]
            if len(lines) == 1 or len(exact) == 1:
                shares = {(exact or lines)[0]: 1.0}
            else:
                tot = sum(bud.values())
                shares = {l: (bud[l] / tot if tot else 1 / len(lines)) for l in lines}
            parts, left = [], amt
            items = list(shares.items())
            for i, (l, f) in enumerate(items):
                a = round(amt * f, 2) if i < len(items) - 1 else round(left, 2)
                left -= a
                parts.append({**t, "id": f"{t['id']}#{i}", "split_of": t["id"], "cat_override": l, "spend": a,
                              "split_note": x.get("label") or "split"})
            return parts
        return None

    @staticmethod
    def hand_split(t: dict) -> list[dict]:
        """The split set by hand on one charge: [{"amt": 2000, "line": "..."} or {"amt": 1000, "project": "<id>"}, ...]."""
        raw = t.get("parts")
        if not raw:
            return []
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                return []
        out = []
        for x in raw if isinstance(raw, list) else []:
            try:
                a = round(float(x.get("amt") or 0), 2)
            except (TypeError, ValueError, AttributeError):
                continue
            if abs(a) >= .005 and (x.get("line") or x.get("project")):
                out.append({"amt": a, "line": x.get("line"), "project": x.get("project")})
        return out

    def hand_parts(self, t: dict) -> list[dict] | None:
        """A charge split by hand: one part per amount, each on its line or big expense. Anything not split
        stays on the charge as it was (its own line or big expense)."""
        if t.get("synthetic") or t.get("cat_override") == DONT_COUNT:
            return None
        spec = self.hand_split(t)
        if not spec:
            return None
        amt = float(t["spend"])
        sign = -1.0 if amt < 0 else 1.0
        parts, left = [], amt
        base = {k: v for k, v in t.items() if k not in ("parts", "cat_override", "project", "proj_item", "for_line")}
        for i, x in enumerate(spec):
            a = round(sign * abs(x["amt"]), 2)
            left = round(left - a, 2)
            p = {**base, "id": f"{t['id']}#{i}", "split_of": t["id"], "spend": a, "split_note": "split by hand"}
            if x.get("project") and self.proj_by_id(x["project"]):
                p["project"] = x["project"]
            else:
                p["cat_override"] = x.get("line") or "Uncategorized"
                p["project"] = "none"
            parts.append(p)
        if abs(left) >= .005:
            rest = {k: v for k, v in t.items() if k != "parts"}
            parts.append({**rest, "id": f"{t['id']}#{len(spec)}", "split_of": t["id"], "spend": left, "split_note": "not split"})
        return parts

    def part_label(self, p: dict) -> str:
        """Where one part of a split charge goes, for showing it."""
        pj = self.proj_of(p)
        return ("★ " + pj["name"]) if pj else str(p.get("cat_override") or self.cat_of(p))

    def catchup_lines(self) -> list[str]:
        """Lines paid as a monthly fee, where a payment first covers its own month, then any earlier month still
        unpaid, then the months ahead. Default: every line with "school" in its name."""
        r = self.rules.get("catchup")
        if r is None:
            r = [l for l in self.budget_lines() if "school" in l.lower()]
        return [l for l in r if l]

    def _catchup(self, parts: list[dict]) -> list[dict]:
        lines = set(self.catchup_lines())
        if not lines:
            return parts
        ledger_months = sorted({self.month_of(t) for t in self.txns}) if self.txns else []
        if not ledger_months:
            return parts
        first = ledger_months[0]
        keep, by_line = [], {}
        for t in parts:
            c = self.cat_of(t) if not (self.contrib_of(t) or self.proj_of(t)) else None
            if c in lines and float(t.get("spend") or 0) > 0:
                by_line.setdefault(c, []).append(t)
            else:
                keep.append(t)
        for line, ts in by_line.items():
            filled: dict[str, float] = {}
            bud = lambda mo: float(self.plan_for(mo).get(line) or 0)
            for t in sorted(ts, key=lambda t: (self.month_of(t), t.get("date", ""), t["id"])):
                own, amt = self.month_of(t), float(t["spend"])
                earlier, mo = [], first
                while mo < own:
                    earlier.append(mo)
                    mo = self._next(mo)
                later, mo = [], self._next(own)
                for _ in range(24):
                    later.append(mo)
                    mo = self._next(mo)
                alloc: list[tuple[str, float]] = []
                for mo in [own] + earlier + later:
                    room = bud(mo) - filled.get(mo, 0.0)
                    if room <= .005:
                        continue
                    a = round(min(room, amt), 2)
                    alloc.append((mo, a))
                    filled[mo] = filled.get(mo, 0.0) + a
                    amt = round(amt - a, 2)
                    if amt <= .005:
                        break
                if amt > .005 or not alloc:  # nothing budgeted anywhere: it stays in its own month
                    alloc.append((own, amt))
                    filled[own] = filled.get(own, 0.0) + amt
                if len(alloc) == 1 and alloc[0][0] == own:
                    keep.append(t)
                    continue
                for mo, a in alloc:
                    keep.append({**t, "id": f"{t['id']}@{mo}", "catchup_of": t.get("split_of") or t["id"], "spend": a,
                                 "cat_override": line, "month": mo, "moved_from": own, "paid_on": t.get("date"),
                                 "catchup_note": "paid in " + month_label(own) if mo != own else ""})
        return keep

    def parts(self) -> list[dict]:
        """Every charge as it counts: split across lines where a split rule applies, and school payments spread
        over the months they pay for."""
        key = (id(self.txns), len(self.txns), id(self.plan), id(self.rules))
        if getattr(self, "_parts_key", None) != key:
            base = [p for t in self.txns for p in (self.split_parts(t) or [t])]
            self._parts = self._catchup(base)
            self._parts_key = key
        return self._parts

    def months_paid_for(self, t: dict) -> list[tuple[str, float]]:
        """For one charge (as stored), the months its money counts in, when spread by the catch-up rule."""
        out = [(p["month"], p["spend"]) for p in self.parts() if p.get("catchup_of") == t["id"]]
        return sorted(out)

    def month_txns(self, m: str, with_deductions: bool = True, split: bool = True) -> list[dict]:
        if split:
            own = [t for t in self.parts() if self.month_of(t) == m]
        else:
            own = [t for t in self.txns if self.month_of(t) == m]
        return own + (self.deduction_txns(m) + self.expected_txns(m) if with_deductions and own else [])

    def plan_for(self, m: str) -> dict:
        return self.plan["byMonth"].get(m) or self.plan["budgets"]

    def budget_lines(self) -> list[str]:
        s = set(self.plan["budgets"])
        for v in self.plan["byMonth"].values():
            s |= set(v)
        return sorted(s, key=str.lower)

    def all_categories(self, m: str | None = None) -> list[str]:
        s = set(self.plan["budgets"]) | (set(self.plan_for(m)) if m else set())
        for t in self.txns:
            s.add(self.cat_of(t))
        return sorted(s, key=str.lower)

    def accounts(self) -> list[str]:
        return sorted({t["account"] for t in self.txns if t.get("account")})

    def section_of(self, cat: str) -> str:
        g = self.plan["groups"].get(cat)
        return g if any(k == g for k, _ in SECTIONS) else "other"

    # ---------- classification ----------
    def payee_rules(self) -> list[dict]:
        """Payees whose money always goes to one line, over anything remembered for the merchant.
        Default: Zelle to Daheem Din is couple's therapy."""
        r = self.rules.get("payee_line")
        if r is None:
            r = [{"match": "daheem din", "line": "Couple's Therapy"}]
        return [x for x in r if x and x.get("match") and x.get("line")]

    def fixed_line(self, t: dict) -> str | None:
        if t.get("synthetic") or t.get("spend", 0) <= 0:
            return None
        d = re.sub(r"\s+", " ", str(t.get("desc") or "").lower())
        return next((x["line"] for x in self.payee_rules() if re.sub(r"\s+", " ", str(x["match"]).lower().strip()) in d), None)

    def pat_cat(self, t: dict) -> str | None:
        d = str(t.get("desc") or "").lower().replace("-", "")
        for r in self.rules.get("patcat") or []:
            if not r or not r.get("match") or not r.get("cat"):
                continue
            try:
                if re.search(r"\b" + r["match"] + r"\b", d) and not (r.get("not") and re.search(r["not"], d)):
                    return r["cat"]
            except re.error:
                continue
        return None

    def learned(self, t: dict) -> dict:
        return (self.rules.get("learn") or {}).get(learn_key(t.get("desc", ""))) or {}

    def never_spending(self, t: dict) -> str | None:
        """Lines that must never count as spending, whatever a category or remembered choice says:
        card payments, transfers between your own accounts, and money between you on Aneeq's accounts
        (it's already counted once, from Zuha's side)."""
        if t.get("synthetic"):
            return None
        off = self.offset_of(t)
        if off:
            return off["cat"]   # e.g. Durham: the Devon Bank payment and Melissa's Zelles cancel out; neither is household money
        d = str(t.get("desc") or "")
        if self.payer_of(t) == "aneeq" and MONEY_MOVE.search(d) and SPOUSE_NAME["zuha"].search(d):
            return "Transfer"
        if (OLD_CARD_PAYMENT if self.compat.get("cards") else CARD_PAYMENT).search(d):
            return "Credit Card Payment"
        if self.compat.get("income"):
            return None
        if t.get("is_income") == "1" or (float(t.get("spend") or 0) < 0 and str(t.get("is_income") or "") != "0"
                                         and (INCOME_PAT.search(d) or self.income_source(t))
                                         and not (MONEY_MOVE.search(d) and (SPOUSE_NAME["zuha"].search(d) or SPOUSE_NAME["aneeq"].search(d)))):
            return "Income"   # pay, a tax refund, interest: money in, never negative spending
        other = {"zuha": "aneeq", "aneeq": "zuha"}.get(self.payer_of(t) or "")
        if OWN_TRANSFER.search(d) and other and not SPOUSE_NAME[other].search(d):
            return "Transfer"
        return None

    def cat_of(self, t: dict) -> str:
        if self.is_loan(t):
            return "Transfer"  # a loan between you is never spending; it's tracked on its own (see loan())
        if not t.get("cat_override") and t.get("spend", 0) < 0 and not t.get("synthetic"):
            orig = self.refund_matches().get(t.get("id"))
            if orig:  # a refund or reversal counts on the same line as the charge it undoes
                return self.cat_of(orig)
        known = (t.get("cat_override") or self.never_spending(t) or self.fixed_line(t) or self.learned(t).get("line") or self.pat_cat(t)
                 or self.rules["recat"].get(t.get("mk", "")))
        if known:
            return known
        if (float(t.get("spend") or 0) < 0 and not t.get("synthetic") and not self.compat.get("money_in")
                and self.contrib_of(t) is None):
            return MONEY_IN   # a credit nobody has sorted: it doesn't lower spending until you say what it is
        return self.rules["catmap"].get(t.get("category", "")) or t.get("category") or "Uncategorized"

    def is_excluded(self, cat: str) -> bool:
        if cat in (DONT_COUNT, MONEY_IN) or any(cat == o["cat"] for o in self.offset_rules()):
            return True
        v = self.rules["exclude"].get(cat)
        if v is True or v is False:
            return v
        if cat and (cat in self.plan["groups"] or cat in self.plan["budgets"]):
            return False  # a budget line you named (e.g. "Loan Repayment") is spending, even if its name says "payment"
        return bool(DEFAULT_EXCLUDE.search(cat or ""))

    def resolve(self, t: dict) -> tuple[str | None, str]:
        if t.get("person"):
            return t["person"], "this transaction only"
        if self.learned(t).get("who"):
            return self.learned(t)["who"], "remembered for this merchant"
        mk = t.get("mk", "")
        if self.rules["merchant"].get(mk):
            return self.rules["merchant"][mk], "merchant rule"
        if t.get("account") and self.rules["account"].get(t["account"]):
            return self.rules["account"][t["account"]], "account rule"
        c = self.cat_of(t)
        if self.rules["category"].get(c):
            return self.rules["category"][c], "line owner"
        pay = None if self.compat.get("payer") else self.payer_of(t)
        if pay:  # nobody picked a person: it counts toward whoever's account paid it
            return pay, "paid from their account"
        return None, "not assigned yet"

    def payer_of(self, t: dict) -> str | None:
        return t.get("payer") or self.rules["payer"].get(t.get("account") or "") or None

    def contrib_of(self, t: dict) -> dict | None:
        """Money one of you sent the other, counted once and only on Zuha's side:
        from Aneeq = money coming INTO one of Zuha's accounts; from Zuha = money going OUT of one of her accounts.
        The same transfer on Aneeq's own account is ignored, so it's never counted twice, and a description
        match in the wrong direction (e.g. a payment that merely mentions Wells Fargo) doesn't count."""
        if not t.get("spend") or self.is_loan(t) or t.get("not_between") or t.get("cat_override") == DONT_COUNT or (t.get("income") and not t.get("synthetic")):
            return None  # "Zuha's income" (e.g. a tax refund he passed on) is hers: it doesn't pay down what Aneeq owes
        if t.get("expected"):
            return {"from": t["expected"], "match": "expected"}
        if self.not_settle_rule(t) and t.get("spend", 0) < 0:
            return None
        if self.payer_of(t) == "aneeq":
            return None
        if t.get("between"):  # set on Settle up: counts in the dues whatever the description says
            return {"from": "zuha" if t["spend"] > 0 else "aneeq", "match": "set by hand"}
        d = str(t.get("desc") or "").lower()
        for r in self.rules.get("contrib") or []:
            if not (r and r.get("match") and str(r["match"]).lower() in d):
                continue
            if r.get("from") == "aneeq" and t["spend"] < 0:
                return r
            if r.get("from") == "zuha" and t["spend"] > 0:
                return r
        return None

    def transfers(self, m: str) -> list[dict]:
        """Every transaction counted as money between you in month m."""
        txns = self.month_txns(m, with_deductions=False)
        txns += self.expected_txns(m) if txns else []
        return [{**t, "dir": self.contrib_of(t)["from"]} for t in txns if self.contrib_of(t)]

    # ---------- big expenses ----------
    def proj_by_id(self, pid: str | None) -> dict | None:
        return next((p for p in self.projects if p.get("id") == pid), None) if pid else None

    def proj_rules(self) -> list[dict]:
        """Charges that always count toward a big expense, matched on the description (a regular expression).
        Default: PayPal pay-later repayments from Chase and Wayfair go to Furniture."""
        r = self.rules.get("projrule")
        if r is None:
            r = [{"match": r"pypl\s*paymthly|paypal\s*pay\s*monthly|pay\s*in\s*4|payin4|wayfair", "project": "furniture",
                  "label": "PayPal pay-later & Wayfair"}]
        return [x for x in r if x and x.get("match") and self.proj_by_id(x.get("project"))]

    def proj_of(self, t: dict) -> dict | None:
        if t.get("synthetic"):
            return None
        if t.get("project"):
            return self.proj_by_id(t["project"])  # "none" means taken off a big expense on purpose
        lrn = self.learned(t)
        pid = lrn.get("project")
        if pid and self.proj_by_id(pid):
            return self.proj_by_id(pid)
        if lrn.get("line"):  # a remembered budget line wins over the automatic big-expense rules
            return None
        d = str(t.get("desc") or "").lower()
        for x in self.proj_rules():
            try:
                if re.search(x["match"], d):
                    return self.proj_by_id(x["project"])
            except re.error:
                continue
        return None

    @staticmethod
    def fund_amt(f: dict) -> float:
        if f.get("months"):
            return sum(float(v or 0) for v in f["months"].values())
        return float(f.get("amount") or 0)

    def fund_owner(self, f: dict) -> str:
        if f.get("line"):
            return self.rules["category"].get(f["line"]) or "shared"
        return f.get("owner") or "shared"

    def proj_stats(self, p: dict) -> dict:
        est = sum(float(i.get("est") or 0) for i in p.get("items") or [])
        fz = fa = 0.0
        for f in p.get("funding") or []:
            a, o = self.fund_amt(f), self.fund_owner(f)
            if o == "zuha":
                fz += a
            elif o == "aneeq":
                fa += a
            else:
                fz += a / 2
                fa += a / 2
        funded = fz + fa
        short = est - funded
        base = funded + max(0.0, short)
        plan_pct = (fz + max(0.0, short) / 2) / base if base else 0.5
        sp = p.get("split") or "even"
        if sp == "custom":
            z_pct = min(1.0, max(0.0, float(p.get("zuha_pct") or 50) / 100))
        else:
            z_pct = {"zuha": 1.0, "aneeq": 0.0, "plan": plan_pct}.get(sp, 0.5)  # default: 50:50
        txns = sorted([t for t in self.parts() if (self.proj_of(t) or {}).get("id") == p["id"] and not self.contrib_of(t)], key=lambda t: t["date"])
        spent = sum(t["spend"] for t in txns)
        names = {i["name"] for i in p.get("items") or []}
        by_item: dict[str, float] = {}
        unmatched = 0.0
        for t in txns:
            if t.get("proj_item") in names:
                by_item[t["proj_item"]] = by_item.get(t["proj_item"], 0) + t["spend"]
            else:
                unmatched += t["spend"]
        return {"est": est, "funded": funded, "fz": fz, "fa": fa, "short": short, "plan_pct": plan_pct,
                "z_pct": z_pct, "spent": spent, "txns": txns, "by_item": by_item, "unmatched": unmatched}

    def tx_z_share(self, t: dict, pj: dict) -> float:
        it = next((i for i in pj.get("items") or [] if i.get("name") == t.get("proj_item")), None) if t.get("proj_item") else None
        if it and it.get("who"):
            return {"zuha": 1.0, "aneeq": 0.0}.get(it["who"], 0.5)
        return self.proj_stats(pj)["z_pct"]

    def asides_for(self, m: str) -> dict[str, list[dict]]:
        """Money reserved on regular lines for big expenses. Replaced by the Extras II fund, so nothing is reserved
        any more (kept so older saved plans still load)."""
        if True:
            return {}
        out: dict[str, list[dict]] = {}
        for p in self.projects:
            for f in p.get("funding") or []:
                if f.get("line") and f.get("months") and float(f["months"].get(m) or 0):
                    out.setdefault(f["line"], []).append({"name": p["name"], "amt": float(f["months"][m])})
        return out

    # ---------- month math ----------
    def compute(self, m: str) -> dict:
        cats: dict[str, dict] = {}
        tot = dict(zuha=0.0, aneeq=0.0, shared=0.0, none=0.0, all=0.0)
        paid = dict(zuha=0.0, aneeq=0.0, shared=0.0, unset=0.0)
        settle = dict(net=0.0, skipped=0.0, aneeq_to_zuha=0.0, zuha_to_aneeq=0.0, big=0.0, aneeq_for_big=0.0,
                      by={"Home Budget": 0.0, "Extras I": 0.0, DEFAULT_SECTION: 0.0, "other": 0.0}, x2_total=0.0, x2_aneeq=0.0, income_to_zuha=0.0, items=[])
        unassigned = 0

        def new_row(c):
            return {"cat": c, "zuha": 0.0, "aneeq": 0.0, "shared": 0.0, "none": 0.0, "all": 0.0,
                    "paid": dict(zuha=0.0, aneeq=0.0, shared=0.0, unset=0.0)}

        share = lambda who, x: x if who == "zuha" else x / 2 if who == "shared" else 0.0
        for t in self.month_txns(m):
            cb = self.contrib_of(t)
            if cb:
                amt = abs(t["spend"])
                if cb.get("from") == "aneeq":
                    settle["aneeq_to_zuha"] += amt
                    settle["net"] -= amt
                    if t.get("income"):  # e.g. a tax refund he passed on: pays his dues, but it's Zuha's income
                        settle["income_to_zuha"] += amt
                    if self.proj_of(t):
                        settle["aneeq_for_big"] += amt
                else:
                    settle["zuha_to_aneeq"] += amt
                    settle["net"] += amt
                continue
            pj = self.proj_of(t)
            if pj:
                pay = self.payer_of(t)
                zp = self.tx_z_share(t, pj)
                paid[pay or "unset"] += t["spend"]
                settle["big"] += t["spend"]
                if pay:
                    pz = 1.0 if pay == "zuha" else 0.5 if pay == "shared" else 0.0
                    settle["net"] += (pz - zp) * t["spend"]
                    if abs((pz - zp) * t["spend"]) >= .005:
                        settle["items"].append({"label": "★ " + pj["name"], "delta": (pz - zp) * t["spend"], "t": t,
                                                "how": f"{PEOPLE.get(pay, pay)} paid · Zuha's share {zp * 100:.0f}%"})
                    sec = pj.get("section") or DEFAULT_SECTION
                    settle["by"][sec if sec in settle["by"] else "other"] += (pz - zp) * t["spend"]
                    if sec == DEFAULT_SECTION:
                        settle["x2_total"] += t["spend"]
                        settle["x2_aneeq"] += (1 - pz) * t["spend"]
                else:
                    settle["skipped"] += t["spend"]
                continue
            c = self.cat_of(t)
            if self.is_excluded(c):
                continue
            p, _ = self.resolve(t)
            k = p or "none"
            if not p:
                unassigned += 1
            row = cats.setdefault(c, new_row(c))
            row[k] += t["spend"]
            row["all"] += t["spend"]
            tot[k] += t["spend"]
            tot["all"] += t["spend"]
            pay = self.payer_of(t)
            row["paid"][pay or "unset"] += t["spend"]
            paid[pay or "unset"] += t["spend"]
            if p and pay:
                settle["net"] += share(pay, t["spend"]) - share(p, t["spend"])
                if abs(share(pay, t["spend"]) - share(p, t["spend"])) >= .005:
                    owner = {"zuha": "on Zuha's name, support she covers for him", "aneeq": "Aneeq's line", "shared": "shared, half each"}.get(p, p)
                    settle["items"].append({"label": c, "delta": share(pay, t["spend"]) - share(p, t["spend"]), "t": t,
                                            "how": f"{PEOPLE.get(pay, pay)} paid · {owner}"})
                settle["by"][self.section_of(c)] += share(pay, t["spend"]) - share(p, t["spend"])
                if self.section_of(c) == DEFAULT_SECTION:
                    settle["x2_total"] += t["spend"]
                    settle["x2_aneeq"] += t["spend"] if pay == "aneeq" else t["spend"] / 2 if pay == "shared" else 0.0
            else:
                settle["skipped"] += t["spend"]
        for c, v in self.plan_for(m).items():
            if c not in cats and float(v or 0) > 0 and not self.is_excluded(c):
                cats[c] = new_row(c)
        return {"cats": list(cats.values()), "tot": tot, "paid": paid, "settle": settle, "unassigned": unassigned}

    def budget_rows(self, m: str) -> list[dict]:
        """One row per budget line / category for the month, ordered by section like the sheet."""
        res = self.compute(m)
        bm, asides = self.plan_for(m), self.asides_for(m)
        order = {k: i for i, (k, _) in enumerate(SECTIONS)}
        rows = []
        for r in res["cats"]:
            planned = float(bm.get(r["cat"]) or 0)
            ad = asides.get(r["cat"], [])
            ad_sum = sum(a["amt"] for a in ad)
            avail = max(0.0, planned - ad_sum)
            g = self.plan["groups"].get(r["cat"]) or ("Other budget lines" if planned else "Not in the budget")
            rows.append({**r, "section": g, "planned": planned, "set_aside": ad_sum,
                         "set_aside_for": ", ".join(f"{a['name']} {a['amt']:,.0f}" for a in ad),
                         "available": avail, "left": avail - r["all"], "owner": self.rules["category"].get(r["cat"]),
                         "_o": order.get(g, 50 if g == "Other budget lines" else 99)})
        rows.sort(key=lambda x: (x["_o"], -x["planned"], -x["all"], x["cat"].lower()))
        return rows

    def section_matrix(self, m: str) -> dict:
        rows: dict[str, dict] = {}
        z = lambda: dict(zuha=0.0, aneeq=0.0, shared=0.0, unset=0.0)

        def add(key, who, amt):
            rows.setdefault(key, z())[who] += amt

        for t in self.month_txns(m):
            if self.contrib_of(t):
                continue
            pay = self.payer_of(t) or "unset"
            pj = self.proj_of(t)
            if pj:
                add("big:" + (pj.get("section") or DEFAULT_SECTION), pay, t["spend"])
                add("proj:" + pj["id"], pay, t["spend"])
                continue
            c = self.cat_of(t)
            if self.is_excluded(c):
                continue
            add(self.section_of(c), pay, t["spend"])
        budget: dict[str, float] = {}
        asides, aside_tot = self.asides_for(m), 0.0
        for c, v in self.plan_for(m).items():
            if self.is_excluded(c):
                continue
            a = sum(x["amt"] for x in asides.get(c, []))
            aside_tot += a
            key = self.section_of(c)
            budget[key] = budget.get(key, 0) + max(0.0, float(v or 0) - a)
        return {"rows": rows, "budget": budget, "aside_tot": aside_tot}

    def person_budget(self, m: str, who: str) -> dict:
        """One person's budget check for a month: their lines plus half of shared lines (net of money set aside
        for big expenses) against the spending that counts toward them. Big expenses are left out (paid from the
        set-asides); spending they own that isn't on a budget line is included as unbudgeted."""
        res = self.compute(m)
        plan, asides = self.plan_for(m), self.asides_for(m)
        rows, cats = [], {r["cat"]: r for r in res["cats"]}
        for c in sorted(set(plan) | set(cats)):
            if self.is_excluded(c) or self.plan["groups"].get(c) == DEFAULT_SECTION:
                continue
            owner = self.rules["category"].get(c)
            share = 1.0 if owner == who else 0.5 if owner == "shared" else 0.0
            avail = max(0.0, float(plan.get(c) or 0) - sum(a["amt"] for a in asides.get(c, [])))
            r = cats.get(c)
            spent = (r[who] + r["shared"] / 2) if r else 0.0
            budget = avail * share
            if budget or abs(spent) >= .5:
                rows.append({"line": c, "owner": owner, "share": share, "budget": budget, "spent": spent,
                             "on_plan": c in plan, "section": self.plan["groups"].get(c) or ("Other budget lines" if c in plan else "Not in the budget")})
        budget = sum(r["budget"] for r in rows)
        spent = sum(r["spent"] for r in rows)
        return {"rows": rows, "budget": budget, "spent": spent, "left": budget - spent,
                "unassigned": res["tot"]["none"], "paid_by_them": res["paid"].get(who, 0.0)}

    SETTLE_ORDER = [("carried", "Owed from earlier months"), ("Home Budget", "Regulars"),
                    (DEFAULT_SECTION, "Extras and big expenses"), ("other", "Other (not on a budget line)"),
                    ("sent", "Money Zuha sent him")]

    def settle_rows(self) -> list[dict]:
        """Aneeq's dues to Zuha, month by month, and where his payments went. No tagging needed.
        Dues per section: his lines, his half of shared lines and his share of big expenses that Zuha paid, less
        Zuha's share of anything he paid. Money Zuha sends him is also due.
        Money he sends pays, in order: anything owed from earlier months, Core, Extras I, Extras II (incl. big
        expenses), other, money Zuha sent him. What's left goes to more of that month's Extras II and big expenses
        (he simply paid more than half of them; x2_pct says how much), up to all of what Zuha paid there. Then, while
        the Extras II fund is in deficit, toward Extras II Zuha paid in earlier months that he hasn't covered (up to the
        deficit). Only what's left after that is credit for next month.
        If he paid more toward Zuha's side than she paid of his (her half of shared lines, and the lines she covers
        to support him), that covers his dues first, including anything owed from earlier months; whatever is left
        becomes credit toward next month's dues (support_credit). Zuha never owes him money: it's only credit.
        running > 0: he owes Zuha. running < 0: he has credit."""
        fund_end = {r["month"]: r["balance"] for r in self.fund()["rows"]}
        pool = 0.0   # Extras II Zuha paid in earlier months that Aneeq hasn't covered
        bal, out = 0.0, []
        for m in self.months():
            s = self.compute(m)["settle"]
            by = dict(s["by"])
            dues = {"carried": max(0.0, bal), **{k: max(0.0, v) for k, v in by.items()}, "sent": s["zuha_to_aneeq"]}
            spend_extra = sum(-v for v in by.values() if v < 0)       # his extra spending, by section
            cash = s["aneeq_to_zuha"] + max(0.0, -bal)                 # money he sent + credit carried in
            alloc = []
            for key, label in self.SETTLE_ORDER:
                due = dues.get(key, 0.0)
                from_spend = 0.0 if (key == "carried" and self.compat.get("support")) else min(due, spend_extra)
                spend_extra -= from_spend
                from_cash = min(due - from_spend, cash)
                cash -= from_cash
                alloc.append({"key": key, "label": label, "due": due, "covered_by_spending": from_spend,
                              "paid": from_cash, "unpaid": due - from_spend - from_cash})
            x2a = next(a for a in alloc if a["key"] == DEFAULT_SECTION)
            total = s["x2_total"]
            his_x2 = s["x2_aneeq"] + min(0.0, by[DEFAULT_SECTION]) + (x2a["due"] - x2a["unpaid"])   # what he's covered of Extras II
            extra_x2 = min(cash, max(0.0, total - his_x2)) if total > 0 else 0.0
            cash -= extra_x2
            his_x2 += extra_x2
            x2_pct = his_x2 / total if total > 0 else None
            # Then, while the Extras II fund is in deficit, toward Extras II that Zuha paid in earlier months.
            deficit = max(0.0, -fund_end.get(m, 0.0))
            to_deficit = min(cash, pool, deficit)
            cash -= to_deficit
            pool -= to_deficit
            pool += max(0.0, total - his_x2)
            unpaid = sum(a["unpaid"] for a in alloc)
            start = bal
            support_credit = 0.0 if self.compat.get("support") else spend_extra   # what he paid toward Zuha's side beyond his dues: credit for next month
            credit = cash + support_credit
            bal = unpaid if unpaid > 0.005 else (-credit if credit > 0.005 else 0.0)
            due_month = sum(max(0.0, v) for v in by.values()) + s["zuha_to_aneeq"]
            out.append({"month": m, "gross": s["net"] + s["aneeq_to_zuha"] - s["zuha_to_aneeq"],
                        "he_sent": s["aneeq_to_zuha"], "you_sent": s["zuha_to_aneeq"],
                        "due": max(0.0, s["net"] + s["aneeq_to_zuha"]), "due_by_section": due_month,
                        "net": bal - start, "absorbed": 0.0, "support_credit": support_credit, "cash_credit": cash, "start": start, "running": bal,
                        "x2_total": total, "x2_his": his_x2, "x2_extra": extra_x2, "x2_pct": x2_pct,
                        "x2_deficit": deficit, "x2_to_deficit": to_deficit, "x2_pool": pool,
                        "alloc": alloc, "skipped": s["skipped"]})
        return out

    CHANGES = [("support", "Extra Aneeq pays toward Zuha's side carries forward as credit"),
               ("cards", "More card payments recognized (Citi, Capital One, Amex and others) and not counted as spending"),
               ("income", "Pay, tax refunds and interest no longer lower spending"),
               ("money_in", "Money in that nobody sorted no longer lowers spending"),
               ("payer", "Charges nobody assigned count toward whoever's account paid")]

    def why_changed(self) -> list[dict]:
        """For each recent rule change: rerun Settle up with just that change undone, and report every month where
        Aneeq's balance at the end of the month would differ. diff > 0: the change raised what he owes."""
        now = {r["month"]: r for r in self.settle_rows()}
        out = []
        for key, label in self.CHANGES + [("all", "All of the above together")]:
            flags = {k: True for k, _ in self.CHANGES} if key == "all" else {key: True}
            old = Ledger(rules=self.rules, plan=self.plan, projects=self.projects, txns=self.txns,
                         fund_cfg=self.fund_cfg, compat=flags)
            months = []
            for r in old.settle_rows():
                n = now.get(r["month"])
                if n and abs(n["running"] - r["running"]) >= 0.5:
                    months.append({"month": r["month"], "before": r["running"], "now": n["running"],
                                   "diff": n["running"] - r["running"]})
            out.append({"key": key, "label": label, "months": months})
        return out

    def _loan_map(self) -> dict:
        """Which transfers are the loan. Either copy of a transfer can be marked Loan: the one on Zuha's account or
        the one on Aneeq's. It's counted once, from Zuha's copy when there is one (same amount, opposite direction,
        within 5 days); otherwise from Aneeq's copy."""
        key = (id(self.txns), len(self.txns))
        if getattr(self, "_loan_key", None) == key:
            return self._loan
        import datetime as _dt
        day = lambda t: _dt.date.fromisoformat(str(t.get("date"))[:10]).toordinal()
        real = [t for t in self.txns if not t.get("synthetic") and abs(float(t.get("spend") or 0)) >= .005 and t.get("date")]
        hers = [t for t in real if self.payer_of(t) != "aneeq"]
        his = [t for t in real if self.payer_of(t) == "aneeq"]

        def twin(t, pool):
            return next((x for x in pool if abs(abs(x["spend"]) - abs(t["spend"])) < .01 and (x["spend"] > 0) != (t["spend"] > 0)
                         and abs(day(x) - day(t)) <= 5), None)
        zuha_ids, aneeq_only, used = set(), [], set()
        for t in hers:
            if t.get("loan"):
                zuha_ids.add(t["id"])
        for a in his:
            if not a.get("loan"):
                continue
            z = twin(a, [x for x in hers if x["id"] not in used])
            if z:
                zuha_ids.add(z["id"])
                used.add(z["id"])
            else:
                aneeq_only.append(a)
        self._loan, self._loan_key = {"zuha": zuha_ids, "aneeq_only": {t["id"] for t in aneeq_only}}, key
        return self._loan

    def manual_loans(self) -> list[dict]:
        return [x for x in self.rules.get("loans") or [] if x and float(x.get("amount") or 0)]

    def loan_candidates(self, days: int = 365) -> list[dict]:
        """Transfers that could be the loan or a repayment: money moving between your accounts and his, newest first."""
        import datetime as _dt
        since = (_dt.date.today() - _dt.timedelta(days=days)).isoformat()
        out = [t for t in self.txns if not t.get("synthetic") and abs(float(t.get("spend") or 0)) >= 50 and str(t.get("date", "")) >= since
               and (self.is_loan(t) or self.contrib_of(t) or MONEY_MOVE.search(str(t.get("desc") or "")))]
        return sorted(out, key=lambda t: (t.get("date", ""), t["id"]), reverse=True)

    # ---------- income ----------
    def income_sources(self) -> list[dict]:
        """Payers whose deposits are always income, as regular expressions on the description. Default: Zuha's pay from
        Remote (but not a Chase "remote online deposit", which is a mobile check deposit)."""
        r = self.rules.get("income_sources")
        if r is None:
            r = [{"match": r"\bremote\b(?!\s*online\s*dep)", "label": "Remote (Zuha's pay)"}]
        return [x for x in r if x and x.get("match")]

    def income_source(self, t: dict) -> dict | None:
        d = str(t.get("desc") or "")
        for x in self.income_sources():
            try:
                if re.search(x["match"], d, re.I):
                    return x
            except re.error:
                continue
        return None

    def not_income_reason(self, t: dict) -> str:
        """Why a deposit isn't counted as income, in plain words (for the Income tab)."""
        d = str(t.get("desc") or "")
        if str(t.get("is_income") or "") == "0":
            return "you unticked it"
        if self.is_loan(t):
            return "it's the loan"
        if self.contrib_of(t) or t.get("not_between") or t.get("between"):
            return "it's money between you (see Settle up)"
        if CARD_PAYMENT.search(d):
            return "it looks like a card payment"
        if OWN_TRANSFER.search(d):
            return "it looks like a move between your own accounts"
        if self.refund_matches().get(t.get("id")):
            return "it's a refund of a purchase"
        if MONEY_MOVE.search(d) and (SPOUSE_NAME["zuha"].search(d) or SPOUSE_NAME["aneeq"].search(d)):
            return "it's money between you"
        return "not recognized as pay; tick it if it is"

    def income_of(self, t: dict) -> str | None:
        """Whose income this deposit is, if it's household income: money in from outside the two of you (pay, a tax
        refund, interest). Found automatically by its description, or set by hand on the Income tab (is_income).
        Never money between you, a loan, a move between your own accounts, a card payment, or a refund."""
        if t.get("synthetic") or float(t.get("spend") or 0) >= 0:
            return None
        flag = str(t.get("is_income") or "")
        if flag == "0" or self.offset_of(t):
            return None
        who = self.payer_of(t) or "unset"
        if t.get("income"):
            return "zuha"   # set on Settle up: money from Aneeq that is Zuha's income (e.g. her tax refund he passed on)
        if flag == "1":
            return who
        if who == "aneeq" and self._passed_on(t):
            return None     # he passed it on to Zuha, and it's counted once, as hers
        if self.income_source(t) and not (self.is_loan(t) or self.contrib_of(t)):
            return who   # a payer you've said is always income
        d = str(t.get("desc") or "")
        if (self.is_loan(t) or self.contrib_of(t) or t.get("not_between") or t.get("between") or OWN_TRANSFER.search(d)
                or CARD_PAYMENT.search(d) or self.refund_matches().get(t.get("id"))
                or (MONEY_MOVE.search(d) and (SPOUSE_NAME["zuha"].search(d) or SPOUSE_NAME["aneeq"].search(d)))):
            return None
        return who if INCOME_PAT.search(d) else None

    def _passed_on(self, t: dict) -> bool:
        """A deposit on Aneeq's account that he then sent on to Zuha, where she marked that transfer Zuha's income
        (same amount, within 14 days after). It's counted once, as hers."""
        if "_passed" not in self.__dict__:
            self.__dict__["_passed"] = [x for x in self.txns if x.get("income") and not x.get("synthetic") and float(x.get("spend") or 0) < 0]
        try:
            d0 = datetime.date.fromisoformat(str(t["date"])[:10])
        except (KeyError, ValueError):
            return False
        for x in self._passed:
            try:
                d1 = datetime.date.fromisoformat(str(x["date"])[:10])
            except (KeyError, ValueError):
                continue
            if abs(abs(float(x["spend"])) - abs(float(t["spend"]))) < 1 and 0 <= (d1 - d0).days <= 14:
                return True
        return False

    def income(self, m: str) -> dict:
        """Household income for month m, by person. Take-home pay as deposited, plus what was taken from pay before
        it arrived (e.g. the FSA), since that is counted as spending: so income minus spending is what was left."""
        rows = []
        raw = self.month_txns(m, with_deductions=False, split=False)
        for t in raw:
            who = self.income_of(t)
            if who:
                rows.append({"t": t, "who": who, "amount": -float(t["spend"]), "kind": "deposit"})
        for t in self.deduction_txns(m) if raw else []:
            rows.append({"t": t, "who": t.get("payer") or "zuha", "amount": float(t["spend"]), "kind": "from pay"})
        by = {"zuha": 0.0, "aneeq": 0.0, "shared": 0.0, "unset": 0.0}
        for r in rows:
            by[r["who"] if r["who"] in by else "unset"] += r["amount"]
        spent = sum(self.compute(m)["paid"].values()) if raw else 0.0
        total = sum(by.values())
        found = any(r["kind"] == "deposit" for r in rows)   # no pay found yet: income isn't known, so neither is what's left
        return {"rows": rows, "by": by, "total": total, "spent": spent, "left": total - spent, "found": found}

    # ---------- money that comes in for one cost and goes straight out to it (e.g. Durham) ----------
    def offset_rules(self) -> list[dict]:
        """Money that comes in for a cost and goes straight back out to pay it, so it's neither household income nor
        household spending. Default: Durham, where Melissa's Zelles to Zuha pay the Devon Bank payment."""
        r = self.rules.get("offsets")
        if r is None:
            r = [{"name": "Durham", "in": r"melissa", "out": r"devon\s*bank", "in_label": "Melissa's Zelles", "out_label": "Devon Bank payment"}]
        return [dict(x, cat=f'{x["name"]} (pays for itself)') for x in r if x and x.get("name") and x.get("in") and x.get("out")]

    def offset_of(self, t: dict) -> dict | None:
        if t.get("synthetic") or t.get("cat_override") or not t.get("spend"):
            return None
        d = str(t.get("desc") or "")
        for x in self.offset_rules():
            try:
                if re.search(x["in"] if t["spend"] < 0 else x["out"], d, re.I):
                    return x
            except re.error:
                continue
        return None

    def offsets(self, m: str) -> list[dict]:
        """For month m, each offset: what came in, what went out, and the difference."""
        out = {}
        for t in self.month_txns(m, with_deductions=False, split=False):
            x = self.offset_of(t)
            if not x:
                continue
            o = out.setdefault(x["name"], {**x, "in_amt": 0.0, "out_amt": 0.0, "rows": []})
            o["in_amt" if t["spend"] < 0 else "out_amt"] += abs(float(t["spend"]))
            o["rows"].append(t)
        for o in out.values():
            o["net"] = o["in_amt"] - o["out_amt"]
        return list(out.values())

    def income_name(self, r: dict) -> str:
        """A short name for an income row, so the same income lines up month to month (like a budget line)."""
        t = r["t"]
        if r["kind"] == "from pay":
            return f'{t.get("desc") or "Taken from pay"}'
        if t.get("income"):
            return "Zuha's income, passed on by Aneeq"
        src = self.income_source(t)
        if src:
            return src.get("label") or src["match"]
        d = str(t.get("desc") or "")
        if re.search(r"tax\s*ref|treas\s*310|irs\s*treas", d, re.I):
            return "Tax refund"
        if re.search(r"interest|dividend", d, re.I):
            return "Interest"
        words = [w for w in merchant_key(d).split() if w not in {
            "dir", "dep", "direct", "deposit", "payroll", "payrll", "pay", "roll", "ppd", "id", "salary", "ach", "credit",
            "co", "entry", "descr", "ref", "web", "online", "from", "des", "indn", "trn", "orig", "name"}]
        name = " ".join(words[:3]).title()
        return (name + (" pay" if INCOME_PAT.search(d) else "")) if name else "Other income"

    def income_lines(self, m: str) -> list[dict]:
        """This month's income, one line per source, with what usually comes in (the average over the last three
        months it came in). Sources that came in recently but not yet this month are listed with $0."""
        def lines_of(mo):
            out = {}
            for r in self.income(mo)["rows"]:
                k = (self.income_name(r), r["who"])
                x = out.setdefault(k, {"name": k[0], "who": k[1], "amount": 0.0, "rows": [], "from_pay": r["kind"] == "from pay"})
                x["amount"] += r["amount"]
                x["rows"].append(r)
            return out
        months = self.months()
        prior = [mo for mo in months if mo < m][-3:]
        past = [lines_of(mo) for mo in prior]
        now = lines_of(m)
        keys = list(now) + [k for p in past for k in p if k not in now]
        out, seen = [], set()
        for k in keys:
            if k in seen:
                continue
            seen.add(k)
            hist = [p[k]["amount"] for p in past if k in p]
            x = now.get(k) or {"name": k[0], "who": k[1], "amount": 0.0, "rows": [],
                               "from_pay": next(p[k]["from_pay"] for p in past if k in p)}
            x["usual"] = sum(hist) / len(hist) if hist else None
            x["months_seen"] = len(hist)
            out.append(x)
        return sorted(out, key=lambda x: (-x["amount"], x["name"]))

    def deposit_candidates(self, m: str) -> list[dict]:
        """Money that came in during month m and isn't counted as income, for ticking on by hand. Everything that came
        in is listed (with the reason it isn't counted), except money between you and the loan, which live on Settle up."""
        out = []
        for t in self.month_txns(m, with_deductions=False, split=False):
            if t.get("synthetic") or float(t.get("spend") or 0) >= 0 or self.income_of(t):
                continue
            if self.is_loan(t) or self.contrib_of(t) or self.offset_of(t) or (self.payer_of(t) == "aneeq" and self.never_spending(t) == "Transfer"):
                continue
            out.append(t)
        return out

    # ---------- card payments with no card data ----------
    def card_payment_unmatched(self, t: dict) -> bool:
        """A card payment out of a bank account that no card in the ledger shows coming in (same amount, within 10
        days). Its purchases aren't in the ledger, so leaving the payment out would leave that spending out entirely."""
        if t.get("synthetic") or float(t.get("spend") or 0) <= 0 or t.get("cat_override") or t.get("card_ok"):
            return False
        if not CARD_PAYMENT.search(str(t.get("desc") or "")):
            return False
        key = (id(self.txns), len(self.txns))
        if getattr(self, "_cp_key", None) != key:
            import datetime as _dt
            day = lambda x: _dt.date.fromisoformat(str(x.get("date"))[:10]).toordinal()
            credits: dict[float, list] = {}
            for x in self.txns:
                if not x.get("synthetic") and float(x.get("spend") or 0) < 0 and x.get("date"):
                    credits.setdefault(round(-float(x["spend"]), 2), []).append((day(x), account_key(x.get("account"))))
            self._cp, self._cp_key, self._cp_day = credits, key, day
        mine = account_key(t.get("account"))
        d0 = self._cp_day(t)
        return not any(acct != mine and abs(dd - d0) <= 10 for dd, acct in self._cp.get(round(float(t["spend"]), 2), []))

    def between_rows(self, m: str) -> list[dict]:
        """Transfers in month m that are, or could be, money between you, as they show on Settle up: each copy on
        Zuha's accounts (that's the one that counts), plus a loan marked only on Aneeq's copy. Newest first."""
        lm = self._loan_map()
        out = []
        for t in self.txns:
            if t.get("synthetic") or self.month_of(t) != m or abs(float(t.get("spend") or 0)) < .005:
                continue
            his = self.payer_of(t) == "aneeq"
            d = str(t.get("desc") or "")
            if his and t["id"] not in lm["aneeq_only"]:
                continue
            if not (self.contrib_of(t) or self.is_loan(t) or t.get("income") or t.get("not_between") or t.get("between")
                    or (MONEY_MOVE.search(d) and not OWN_TRANSFER.search(d)) or SPOUSE_NAME["aneeq"].search(d)):
                continue
            kind = ("loan" if self.is_loan(t) else "income" if t.get("income") else "dues" if self.contrib_of(t) else "not")
            out.append({"t": t, "kind": kind, "his": his})
        return sorted(out, key=lambda r: (r["t"].get("date", ""), r["t"]["id"]), reverse=True)

    def is_loan(self, t: dict) -> bool:
        if t.get("synthetic"):
            return False
        lm = self._loan_map()
        rid = t.get("split_of") or t.get("catchup_of") or t.get("id")
        return bool(t.get("loan")) or rid in lm["zuha"] or rid in lm["aneeq_only"]

    def loan(self) -> dict:
        """Money Zuha lent Aneeq, kept apart from the monthly dues: each amount lent and paid back, and what's left."""
        lm = self._loan_map()
        rows, bal = [], 0.0
        for t in sorted(self.txns, key=lambda t: (t.get("date", ""), t["id"])):
            if t["id"] in lm["zuha"]:
                amt, side = float(t["spend"]), "zuha"           # out of Zuha's account = lent, into it = paid back
            elif t["id"] in lm["aneeq_only"]:
                amt, side = -float(t["spend"]), "aneeq"         # into Aneeq's account = lent, out of it = paid back
            else:
                continue
            rows.append({"t": t, "amt": amt, "side": side})
        for x in self.manual_loans():  # entered by hand on Settle up, for transfers not in the ledger
            a = abs(float(x.get("amount") or 0))
            amt = a if x.get("kind") != "repaid" else -a
            rows.append({"t": {"id": "loan:" + str(x.get("id")), "date": str(x.get("date") or ""), "desc": x.get("note") or "Entered by hand",
                               "account": "Entered by hand", "spend": amt}, "amt": amt, "side": "manual", "manual_id": x.get("id")})
        rows.sort(key=lambda r: (r["t"].get("date", ""), r["t"]["id"]))
        for r in rows:
            bal += r["amt"]
            r.update(kind="lent" if r["amt"] > 0 else "repaid", amount=abs(r["amt"]), balance=bal)
        lent = sum(r["amount"] for r in rows if r["kind"] == "lent")
        return {"rows": rows, "lent": lent, "repaid": lent - bal, "balance": bal}

    def owed_through(self, m: str) -> tuple[float, float]:
        """(Aneeq's balance after month m: + owes Zuha, − credit; change during month m)."""
        prev, cur = 0.0, 0.0
        for r in self.settle_rows():
            if r["month"] > m:
                break
            prev, cur = cur, r["running"]
        return cur, cur - prev

    def proj_settle(self, p: dict) -> dict:
        """Aneeq's side of one big expense: his share of its charges and what he paid on his own cards."""
        share = direct = 0.0
        for t in self.proj_stats(p)["txns"]:
            zp = self.tx_z_share(t, p)
            share += (1 - zp) * t["spend"]
            pay = self.payer_of(t)
            direct += t["spend"] if pay == "aneeq" else t["spend"] / 2 if pay == "shared" else 0.0
        sent = sum(abs(t["spend"]) for t in self.parts()
                   if (self.proj_of(t) or {}).get("id") == p["id"] and (self.contrib_of(t) or {}).get("from") == "aneeq")
        return {"share": share, "direct": direct, "sent": sent, "left": share - direct - sent}

    # ---------- Extras II fund ----------
    def fund_settings(self) -> dict:
        f = dict(self.fund_cfg or {})
        f.setdefault("start", "2026-09")
        f.setdefault("opening", 0.0)
        f.setdefault("closed", [])
        if not f.get("monthly"):  # what goes in every month: the standard (not month-specific) Extras II budget
            f["monthly"] = sum(float(v or 0) for c, v in self.plan["budgets"].items()
                               if self.plan["groups"].get(c) == DEFAULT_SECTION and not self.is_excluded(c))
            f["monthly_auto"] = True
        if "topups" not in f:  # from the budget sheet: Aneeq's Roth money for big expenses (no date yet = planned)
            f["topups"] = [{"month": "", "who": x.get("owner"), "amount": self.fund_amt(x), "note": f"{x.get('label', '')} for {p['name']}"}
                           for p in self.projects for x in p.get("funding") or [] if not x.get("line") and x.get("owner")]
        return f

    def _next(self, m: str) -> str:
        y, mo = int(m[:4]), int(m[5:7]) + 1
        return f"{y + (mo > 12)}-{(mo - 1) % 12 + 1:02d}"

    def is_closed(self, m: str) -> bool:
        """A month is closed once it's over, unless you've kept it open; you can also close the current month early.
        Closing only decides when Core and Extras I leftover goes into the fund. Late statements still update it."""
        import datetime as _dt
        fs = self.fund_settings()
        if m in (fs.get("open") or []):
            return False
        if m in fs["closed"]:
            return True
        return m < _dt.date.today().strftime("%Y-%m") and not self.missing_statements(m)

    def missing_statements(self, m: str) -> list[str]:
        """Whose accounts have nothing at all in month m (then its leftover would look far too big)."""
        have = {self.payer_of(t) for t in self.month_txns(m, with_deductions=False, split=False)}
        known = {w for w in self.rules["payer"].values() if w in ("zuha", "aneeq")}
        return [w for w in ("zuha", "aneeq") if w in known and w not in have]

    def fund_month(self, m: str) -> dict:
        """One month of the Extras II (big-ticket) fund. Money in: the same fixed amount every month (one-off
        allotments in the budget sheet don't count as money in), plus Core and Extras I leftover once the month is
        closed, plus top-ups. Money out: actual Extras II and big-expense spending."""
        fs = self.fund_settings()
        plan = self.plan_for(m)
        x2 = float(fs["monthly"] or 0)
        res = self.compute(m) if m in self.months() else {"cats": []}
        cats = {r["cat"]: r for r in res["cats"]}
        lines = {c for c in plan if self.plan["groups"].get(c) in ("Home Budget", "Extras I")} | \
                {c for c in cats if self.plan["groups"].get(c) in ("Home Budget", "Extras I")}
        leftover = sum(float(plan.get(c) or 0) - (cats[c]["all"] if c in cats else 0.0) for c in lines if not self.is_excluded(c))
        sm = self.section_matrix(m)["rows"] if m in self.months() else {}
        regular = sum(sm.get(DEFAULT_SECTION, {}).values())
        big = sum(v for k, r in sm.items() if k.startswith("big:") for v in r.values())
        by_proj = {p["name"]: sum(sm.get("proj:" + p["id"], {}).values()) for p in self.projects if sm.get("proj:" + p["id"])}
        tops = [t for t in fs["topups"] if str(t.get("month") or "") == m]
        closed = self.is_closed(m)
        lo = max(0.0, leftover) if closed else 0.0
        return {"month": m, "x2": x2, "leftover_raw": leftover, "leftover": lo, "closed": closed,
                "topups": sum(float(t.get("amount") or 0) for t in tops), "regular": regular, "big": big, "by_proj": by_proj,
                "net": x2 + lo + sum(float(t.get("amount") or 0) for t in tops) - regular - big}

    def fund(self, through: str | None = None) -> dict:
        fs = self.fund_settings()
        last = max(self.months() + [fs["start"]]) if through is None else through
        m, bal, rows = fs["start"], float(fs["opening"] or 0), []
        while m <= last and len(rows) < 120:
            r = self.fund_month(m)
            bal += r["net"]
            r["balance"] = bal
            rows.append(r)
            m = self._next(m)
        # Outlook: each month adds the fixed amount, less what everyday Extras II lines have been costing lately.
        std = float(fs["monthly"] or 0)
        std_lines = {c for c in self.plan["budgets"] if self.plan["groups"].get(c) == DEFAULT_SECTION}
        recent = [sum(x["all"] for x in self.compute(r["month"])["cats"] if self.plan["groups"].get(x["cat"]) == DEFAULT_SECTION)
                  for r in rows if r["month"] in self.months()][-3:]
        everyday = sum(recent) / len(recent) if recent else 0.0
        per_month = std - everyday
        planned = {p["name"]: max(0.0, self.proj_stats(p)["est"] - self.proj_stats(p)["spent"]) for p in self.projects}
        planned = {k: v for k, v in planned.items() if v >= 1}
        undated = sum(float(t.get("amount") or 0) for t in fs["topups"] if not t.get("month"))
        low = bal - sum(planned.values()) + undated
        months_to_zero = None
        if low < 0 and per_month > 0:
            import math
            months_to_zero = math.ceil(-low / per_month)
        # Month-by-month path: back to $0 first, then each planned big expense once the fund can cover it.
        path, when, back_to_zero = [], {}, None
        b, mo = bal, self._next(rows[-1]["month"]) if rows else fs["start"]
        queue = list(planned.items())
        if b >= 0:
            back_to_zero = rows[-1]["month"] if rows else fs["start"]
        for _ in range(60):
            if per_month <= 0:
                break
            b += per_month
            if back_to_zero is None and b >= 0:
                back_to_zero = mo
            while back_to_zero and queue and b >= queue[0][1]:
                name, amt = queue.pop(0)
                when[name] = mo
                b -= amt
            path.append({"month": mo, "balance": b})
            mo = self._next(mo)
            if back_to_zero and not queue and len(path) >= 6:
                break
        return {"rows": rows, "balance": bal, "std": std, "everyday": everyday, "per_month": per_month,
                "planned": planned, "undated_topups": undated, "low": low, "months_to_zero": months_to_zero,
                "back_to_zero": back_to_zero, "affordable": when, "path": path,
                "pending": [r for r in rows if not r["closed"] and r["month"] in self.months()]}

    def possible_duplicates(self, m: str | None = None, days: int = 3) -> list[tuple[dict, dict]]:
        """Pairs of stored charges that look like the same charge counted twice: same account (by last 4 digits) and
        amount, within a few days, and from different sources (a PDF and the bank feed, or two different PDFs).
        Two identical charges from the same statement are real and never paired. The second of each pair is the copy
        to leave out: the bank-feed copy when one came from a PDF, otherwise the later-added one."""
        import datetime as _dt
        day = lambda d: _dt.date.fromisoformat(str(d)[:10]).toordinal()
        groups: dict[tuple, list[dict]] = {}
        for t in self.txns:
            if t.get("synthetic") or t.get("cat_override") == DONT_COUNT or abs(t.get("spend", 0)) < .005:
                continue
            groups.setdefault((account_key(t.get("account")), round(t["spend"], 2)), []).append(t)
        pairs, used = [], set()
        for ts in groups.values():
            if len(ts) < 2:
                continue
            ts = sorted(ts, key=lambda t: t["date"])
            for i, a in enumerate(ts):
                if a["id"] in used:
                    continue
                for b in ts[i + 1:]:
                    if b["id"] in used or day(b["date"]) - day(a["date"]) > days:
                        continue
                    if (a.get("statement_id") or "") == (b.get("statement_id") or "") and bool(a.get("ext_id")) == bool(b.get("ext_id")):
                        continue  # same statement or same feed run: two real charges
                    if a.get("ext_id") and b.get("ext_id"):
                        continue  # the bank feed's own ids already keep its charges apart
                    if not a.get("ext_id") and not b.get("ext_id") and a["date"] != b["date"]:
                        continue  # two PDFs date a charge the same way
                    keep, drop = (b, a) if a.get("ext_id") and not b.get("ext_id") else (a, b)
                    pairs.append((keep, drop))
                    used |= {a["id"], b["id"]}
                    break
        if m:
            pairs = [(k, x) for k, x in pairs if self.month_of(x) == m or self.month_of(k) == m]
        return pairs

    def add_parsed(self, rows: list[dict], statement_id: str, added_by: str, tolerance_days: int = 3) -> tuple[list[dict], int]:
        """Dedupe incoming rows (from a PDF statement or the bank feed) against what's stored.
        Same source: an exact match (bank-feed id, or same day/account/amount for statements).
        Across sources (statement vs bank feed): same account and amount within a few days, because a bank
        feed and a statement can date the same charge a day or two apart. Returns (new transactions, duplicates)."""
        import datetime as _dt
        day = lambda d: _dt.date.fromisoformat(d).toordinal()
        seen: dict[str, int] = {}
        used: set[str] = set()
        new, dup = [], 0
        existing = self.txns
        for r in rows:
            base = "|".join([r["date"], r["desc"], f"{r['amt']:.2f}", r["account"]])
            seen[base] = seen.get(base, 0) + 1
            tid = fnv_id(base + "|" + str(seen[base]))
            spend = round(r["amt"], 2)
            ext = r.get("ext_id")
            rd = day(r["date"])

            def same(t, pool_is_existing):
                if t["id"] in used:
                    return False
                if ext and t.get("ext_id"):
                    return t["ext_id"] == ext
                if account_key(t["account"]) != account_key(r["account"]) or abs(t["spend"] - spend) >= 0.005:
                    return t["id"] == tid
                if bool(ext) != bool(t.get("ext_id")):  # one from the feed, one from a statement
                    return pool_is_existing and abs(day(t["date"]) - rd) <= tolerance_days
                return t["date"] == r["date"] or t["id"] == tid

            # The closest-dated match wins, so a weekly charge of the same amount pairs with its own copy.
            cands = [t for t in existing if same(t, True)] or [t for t in new if same(t, False)]
            twin = min(cands, key=lambda t: abs(day(t["date"]) - rd)) if cands else None
            if twin:
                used.add(twin["id"])
                dup += 1
                continue
            t = {"id": tid, "month": r["date"][:7], "date": r["date"], "desc": r["desc"], "mk": merchant_key(r["desc"]),
                 "spend": spend, "category": r.get("category") or "Uncategorized", "account": r["account"],
                 "statement_id": statement_id, "added_by": added_by}
            if ext:
                t["ext_id"] = ext
            new.append(t)
            used.add(tid)
        return new, dup


def rename_line(plan: dict, rules: dict, projects: list[dict], txns: list[dict], old: str, new: str) -> dict[str, dict]:
    """Rename a budget line everywhere it's used: budgets (standard and per month), section, owner, store and merchant
    rules, remembered choices, split rules, pay deductions, big-expense funding, and charges put on it by hand.
    Changes plan/rules/projects in place and returns the changes to make to transactions (id -> fields)."""
    def swap(d: dict):
        if old in d:
            d[new] = d.pop(old)
    swap(plan["budgets"])
    for v in plan["byMonth"].values():
        swap(v)
    swap(plan["groups"])
    for k in ("category", "exclude"):
        swap(rules.setdefault(k, {}))
    for k in ("catmap", "recat"):
        for kk, v in list((rules.get(k) or {}).items()):
            if v == old:
                rules[k][kk] = new
    for v in (rules.get("learn") or {}).values():
        if v.get("line") == old:
            v["line"] = new
    for r in rules.get("patcat") or []:
        if r.get("cat") == old:
            r["cat"] = new
    for r in rules.get("deductions") or []:
        if r.get("line") == old:
            r["line"] = new
    sp = rules.get("split")
    if sp is None:  # write out the built-in split so the rename sticks
        sp = rules["split"] = Ledger(rules=rules, plan=plan, projects=projects, txns=[]).split_rules()
    for r in sp:
        r["lines"] = [new if l == old else l for l in r.get("lines") or []]
    for p in projects:
        for f in p.get("funding") or []:
            if f.get("line") == old:
                f["line"] = new
    changes: dict[str, dict] = {}
    for t in txns:
        ch = {k: new for k in ("cat_override", "for_line") if t.get(k) == old}
        if t.get("category") == old:
            ch["category"] = new
        if ch:
            changes[t["id"]] = ch
    return changes

