"""Stage one month at a time. Only the local referee sees saves or issues commands."""
from __future__ import annotations

from dataclasses import asdict
import json
import time

from . import config as cfg
from .continuity import diagnose, require_same, roster_guard
from .director import collect, dispatch_orders, dump, load_seats, record_result, ym
from .engine import PAUSED, and_, at, emit, stamp, state
from .eventdesk import create, game_day, read, run_clock
from .intel import Turn
from .letterdesk import validate_reply
from .monitor import census
from .referee import validate
from .saves import archive, filename, sha, verify


def current():
    return read(cfg.ROOT / "current.json")


def active():
    name = current().get("round")
    if not name or (cfg.RUNS / name).resolve().parent != cfg.RUNS:
        raise ValueError("当前没有待处理回合，请先 scan")
    return cfg.RUNS / name


def local_save(name):
    folder = cfg.PROFILE / "save games"
    path = (folder / name).resolve()
    if path.parent != folder or path.suffix != ".v3" or path.name != name:
        raise ValueError("只接受隔离配置 save games 下的 .v3 文件名")
    return path


def baseline():
    info = current()
    source = local_save(info["save"])
    copy = filename(*ym(info["date"]))
    if sha(source) != info["sha256"] or sha(copy) != info["sha256"]:
        raise ValueError("存档已偏离本月起点，请暂停核对")
    turn = Turn.load(copy, options=True)
    verify(turn, info["date"])
    require_same(info["seats"], turn.seats())
    return turn


def diagnose_save(name="autosave.v3"):
    return diagnose(local_save(name), current()["seats"])


def _live(bridge, turn, bootstrap):
    y, m = ym(turn.date)
    guard = and_(PAUSED, at(y, m))
    identity = None if bootstrap else roster_guard(turn.seats())
    rows = bridge.run(state("check_player", and_(guard, identity) if identity else guard, [
        emit("player|", "GetPlayer.GetIDString"), emit("tag|", "GetPlayer.GetTagName"),
        emit("name|", "GetPlayer.GetNameNoFormatting"),
        emit("day|", "TimeKeeper.GetCurrentDate.GetString")], .10), guard, .50)
    values = dict(row.split("|", 1) for row in rows)
    tag = values.get("tag")
    if (len(rows) != len(values) or set(values) - {"name"} != {"player", "tag", "day"}
            or tag not in cfg.TAGS or values["player"] != str(turn.seats()[tag][0])):
        raise ValueError("游戏席位、国家 ID 或日期与待办不符，请保持暂停并核对存档")
    values["date"] = game_day(values["day"], y, m)
    bridge.identity = identity
    return values


def live_today(bridge, turn, tag):
    values = _live(bridge, turn, False)
    if values["tag"] != tag:
        raise ValueError("请在指定席位暂停，禁止跨席读窗")
    return values


def check_live(bridge, turn, *, day=None, bootstrap=False):
    values = _live(bridge, turn, bootstrap)
    if values["date"] != (day or turn.date):
        raise ValueError("游戏日期与待办不符，请保持暂停")
    return values


def initialize(bridge, name):
    path = local_save(name)
    turn = Turn.load(path)
    y, m = ym(turn.date)
    verify(turn, f"{y}.{m}.1", bootstrap=True)
    status = cfg.ROOT / "current.json"
    if status.exists():
        info = current()
        if info.get("round"):
            raise ValueError("当前已有回合，请勿重新登记")
        baseline()
        if name != info["save"]:
            raise ValueError("运行目录已绑定其他存档")
    check_live(bridge, turn, bootstrap=True)
    if bridge.init(y, m, disable=True) != {t: row[0] for t, row in turn.seats().items()}:
        raise ValueError("实机国家 ID 与存档不符")
    if any(ai for _, ai in turn.seats().values()):
        raise ValueError("已请求关闭登记席位的 AI。保持暂停，在隔离配置另存一个新文本档，再执行 init --save 新档名.v3")
    if not status.exists():
        create(status, {**archive(path, turn), "save": name})
    print(turn.date, *cfg.TAGS, "登记完成，未推进月份")


def scan(bridge, government=True):
    info = current()
    if info.get("round") and (active() / "submitted.json").exists():
        raise ValueError("本月已提交，禁止重新扫描和重复发令")
    turn = baseline()
    check_live(bridge, turn)
    seats = collect(bridge, turn, government)
    path = cfg.RUNS / (turn.date + "-" + stamp())
    path.mkdir()
    for folder in ("letters", "interrupts"):
        (path / folder).mkdir()
    for tag, seat in seats.items():
        create(path / f"{tag}.json", seat.packet())
    create(path / "referee.json", {tag: asdict(s) for tag, s in seats.items()})
    create(path / "scan.json", {"government": government, "source_sha256": info["sha256"],
                                "seats": turn.seats()})
    dump(cfg.ROOT / "current.json", {**info, "round": path.name})
    print(path)
    return path


