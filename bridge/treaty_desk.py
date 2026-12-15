"""Victoria 3 1.15.3. Referee-side treaty inbox and paused GUI script builders."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
import mmap
from pathlib import Path
import re
import zipfile

from .config import TAGS as SEATS
NONE = 4294967295
PENDING_DAYS = 30  # NDiplomacy.TREATY_PROPOSAL_PENDING_APPROVAL_DAYS


def _time(s):
    # Game dates have 365 days per year. Optional final component is hour.
    if not re.fullmatch(r"\d{1,4}\.\d{1,2}\.\d{1,2}(?:\.\d{1,2})?", s):
        raise ValueError("invalid game timestamp")
    y, m, d, h, *_ = [*map(int, s.split(".")), 0]
    if not y or h > 23:
        raise ValueError("invalid game timestamp")
    return (365 * (y - 1) + date(1, m, d).toordinal() - 1) * 24 + h


def _deadline(s):
    days, hour = divmod(_time(s) + 24 * PENDING_DAYS, 24)
    years, days = divmod(days, 365)
    dt = date(1, 1, 1) + timedelta(days=days)
    return f"{years + 1}.{dt.month}.{dt.day}" + (f".{hour}" if hour else "")


def _id(s):
    if not isinstance(s, str) or not re.fullmatch("[0-9]{1,10}", s) or int(s) >= NONE:
        raise ValueError("missing or invalid object id")
    return int(s)


def _section(data, key, end):
    start = data.find(b"\n" + key + b"={\n")
    stop = data.find(b"\n" + end + b"={\n", start + 1)
    if start < 0 or stop < 0:
        raise ValueError("missing save section " + key.decode())
    return data[start:stop]


def _table(data, key, end):
    table = _section(data, key, end).decode("utf8")
    if "\n\tdatabase={\n" not in table or "\n\t}" not in table:
        raise ValueError("invalid database " + key.decode())
    table = table.split("\n\tdead={", 1)[0]
    result = {}
    seen = set()
    for hit in re.finditer(r"(?ms)^(\d+)=(none|\{\n(.*?)^\})$", table):
        k = _id(hit[1])
        if k in seen:
            raise ValueError("duplicate id in " + key.decode())
        seen.add(k)
        if hit[3] is not None:
            result[k] = hit[3]
    if len(seen) != len(re.findall(r"(?m)^\d+=", table)):
        raise ValueError("unreadable row in " + key.decode())
    return result


def _fields(row, depth=1):
    hits = re.findall(r"(?m)^" + "\t" * depth + r'(\w+)=([^\n{}]+)$', row)
    result = {k: v.strip('"') for k, v in hits}
    if len(result) != len(hits):
        raise ValueError("duplicate scalar")
    return result


def _keys(row, depth=1):
    keys = re.findall(r"(?m)^" + "\t" * depth + r"(\w+)=", row)
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return set(keys)


def _block(row, name, depth):
    pad = "\t" * depth
    match = re.findall(r"(?ms)^" + pad + name + r"=\{\n(.*?)^" + pad + r"\}$", row)
    if len(match) != 1:
        raise ValueError("missing or duplicate " + name)
    return match[0]


def _ref(row, name, depth, kind):
    block = _block(row, name, depth)
    fields = _fields(block, depth + 1)
    if fields.get("type") != kind or _keys(block, depth + 1) != {"identity", "type"}:
        raise ValueError("bad reference " + name)
    return _id(fields.get("identity"))


def _countries(data):
    text = _section(data, b"country_manager", b"states")
    tags, ids = {}, {}
    for m in re.finditer(rb'(?m)^(\d+)=\{\n(\tis_main_tag=yes\n)?\tdefinition="(\w+)"$', text):
        k, name = _id(m[1].decode()), m[3].decode()
        if k in tags or (m[2] and name in SEATS and name in ids):
            raise ValueError("ambiguous country")
        tags[k] = name if m[2] else f"{name}#{k}"
        if m[2] and name in SEATS:
            ids[name] = k
    if set(ids) != set(SEATS):
        raise ValueError("missing cabinet")
    return tags, ids


def _article(aid, row, fields):
    def party(key):
        v = fields.get(key)
        return None if v == str(NONE) else _id(v)

    kind = fields.get("article")
    if not kind or not re.fullmatch(r"[a-z0-9_]{1,96}", kind):
        raise ValueError("bad article type")
    return dict(article_id=aid, type=kind, source_id=party("source_country"),
                target_id=party("target_country"),
                extra=sorted(_keys(row) - {"article", "treaty", "source_country", "target_country"}))


def _parse(data, seats):
    when = re.search(rb"(?m)^\tgame_date=([\d.]+)$", data[:3000])[1].decode()
    now = _time(when)
    tags, ids = _countries(data)
    proposals = _table(data, b"proposals", b"theaters")
    treaties = _table(data, b"treaty_manager", b"strait_manager")
    roster = _section(data, b"treaty_manager", b"strait_manager").decode("utf8").split("\n\tdead={", 1)[-1]

    def members(name):
        match = re.findall(r"(?m)^\t" + name + r"=\{([^{}]*)\}", roster)
        if not match:
            return set()
        values = [_id(k) for k in match[0].split()]
        if len(match) != 1 or len(set(values)) != len(values) or set(values) - treaties.keys():
            raise ValueError("inconsistent treaty roster")
        return set(values)

    drafts, in_force = members("draft_treaties"), members("in_force_treaties")
    dead = {_id(k): stamp for k, stamp in re.findall(r"object=(\d+)\s+death_date=([\d.]+)", roster)}
    if drafts & in_force or (drafts | in_force) & dead.keys():
        raise ValueError("conflicting treaty status")
    articles = defaultdict(list)
    for aid, row in _table(data, b"treaty_article_manager", b"treaty_manager").items():
        fields = _fields(row)
        if fields.get("dead") != "yes":
            articles[_id(fields.get("treaty"))].append((aid, row, fields))

    boxes = {s: dict(seat=s, recipient_id=ids[s], date=when, incoming=[]) for s in seats}
    linked, active, detached = set(), [], []
    for pid, row in proposals.items():
        p = _fields(row)
        if p.get("type") != "proposal_treaty" or p.get("dead") == "yes":
            continue
        scope = _block(row, "scope", 1)
        targets = _block(scope, "event_targets", 2)
        receiver = _ref(targets, "recipient", 3, "ctry")
        seat = tags.get(receiver)
        if seat not in boxes:
            continue
        tid = _ref(scope, "root", 2, "treaty")
        sender = _ref(targets, "actor", 3, "ctry")
        if sender == receiver or sender not in tags or tid not in drafts or tid in linked:
            raise ValueError("unresolved or ambiguous proposal")
        linked.add(tid)
        t = _fields(treaties[tid])
        pair = (sender, receiver)
        if (tuple(_ref(targets, k, 3, "ctry") for k in ("first_country", "second_country")) != pair
                or tuple(_id(t.get(k)) for k in ("first_country", "second_country")) != pair
                or _id(t.get("proposal")) != pid or t.get("dead") == "yes"
                or "entered_into_force_on" in t):
            raise ValueError("contradictory treaty link or direction")
        # An on-decline payload is serialized even while the proposal is pending.
        if "treaty_declined" in _keys(row):
            declined = _block(row, "treaty_declined", 1)
            reply = _fields(declined, 2)
            if (_id(reply.get("treaty")), _id(reply.get("declined_by"))) != (tid, receiver):
                raise ValueError("contradictory decline target")
        terms = [_article(*item) for item in articles[tid]]
        sent = p["date"]
        due = _deadline(sent)
        days = int(t.get("binding_period", "0"))
        issues = []
        if not _time(sent) <= now < _time(due):
            issues.append("outside_pending_window")
        if days <= 0:
            issues.append("missing_binding_period")
        if len(terms) != 1 or terms[0]["extra"]:
            issues.append("unsupported_terms")
        else:
            term = terms[0]
            parties = (term["source_id"], term["target_id"])
            if not ((term["type"] == "defensive_pact" and parties == (None, None)) or
                    (term["type"] in _DIRECTED and set(parties) == set(pair))):
                issues.append("unsupported_terms")
        if (_keys(treaties[tid]) - {"name", "proposal", "first_country", "second_country", "binding_period"}
                or _keys(row) - {"type", "scope", "date", "treaty_declined"}
                or _keys(scope, 2) - {"root", "seed", "event_targets"}
                or _keys(targets, 3) - {"actor", "recipient", "first_country", "second_country"}
                or ("treaty_declined" in _keys(row) and _keys(declined, 2) != {"treaty", "declined_by"})):
            issues.append("extra_conditions")
        boxes[seat]["incoming"].append(dict(proposal_id=pid, treaty_id=tid, sender=tags[sender],
            sender_id=sender, recipient=seat, recipient_id=receiver, sent=sent, deadline_estimate=due,
            binding_days=days, articles=terms, review_only=issues))

    # These records are for the offline referee report only. Never give them to a cabinet.
    if len(seats) > 1:
        for tid, row in treaties.items():
            t = _fields(row)
            if t.get("dead") == "yes" or tid in linked:
                continue
            a, b = (_id(t.get(k)) for k in ("first_country", "second_country"))
            if tags.get(a) not in seats and tags.get(b) not in seats:
                continue
            entry = dict(treaty_id=tid, sender=tags.get(a), sender_id=a, recipient=tags.get(b),
                         recipient_id=b, articles=[f["article"] for _, _, f in articles[tid]],
                         in_force=t.get("entered_into_force_on"), binding_days=int(t.get("binding_period", "0")))
            entry["death_date"] = dead.get(tid)
            if tid in in_force and entry["in_force"]:
                active.append(entry)
            elif tid in in_force or (entry["in_force"] and tid not in dead):
                raise ValueError("contradictory in-force treaty")
            elif tags.get(b) in seats:
                detached.append(entry)
    return dict(date=when, boxes=boxes, active=active, detached=detached)


def _load(source, seats):
    if isinstance(source, bytes):
        return _parse(source, seats)
    path = Path(source)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            return _parse(archive.read("gamestate"), seats)
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        return _parse(data, seats)


def inbox(source, seat):
    """One seat's inbound treaties only. Use a save path or decompressed gamestate bytes."""
    if seat not in SEATS:
        raise ValueError("unknown cabinet")
    return _load(source, (seat,))["boxes"][seat]


