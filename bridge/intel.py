"""Victoria 3, 1.15.3. Run in the referee only. Each call returns one cabinet's data."""
import datetime
import json
import re
from pathlib import Path

from .engine import TAGS
from .partner_desk import PUBLIC_TAGS
from .industry_desk import EXTRA

BUILD_TYPES = (
    "construction_sector", "iron_mine", "coal_mine", "logging_camp", "steel_mill",
    "tooling_workshop", "railway", "port", "paper_mill", "university", "government_administration",
    "wheat_farm", "rye_farm", "livestock_ranch", "fishing_wharf", "vineyard",
    "textile_mill", "furniture_manufactory", "food_industry", "glassworks", "motor_industry",
    "sulfur_mine", "lead_mine", "copper_mine", "chemical_plant", "shipyard", "sugar_plantation",
    "arms_industry", "artillery_foundry", "munition_plant", "barrack", "conscription_center",
    "naval_fortification", "naval_administration", "naval_logistics_center",
    "army_logistics_center", "urban_center", *EXTRA,
)


def check(tag, date):
    if tag not in TAGS or not re.fullmatch(r"[0-9]{4}\.[0-9]{1,2}\.[0-9]{1,2}", date):
        raise ValueError("bad seat or turn")
    y, m, d = map(int, date.split("."))
    datetime.date(y, m, d)
    if date != f"{y}.{m}.{d}":
        raise ValueError("use an unpadded date")