def history(tag):
    expected = current()["seats"]
    if tag not in expected:
        raise ValueError("不能读取未登记席位记忆")
    completed = sorted((p.parent for p in cfg.RUNS.glob("*/result.json")),
                       key=lambda p: ym(p.name.split("-")[0]))
    rows = []
    for path in completed:
        require_same(expected, read(path / "result.json")["seats"])
        packet = read(path / f"{tag}.json")
        decision = read(path / f"{tag}.decision.json")
        after = read(path / f"{tag}_after.json")
        if packet["seat"] != tag or decision["seat"] != tag or after["tag"] != tag:
            raise ValueError("历史席位不一致")
        rows.append({"date": packet["date"], "own": packet["own"], "decision": decision, "after": after})
    return rows


def check_vote(packet, reply, seat=None):
    if (reply["seat"], reply["date"]) != (packet["seat"], packet["date"]):
        raise ValueError("回复国家或日期错误")
    visible = {str(i) for i in reply["provided_ids"]}
    if not visible <= packet["actions"].keys() or any(str(i) not in visible for i in reply["picks"]):
        raise ValueError("所选 ID 不在本次可见菜单")
    if seat is None:
        validate_reply(packet, reply)
        return
    selected = seat.select(reply["picks"])
    if reply["chosen"] != [a.description() for a in selected]:
        raise ValueError("票面与所选 ID 不一致")
    if packet["own"].get("mode") == "event_only" and (len(selected) != 1 or selected[0].kind != "event"):
        raise ValueError("月中事件必须选择一个实际可点选项")


def ticket(path):
    pending = [p for folder in ("interrupts", "letters") for p in (path / folder).iterdir()
               if p.is_dir() and not (p / "receipt.json").exists()]
    if len(pending) != 1 or (pending[0] / "issued.json").exists():
        raise ValueError("没有唯一可答的待办，或已经发出，请核对现场")
    return pending[0]


def decide_jobs(jobs):
    from coach import decide
    if len(jobs) == 1:
        tag, = jobs
        return {tag: decide(*jobs[tag], provider="responses")}
    from extensions.multi_agent import vote
    return vote(decide, jobs, "responses")


def check_scan(path):
    info, scan = current(), read(path / "scan.json")
    if scan["source_sha256"] != info["sha256"]:
        raise ValueError("起始存档与选票不匹配")
    # Earlier scans bind the seats through the verified archive digest alone.
    require_same(info["seats"], scan.get("seats", info["seats"]))


def decide_round(mode, *, vote=None):
    path = active()
    baseline()
    check_scan(path)
    if mode == "decide":
        if (path / "submitted.json").exists() or (path / "orders.json").exists():
            raise ValueError("本月已有月令")
        seats = load_seats(path)
        if set(seats) != set(cfg.TAGS):
            raise ValueError("待办席位不符")
    else:
        path = ticket(path)
        kind = "event" if path.parent.name == "interrupts" else "treaty"
        tag = path.name.split("-")[-1]
        if kind != mode or tag not in cfg.TAGS:
            raise ValueError("待办类型或收件国不符")
        seats = load_seats(path) if mode == "event" else {tag: None}
        if set(seats) != {tag}:
            raise ValueError("事件必须恰好投递一个席位")
    jobs = {}
    for tag, seat in seats.items():
        packet = read(path / f"{tag}.json")
        if (packet["seat"] != tag or (seat and seat.packet() != packet)
                or (path / f"{tag}.decision.json").exists()):
            raise ValueError("票面已变化或已投票")
        jobs[tag] = (packet, history(tag))
    votes = (vote or decide_jobs)(jobs)
    if not isinstance(votes, dict) or votes.keys() != jobs.keys():
        raise ValueError("回复席位与本次待办不符")
    for tag, seat in seats.items():
        check_vote(jobs[tag][0], votes[tag], seat)
    if mode == "decide":
        orders = {"turn": path.name, "picks": {t: d["picks"] for t, d in votes.items()}}
        validate(seats, orders["picks"], current()["date"])
        create(path / "orders.json", orders)
    for tag, reply in votes.items():
        create(path / f"{tag}.decision.json", reply)
    print(path, "已投票，尚未操作游戏")