def select(box, seat, proposal_id):
    """Only a single, fully linked, supported article may proceed to live checks."""
    matches = [row for row in box["incoming"] if row["proposal_id"] == proposal_id]
    if (seat not in SEATS or box["seat"] != seat or len(matches) != 1
            or type(proposal_id) is not int):
        raise ValueError("wrong cabinet or ambiguous proposal")
    item = matches[0]
    if sum(row["sender_id"] == item["sender_id"] for row in box["incoming"]) != 1:
        raise ValueError("multiple drafts from this sender")
    if (item["recipient"] != seat or item["recipient_id"] != box["recipient_id"]
            or item["sender_id"] == item["recipient_id"] or item["proposal_id"] != proposal_id
            or item["review_only"]):
        raise ValueError("proposal does not match or requires review")
    return item


# GUI candidates only. Import formatting helpers lazily so offline use remains standalone.
_DRAFTS = "Country.GetDraftTreaties"
_PAIR_DRAFTS = "Country.GetDraftTreatiesWith(Treaty.GetFirstCountry.Self)"
_TERMS = "Treaty.GetAllArticles"
_ACTION = {"accept": "Treaty.AcceptTreatyProposal", "decline": "Treaty.DeclineTreatyProposal"}
_COST = "FixedPointToInt(Multiply_CFixedPoint(Treaty.GetCost(Country.Self),'(CFixedPoint)1000'))"
_FLAGS = {
    "enforced": "Treaty.IsEnforced",
    "threat": "Treaty.IsThreateningHostilities",
    "calls_first": "Treaty.DoesCallInObligation(Treaty.GetFirstCountry.Self)",
    "calls_second": "Treaty.DoesCallInObligation(Treaty.GetSecondCountry.Self)",
    "owes_first": "Treaty.DoesOweObligation(Treaty.GetFirstCountry.Self)",
    "owes_second": "Treaty.DoesOweObligation(Treaty.GetSecondCountry.Self)",
}
# Plain clauses can use the single-article command. Compound and parameterised
# offers go through treaty_terms, which checks each clause before submitting.
_DIRECTED = ("trade_privilege", "foreign_investment_rights", "military_access",
             "transit_rights", "guarantee_independence", "military_assistance", "toll_exemption",
             "strait_access", "no_tolls")