def compact(packet):
    return json.dumps(packet, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def _section(data, first, last):
    i = data.index(b"\n" + first + b"={\n")
    j = data.index(b"\n" + last + b"={\n", i)
    return data[i:j].decode("utf-8")


def _records(text, head):
    for m in re.finditer(r"(?m)^(\d+)=\{\n\t" + head, text):
        end = text.index("\n}\n", m.end())
        yield int(m[1]), text[m.start():end]


def _field(text, name, indent=1):
    m = re.search(r"(?m)^" + "\t" * indent + name + r'=([^\s{}]+)$', text)
    if m:
        return m[1].strip('"')
    raise ValueError("missing required field")


def _block(text, key):
    i = text.find("\n\t" + key + "={\n")
    return "" if i < 0 else text[i:text.index("\n\t}", i)]


def _trend(text, key):
    m = re.search(r"date=([\d.]+)\s+index=(\d+)\s+values=\{([^{}]+)\}", _block(text, key))
    if not m:
        return None, None
    values = m[3].split()
    if not values:
        return None, None
    return m[1], float(values[(int(m[2])-1) % len(values)])


def _weekly(text, key):
    m = re.search(r"(?m)^\t\t" + key + r"=\{([^{}]+)\}", text)
    if not m:
        raise ValueError("missing budget")
    return sum(map(float, m[1].split()))


def _queue(text, states, cid):
    # Use the country's own count. Never resolve a foreign state's name or project.
    rows = text.split("\n\t\t\t\ttype=")[1:]
    out = [len(rows)]
    for item in rows:
        state = states.get(int(_field(item, "state", 4)))
        if state and state[0] == cid and len(out) < 9:
            kind = item.split("\n", 1)[0]
            if not re.fullmatch(r"building_[a-z0-9_]{1,64}", kind):
                raise ValueError("bad project")
            out.append([kind[9:], state[1]])
    return out


class Turn:
    """Private referee data. Load once per completed save, never pass this instance to an agent."""

    @classmethod
    def load(cls, path, *, options=False):
        path = Path(path)
        data=path.read_bytes()
        if not data.startswith(b"SAV") or b"\nmeta_data={\n" not in data[:100]:
            raise ValueError("需要 Victoria 3 未压缩文本存档，请开启调试模式和每月本地自动保存")
        return cls(data, options=options)

    def __init__(self, data, *, options=False):
        self.date = ".".join(_field(data[:2500].decode("utf-8", errors="ignore"), "game_date").split(".")[:3])
        meta = data[:data.index(b"\n}\n")].decode("utf8")
        if (_field(meta, "ironman") != "no"
                or _field(meta, "number_of_players") != "1"):
            raise ValueError("需要非铁人单人存档")
        players = _section(data, b"player_manager", b"sways")
        player, = re.findall(r"(?m)^\tcountry=(\d+)$", players)
        self.player = int(player)
        ai = _section(data, b"ai", b"war_manager")
        self.ai = {int(m[1]): m[2] == "yes" for m in re.finditer(
            r"(?m)^\d+=\{\n\tcountry=(\d+)\n\tenabled=(yes|no)\n", ai)}
        if not self.ai or len(self.ai) != len(re.findall(r"(?m)^\d+=\{\n", ai)):
            raise ValueError("AI 表缺失或有重复记录")
        self.tech = {}
        self.acquired = {}
        self.tech_progress = {}
        for _, row in _records(_section(data,b"technology",b"events"),r"country="):
            k = int(_field(row, "country"))
            current = re.search(r"(?m)^\tresearch_technology=([a-z0-9_]+)", row)
            if options:
                unlocked = re.search(r"(?m)^\tacquired_technologies=\{([^}]*)\}", row)
                if unlocked:self.acquired[k]=sorted(unlocked[1].split())
            if current:
                self.tech[k] = current[1]
                progress = dict(re.findall(r'technology=(\w+)\s+progress=([\d.]+)',row))
                self.tech_progress[k] = round(float(progress.get(current[1],0)),1)
        self.laws = {}
        self.enactment = {}
        self.enacted = {}
        for _, row in _records(_section(data,b"laws",b"institutions"),r"law="):
            if options and "\n\tactive=yes\n" in row:
                owner=int(_field(row,"country"))
                when=re.search(r'(?m)^\tactivation_date=([.\d]+)',row)
                self.enacted.setdefault(owner,{})[_field(row,"law")]=when[1] if when else None
            if "\n\tenactment_start_date=" in row:
                owner=int(_field(row,"country"))
                self.laws[owner] = _field(row,"law")
                self.enactment[owner] = dict(re.findall(
                    r"(?m)^\t(enactment_start_date|setback_count|enactment_last_checkpoint_result|enactment_last_checkpoint_or_stop_date)=([\w.]+)$",row))
        self._countries = {}
        self._public_ids = {}
        self.partners = {}
        capitals = {}
        self.facilities = {}
        self.colonies = {}
        self.colony_progress={}
        self.industry={}
        self._states = {}
        self._options = {} if options else None
        countries = _section(data, b"country_manager", b"states")
        for cid, block in _records(countries, r'is_main_tag=yes\n\tdefinition="'):
            tag = _field(block, "definition")
            if tag in PUBLIC_TAGS or tag in TAGS:
                if cid in self._public_ids or tag in self._public_ids.values():
                    raise ValueError("ambiguous main country tag")
                self._public_ids[cid]=tag
                cap = re.search(r"(?m)^\tcapital=(\d+)$", block)
                if cap:capitals[cid] = int(cap[1])
            if tag in TAGS:
                if tag in self._countries or any(cid == v[0] for v in self._countries.values()):
                    raise ValueError("ambiguous seat")
                self._countries[tag] = cid, block
        self._standings = {}
        self._relations = {}
        self._links = []
        ranks=_section(data,b"country_rankings",b"laws")
        for entry in re.findall(r"\{([^{}]*?\bcountry=\d+\b[^{}]*)\}",ranks):
            fields=dict(re.findall(r"(\w+)=([\w.-]+)",entry))
            name=self._public_ids.get(int(fields["country"]))
            if name and {"rank","prestige","score"}<=fields.keys():
                self._standings[name]={"rank":int(fields["score"]),"tier":fields["rank"],
                                       "prestige":int(fields["prestige"])}
        for _,row in _records(_section(data,b"relations",b"diplomatic_plays"),r"first="):
            pair=[self._public_ids.get(int(v)) for v in re.findall(r"(?m)^\t\tcountry=(\d+)$",row)]
            if len(pair)==2 and all(pair):
                value=re.search(r"(?m)^\trelations=(-?[0-9]+)$",row)
                self._relations[frozenset(pair)]=int(value[1]) if value else 0
        for f,g,kind in re.findall(r"first=(\d+)\s+second=(\d+)\s+}\s+action=(\w+)",
                                   _section(data,b"pacts",b"relations")):
            a,b=self._public_ids.get(int(f)),self._public_ids.get(int(g))
            if a and b and kind in ("increase_relations","damage_relations","rivalry","embargo"):
                self._links.append((a,b,kind))
        ids = {v[0] for v in self._countries.values()}
        states = _section(data, b"states", b"interest_groups")
        for sid, block in _records(states, r"(?:capital|country)="):
            cid = int(_field(block, "country"))
            if capitals.get(cid) == sid:
                region = _field(block, "region")
                if re.fullmatch(r"STATE_[A-Z0-9_]{1,64}", region):
                    self.partners[self._public_ids[cid]] = (cid, region)
            if cid in ids:
                region = _field(block, "region")
                if sid in self._states or not re.fullmatch(r"STATE_[A-Z0-9_]{1,64}", region):
                    raise ValueError("bad state")
                self._states[sid] = cid, region[6:]
                if "\n\tnext_colony_province=" in block or "\n\tcolony_progress=" in block:
                    self.colonies[sid]=(cid,region[6:])
                    value=re.search(r'(?m)^\tcolony_progress=([\d.]+)$',block)
                    if value:self.colony_progress[sid]=round(float(value[1]),4)
        if options:
            buildings = _section(data, b"building_manager", b"building_ownership_manager")
            for bid, block in _records(buildings, r"building=building_(?:" + "|".join(BUILD_TYPES) + r")\n"):
                sid = int(_field(block, "state"))
                state = self._states.get(sid)
                if not state:
                    continue
                cid, region = state
                levels = int(_field(block, "levels"))
                profit = re.search(r"(?m)^\tprofit_after_reserves=(-?[\d.]+)$", block)
                if levels > 0 and "\n\tactive=yes\n" in block:
                    kind = _field(block, "building")[9:]
                    rows = self._options.setdefault((cid, kind), [])
                    rows.append([region, levels, round(float(profit[1]) / levels) if profit else None, sid])
                    totals=self.industry.setdefault(cid,{}).setdefault(kind,[0,0])
                    totals[0]+=levels
                    if not profit:totals[1]=None
                    elif totals[1] is not None:totals[1]+=round(float(profit[1]))
                    pm=re.search(r'(?m)^\tproduction_methods=\{(.*?)\}',block)
                    active=re.findall(r'"(pm_[A-Za-z0-9_]+)"',pm[1]) if pm else []
                    self.facilities[bid]=(cid,kind,sid,region,levels,active)

    def public(self, seat):
        """Map-list fields only. No raw country, technology, project or event data."""
        if seat not in self._countries:raise ValueError('unknown seat')
        board={}
        for tag in sorted(self._standings,key=lambda t:self._standings[t]["rank"]):
            entry=dict(self._standings[tag])
            if tag!=seat:
                entry["relations_to_you"]=self._relations.get(frozenset((seat,tag)),0)
                for a,b,kind in self._links:
                    if (a,b)==(seat,tag):entry.setdefault("your_actions",[]).append(kind)
                    if (a,b)==(tag,seat):entry.setdefault("toward_you",[]).append(kind)
            board[tag]=entry
        return board

    def packet(self, seat, date):
        check(seat, date)
        if date != self.date or seat not in self._countries:
            raise ValueError("seat or date mismatch")
        cid, block = self._countries[seat]
        stats, budget = _block(block, "pop_statistics"), _block(block, "budget")
        pop = sum(int(_field(stats, "population_" + k + "_strata", 2))
                  for k in ("lower", "middle", "upper"))
        out = dict(tag=seat, date=date, pop=pop,
                   jobless=int(_field(stats, "population_unemployed_workforce", 2)),
                   cash=round(float(_field(budget, "money", 2))),
                   weeklyDiff=round(_weekly(budget, "weekly_income") - _weekly(budget, "weekly_expenses")))
        for key, target, places in (("gdp", "gdp", 0), ("avgsoltrend", "sol", 2), ("literacy", "lit", 4)):
            channel, value = _trend(block, key)
            if value is not None:
                out.setdefault("sample", {})[target] = ".".join(channel.split(".")[:3])
                out[target] = round(value, places) if places else round(value)
        out["research"] = self.tech.get(cid)
        out["law"] = self.laws.get(cid)
        if cid in self.enactment:out["legislation"]=self.enactment[cid]
        if self._options is not None:
            out["active_laws"]=self.enacted.get(cid,{})
            out["acquired_technologies"]=self.acquired.get(cid,[])
            out["research_invested"]=self.tech_progress.get(cid)
            out["industry"]=self.industry.get(cid,{})
            out["construction_sectors"]=[{"state":r,"levels":n,"pm":pm} for c,k,sid,r,n,pm in self.facilities.values()
                                         if c==cid and k=="construction_sector"]
        for key in ("tax_level","mil_salaries","salaries"):
            m = re.search(r"(?m)^\t" + key + "=(very_low|low|medium|high|very_high)$", block)
            out[key] = m[1] if m else "medium"
        for key, target in (("government_queue", "gov"), ("private_queue", "priv")):
            out[target] = _queue(_block(block, key), self._states, cid)
        if self._options is not None:
            out["options"] = {}
            for kind in BUILD_TYPES:
                rows = self._options.get((cid, kind), ())
                if rows:
                    out["options"][kind] = [row[:] for row in sorted(rows, key=lambda r: (r[2] is None, -(r[2] or 0), r[3]))]
        return compact(out)



    def seats(self):
        return {t: (v[0], self.ai.get(v[0])) for t,v in self._countries.items()}