def play(bridge, resume=False):
    start = time.monotonic()
    path = active()
    turn = baseline()
    y, m = ym(turn.date)
    ny, nm = y + (m == 12), m % 12 + 1
    if filename(ny, nm).exists() or (path / "result.json").exists():
        raise ValueError("下月已有存档或回执，禁止重复推进")
    orders = read(path / "orders.json")
    seats = load_seats(path)
    selected = validate(seats, orders["picks"], turn.date)
    check_scan(path)
    if orders["turn"] != path.name:
        raise ValueError("回合或起始存档不匹配")
    for tag, seat in seats.items():
        vote = read(path / f"{tag}.decision.json")
        if seat.packet() != read(path / f"{tag}.json") or vote["picks"] != orders["picks"][tag]:
            raise ValueError("月令与投票不一致")
        check_vote(seat.packet(), vote, seat)
    if resume:
        applied = read(path / "applied.json")
        if read(path / "submitted.json") != orders or applied["date"] != turn.date:
            raise ValueError("只能继续已完整派发的回合")
        item = ticket(path)
        tag = item.name.split("-")[-1]
        if tag not in seats:
            raise ValueError("非本局票据")
        packet = read(item / f"{tag}.json")
        event = item.parent.name == "interrupts"
        check_vote(packet, read(item / f"{tag}.decision.json"), load_seats(item)[tag] if event else None)
        check_live(bridge, turn, day=packet["date"])
        now = census(bridge, y, m)
        if event:
            key = packet["own"]["events"][0]["id"]
            pending = any(e["seat"] == tag and e["id"] == key for e in now["events"])
        else:
            pending = any(d["seat"] == tag and d["from"] == packet["own"]["letter"]["sender_id"]
                          and d["to"] == turn.seats()[tag][0] for d in now["drafts"])
        if not pending:
            raise ValueError("票据已不在游戏待办中，禁止重发")
        ledger = read(path / "dispatch.json")
        bridge.times.extend(applied["timing"])
    else:
        if (path / "submitted.json").exists():
            raise ValueError("已经提交，禁止重发。月中票据处理后请使用 play --resume")
        check_live(bridge, turn)
        ledger = dispatch_orders(bridge, turn, path, orders)
        create(path / "applied.json", {"date": turn.date, "timing": bridge.times,
                                       "queue_after": census(bridge, y, m)})
    save = run_clock(bridge, y, m, path, seats, orders, {t: r[0] for t, r in turn.seats().items()})
    if save is None:
        print("已暂停，请执行", "event" if ticket(path).parent.name == "interrupts" else "treaty",
              "并在投票后执行 play --resume")
        return False
    try:
        after = Turn.load(save)
        verify(after, f"{ny}.{nm}.1")
        require_same(turn.seats(), after.seats())
    except ValueError:
        report = diagnose(save, turn.seats())
        if report["issues"]:
            raise ValueError("请暂停核对存档，勿重发。" + "；".join(report["issues"])) from None
        raise
    cp = {**archive(save, after), "source_sha256": current()["sha256"]}
    create(path / "checkpoint.json", cp)
    record_result(bridge, turn, path, ledger, filename(ny, nm), start)
    dump(cfg.ROOT / "current.json", {**cp, "save": save.name})
    from presentation import write_report
    print(after.date, write_report(path, cfg.ROOT / "reports" / path.name))
    return True


def run_months(bridge, months=1, government=True, *, vote=None):
    if months < 1:
        raise ValueError("months 必须 >= 1")
    for _ in range(months):
        info = current()
        if not info.get("round"):
            scan(bridge, government=government)
        path = active()
        if not (path / "submitted.json").exists():
            if not (path / "orders.json").exists():
                decide_round("decide", vote=vote)
            done = play(bridge, resume=False)
        else:
            done = False
        while not done:
            item = ticket(path)
            mode = "event" if item.parent.name == "interrupts" else "treaty"
            tag = item.name.split("-")[-1]
            if not (item / f"{tag}.decision.json").exists():
                decide_round(mode, vote=vote)
            done = play(bridge, resume=True)


def verify_rounds():
    from .audit import audit_rounds
    turn = baseline()
    rounds = [p.parent for p in cfg.RUNS.glob("*/checkpoint.json")]
    for path, rebuilt in audit_rounds(rounds):
        audit_file = path / "save-audit.json"
        normalized = json.loads(json.dumps(rebuilt))
        if audit_file.exists():
            if read(audit_file) != normalized:
                raise ValueError("审计重算不一致 " + path.name)
        else:
            create(audit_file, normalized)
    print(turn.date, *cfg.TAGS, "已核验", len(rounds), "个月末存档及月令审计")