_SUPPORTED = ("defensive_pact", *_DIRECTED)
_ONE_TIME = ("take_on_debt", "transfer_state", "join_power_bloc", "recognize_independence",
             "transfer_subject", "establish_protectorate", "establish_tributary", "ship_transfer")
_SPECIAL = ("goods_transfer", *_ONE_TIME)


def _live_gate(seat, y, m, sender_id, recipient_id):
    from .engine import PAUSED, actor, and_, at
    if (seat not in SEATS or type(y) is not int or not 1836 <= y <= 1936
            or type(m) is not int or not 1 <= m <= 12 or sender_id == recipient_id
            or any(type(v) is not int or not 0 <= v < NONE for v in (sender_id, recipient_id))):
        raise ValueError("bad live treaty identity")
    local = and_(PAUSED, at(y, m), actor(seat) + ".IsLocalPlayer", "Country.IsLocalPlayer",
                 "Not(GetMetaPlayer.IsObserver)",
                 f"EqualTo_string(GetPlayer.GetIDString,'{recipient_id}')",
                 f"EqualTo_string(GetMetaPlayer.GetPlayedOrObservedCountry.GetIDString,'{recipient_id}')",
                 f"EqualTo_string(Country.GetIDString,'{recipient_id}')")
    match = and_(local, "Treaty.IsValid", "Treaty.IsDraft", "Treaty.GetFirstCountry.IsValid",
                 "Treaty.GetSecondCountry.IsLocalPlayer",
                 f"EqualTo_int32(GetDataModelSize({_PAIR_DRAFTS}),'(int32)1')",
                 f"EqualTo_string(Treaty.GetFirstCountry.GetIDString,'{sender_id}')",
                 f"EqualTo_string(Treaty.GetSecondCountry.GetIDString,'{recipient_id}')")
    return local, match


def _reply_gate(review):
    """Freeze inbox size and extra obligations as well as the selected bilateral draft."""
    from .engine import and_
    count = review.get("draft_count", 1)
    if type(count) is not int or not 0 < count < 2**31:
        raise ValueError("invalid draft count")
    flags = review.get("flags", {})
    return and_(f"EqualTo_int32(GetDataModelSize({_DRAFTS}),'(int32){count}')",
                *(expr if flags.get(k) else f"Not({expr})" for k, expr in _FLAGS.items()))


def _truth(expr):
    return f"Select_CString({expr},'1','0')"


def probe_body(seat, y, m, sender_id, recipient_id):
    """Read only the selected local recipient and the exact directed pair. No response."""
    from .engine import actor, context, emit, model, state
    local, match = _live_gate(seat, y, m, sender_id, recipient_id)

    def row(key, value, index=False):
        # Use the transport's existing multiline desk_help framing and batch isolation.
        expr = (f"Concatenate4(ToString_int32(PdxGuiWidget.GetIndexInDataModel),'|',{value},'__AS_END__')"
                if index else f"Concatenate({value},'__AS_END__')")
        return emit(seat + "|desk_help|treaty_" + key + "|", expr)

    header = state("treaty_header", local, [
        row("date", "TimeKeeper.GetCurrentDate.GetString"),
        row("drafts", f"ToString_int32(GetDataModelSize({_DRAFTS}))"),
        row("local", "Country.GetIDString"),
    ], .12)
    data = {
        "sender": "Treaty.GetFirstCountry.GetIDString",
        "recipient": "Treaty.GetSecondCountry.GetIDString",
        "country": "Treaty.GetFirstCountry.GetNameNoFormatting",
        "title": "Treaty.GetNameNoFormatting",
        "days": "ToString_int32(Treaty.GetBindingDays)",
        "count": f"ToString_int32(GetDataModelSize({_TERMS}))",
        "cost_milli": f"ToString_int32({_COST})",
        "effects": "Treaty.GetEffectsDesc",
        "immediate": "Treaty.GetImmediateEffectsDesc(Country.Self)",
        "relations": "Treaty.GetRelationsEffectDesc",
        **{key: _truth(expr) for key, expr in _FLAGS.items()},
    }
    for kind, cmd in _ACTION.items():
        data[kind + "_valid"] = _truth(f"IsValid({cmd})")
        data[kind + "_ask"] = _truth(f"ShouldAskConfirmation({cmd})")
        data[kind + "_desc"] = f"GetDesc({cmd})"
    inspect = state("treaty_detail", match, [row(k, v) for k, v in data.items()], .12)
    special = "'other'"
    for kind in _SPECIAL:
        special = f"Select_CString(Article.HasType('{kind}'),'{kind}',{special})"
    article = {
        "special": special,
        "clause": "Article.GetNameNoFormatting",
        "clause_effects": "Article.GetEffectsDesc",
        "from": "Article.GetFirstOrSourceCountry.GetIDString",
        "to": "Article.GetSecondOrTargetCountry.GetIDString",
        **{"is_" + key: _truth(f"Article.HasType('{key}')") for key in _SUPPORTED},
    }
    inspect += model(_TERMS, state("treaty_terms", match,
                                   [row(k, v, True) for k, v in article.items()], .12))
    return context(actor(seat), header + model(_DRAFTS, inspect))


def _number(s, limit=NONE):
    if not re.fullmatch(r"0|[1-9][0-9]{0,9}", s) or int(s) >= limit:
        raise ValueError("bad numeric probe row")
    return int(s)


def _label(s):
    if not re.fullmatch(r"[a-zA-Z0-9_. ·’‑、\u3400-\u9fff，,。—（）()\-]{1,120}", s):
        raise ValueError("unsafe treaty label")
    return "'" + s + "'"


def read_probe(rows, seat, y, m, sender_id, recipient_id, *, box=None, live=False):
    """Validate one complete set of already batch-framed live rows, never mixed seats."""
    _live_gate(seat, y, m, sender_id, recipient_id)
    data, terms = {}, defaultdict(dict)
    prefix = seat + "|desk_help|treaty_"
    fields = {"date", "drafts", "local", "sender", "recipient", "country", "title",
              "days", "count", "cost_milli", "effects", "immediate", "relations", *_FLAGS,
              *(k + suffix for k in _ACTION for suffix in ("_valid", "_ask", "_desc"))}
    clause_keys = {"clause", "clause_effects", "from", "to", *("is_" + k for k in _SUPPORTED)}
    for row in rows:
        if not row.startswith(prefix):
            raise ValueError("unexpected seat or row")
        key, value = row[len(prefix):].split("|", 1)
        target = data
        if key in clause_keys or key == "special":
            index, value = value.split("|", 1)
            target = terms[_number(index, 1024)]
        elif key not in fields:
            raise ValueError("unknown query field")
        if key in target or "__AS_END__" in value or "AS_ROW " in value or "\n" in value:
            raise ValueError("duplicate or malformed probe row")
        target[key] = value
    # Archived logs predate the special-article field. Live replies require it.
    if live or any("special" in a for a in terms.values()):
        clause_keys.add("special")
    if fields != data.keys() or any(clause_keys != a.keys() for a in terms.values()):
        raise ValueError("incomplete treaty inspection")
    dt = re.fullmatch(r"(\d{1,2})月\s*(\d{1,2}),\s*(\d{4})", data["date"])
    if not dt or (int(dt[3]), int(dt[1])) != (y, m):
        raise ValueError("unexpected live day")
    day = f"{y}.{m}.{int(dt[2])}"
    _time(day)
    draft_count = _number(data["drafts"], 2**31)
    if (not draft_count or data["local"] != str(recipient_id)
            or data["recipient"] != str(recipient_id) or data["sender"] != str(sender_id)
            or not data["title"] or not data["country"]):
        raise ValueError("ambiguous or wrong live proposal")
    size = _number(data["count"], 1025)
    if not size or set(terms) != set(range(size)):
        raise ValueError("incomplete article list")
    days = _number(data["days"], 2**31)
    cost = _number(data["cost_milli"], 2**31)
    def flag(value):
        if value not in ("0", "1"):
            raise ValueError("unknown condition")
        return value == "1"

    flags = {key: flag(data[key]) for key in _FLAGS}
    blocks = []
    articles = []
    for i in range(size):
        a = terms[i]
        kinds = [k for k in _SUPPORTED if flag(a["is_" + k])]
        special = a.get("special", "other")
        if special != "other":
            if special not in _SPECIAL or kinds:
                raise ValueError("bad special article")
            kinds.append(special)
        if len(kinds) > 1:
            raise ValueError("conflicting article types")
        kind = kinds[0] if kinds else "unknown"
        source, target = _number(a["from"]), _number(a["to"])
        if kind in ("unknown", "goods_transfer"):
            blocks.append("unknown_article")
        articles.append(dict(type=kind, name=a["clause"], source_id=source, target_id=target,
                             effects=a["clause_effects"]))
    if size != 1:
        blocks.append("unsupported_terms")
    checks = {k: dict(valid=flag(data[k + "_valid"]), confirm=flag(data[k + "_ask"]),
                      description=data[k + "_desc"]) for k in _ACTION}
    # A bare foreign draft is insufficient. Require the game's proposal-only commands,
    # and when a same-day save exists also require its bidirectional proposal link.
    pid = tid = None
    if box is not None:
        matches = [row for row in box["incoming"] if row["sender_id"] == sender_id]
        if (box["seat"] != seat or box["recipient_id"] != recipient_id
                or ".".join(box["date"].split(".")[:3]) != day or len(matches) != 1):
            raise ValueError("missing or ambiguous same-day proposal link")
        item = matches[0]
        if (item["recipient"] != seat or item["recipient_id"] != recipient_id
                or item["sender_id"] != sender_id or item["binding_days"] != days
                or [a["type"] for a in item["articles"]] != [a["type"] for a in articles]):
            raise ValueError("save and live proposal differ")
        pid, tid = item["proposal_id"], item["treaty_id"]
        blocks += item["review_only"]
        if len(articles) == 1 and articles[0]["type"] in _DIRECTED:
            a, saved = articles[0], item["articles"][0]
            if (saved["source_id"], saved["target_id"]) != (a["source_id"], a["target_id"]):
                raise ValueError("directed clause changed")
    elif not any(check["valid"] and not check["confirm"] for check in checks.values()):
        blocks.append("unconfirmed_proposal")
    for text in (data["title"], data["date"]):
        try:
            _label(text)
        except ValueError:
            blocks.append("unmatchable_title_or_date")
    choices = [] if blocks else [k for k, v in checks.items() if v["valid"] and not v["confirm"]]
    return dict(seat=seat, date=day, date_label=data["date"], sender_id=sender_id,
                recipient_id=recipient_id, sender=data["country"], title=data["title"],
                proposal_id=pid, treaty_id=tid, binding_days=days, influence_cost_milli=cost,
                flags=flags, effects=data["effects"], immediate=data["immediate"], relations=data["relations"],
                articles=articles, checks=checks, review_only=blocks, choices=choices,
                **({"draft_count": draft_count} if draft_count != 1 else {}))


def command_body(review, fresh, choice, *, preview=False):
    """Emit one narrowly guarded candidate. Always re-probe while still paused first."""
    from .engine import actor, and_, context, emit, model, state
    if (review != fresh or choice not in _ACTION or choice not in fresh["choices"]
            or fresh["review_only"] or len(fresh["articles"]) != 1):
        raise ValueError("changed, unverified or ambiguous treaty")
    seat = fresh["seat"]
    y, m, _ = map(int, fresh["date"].split("."))
    _, pair = _live_gate(seat, y, m, fresh["sender_id"], fresh["recipient_id"])
    term = fresh["articles"][0]
    kind = term["type"]
    if kind not in _SUPPORTED:
        raise ValueError("unrecognized clause")
    cmd = _ACTION[choice]
    source, target = term["source_id"], term["target_id"]
    if (type(source) is not int or type(target) is not int
            or {source, target} != {fresh["sender_id"], fresh["recipient_id"]}):
        raise ValueError("wrong article parties")
    days, cost = fresh["binding_days"], fresh["influence_cost_milli"]
    if any(type(v) is not int or not 0 <= v < 2**31 for v in (days, cost)):
        raise ValueError("invalid binding period or cost")
    guard = and_(pair, f"EqualTo_string(TimeKeeper.GetCurrentDate.GetString,{_label(fresh['date_label'])})",
                 _reply_gate(fresh),
                 f"EqualTo_int32(GetDataModelSize({_TERMS}),'(int32)1')",
                 f"EqualTo_string(Treaty.GetNameNoFormatting,{_label(fresh['title'])})",
                 f"EqualTo_int32(Treaty.GetBindingDays,'(int32){days}')",
                 f"EqualTo_int32({_COST},'(int32){cost}')",
                 f"Article.HasType('{kind}')",
                 f"EqualTo_string(Article.GetFirstOrSourceCountry.GetIDString,'{source}')",
                 f"EqualTo_string(Article.GetSecondOrTargetCountry.GetIDString,'{target}')",
                 f"IsValid({cmd})", f"Not(ShouldAskConfirmation({cmd}))")
    execute = (f"Execute({cmd})" if choice == "accept"
               else f"PopupManager.ExecuteOrAskConfirmationIfNeeded({cmd})")
    marker = "|treaty_preview|" if preview else "|treaty_dispatch|"
    calls = [emit(seat + marker, "'" + choice + "'")]
    if not preview:
        calls.append(execute)
    return context(actor(seat), model(_DRAFTS, model(_TERMS, state("treaty_reply", guard, calls, .08))))
