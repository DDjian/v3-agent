"""Victoria 3 单国实验包。历史演示离线可用，实机桥适配 Windows 调试模式。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from bridge import config


def _pid_alive(pid):
    if pid <= 0:
        return False
    if os.name == "nt":
        # Windows os.kill(pid, 0) terminates the process. A signaled handle means it exited.
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(kernel.OpenProcess(0x100000, False, pid))  # SYNCHRONIZE
        if not handle:
            return ctypes.get_last_error() != 87  # ERROR_INVALID_PARAMETER (no such PID)
        try:
            return kernel.WaitForSingleObject(handle, 0) != 0
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _acquire_lock(lock):
    for attempt in range(2):
        try:
            with lock.open("x", encoding="utf-8") as f:
                f.write(str(os.getpid()))
            return
        except FileExistsError:
            raw = lock.read_text(encoding="utf-8", errors="ignore").strip() if lock.exists() else ""
            pid = int(raw) if raw.isdecimal() else 0
            if attempt == 0 and not _pid_alive(pid):
                print(f"提示：清理残留锁文件 {lock} (原 PID={raw or '未知'})", file=sys.stderr)
                lock.unlink(missing_ok=True)
                continue
            raise RuntimeError(f"另一裁判进程正在运行 (PID={raw or '未知'})：{lock}")


def _show_json(data, on_report):
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    (on_report or sys.stdout.write)(text)


def main(argv=None, *, vote=None, on_report=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if vote is None and args and args[0].partition("=")[0] == "--ssh":
        from bridge.remote import control
        return control(args)
    if args and args[0] in ("demo", "report"):
        from presentation import main as present
        return present(args, on_report=on_report)
    parser = argparse.ArgumentParser(
        description=__doc__, epilog="双机模式：v3.py --ssh game-host [--remote-dir 目录] "
        "[--remote-python 解释器] run --months 1。详见 v3.py --ssh game-host -h。")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="离线读历史原票")
    sub.add_parser("report", help="从回合记录重建战报")
    for command, detail in (
            ("setup", "从自己的安装目录生成隔离配置"), ("start", "在 PC 桌面启动隔离游戏"),
            ("init", "登记月初暂停档，不走时"),
            ("continuity", "离线核对隔离档与登记席位，输出 JSON"),
            ("navigation", "暂停预演本席编制和路线，不派遣，输出 JSON"),
            ("confirmation", "暂停读取确认窗或请求日志专窗，不代答，输出 JSON"),
            ("scan", "读本国菜单"), ("decide", "向配置的模型提交本国简报并保存月令"),
            ("play", "派发已校验月令，遇票据或月初暂停"), ("event", "只为月中事件投票"),
            ("treaty", "只为待答条约投票"), ("run", "连续自动推进指定月数（含月中事件与来函）"),
            ("verify", "离线复核月存档与回执")):
        cli = sub.add_parser(command, help=detail)
        cli.add_argument("--runtime", type=Path, default=config.DEFAULT_ROOT)
        if command == "setup":
            cli.add_argument("--game", type=Path, required=True, help="Victoria 3 安装根目录")
            seats = cli.add_mutually_exclusive_group()
            seats.add_argument("--seat", default="GBR", help="单国席位，默认 GBR（支持任意 2-4 位国家代码）")
            seats.add_argument("--multi", nargs="+", help="启用仓库自带的多国模式，指定多个不同国家")
        if command == "start":
            cli.add_argument("--continue", dest="resume", action="store_true", help="载入隔离配置的最近存档")
        if command == "init":
            cli.add_argument("--save", default="autosave.v3", help="隔离配置中已暂停的月初文本档文件名")
        if command == "continuity":
            cli.add_argument("--save", default="autosave.v3", help="隔离文本档文件名，默认 autosave.v3")
        if command in ("navigation", "confirmation"):
            cli.add_argument("--seat", metavar="TAG", help="当前已登记席位，单国可省略，不自动换席")
        if command == "navigation":
            cli.add_argument("--army", metavar="ID", help="单选军团并取消，可附带战线")
            cli.add_argument("--front", metavar="ID", help="配合 --army 预演战线路线")
            cli.add_argument("--fleet", metavar="ID", help="与 --sea 一起预演舰队任务")
            cli.add_argument("--sea", metavar="STATE_KEY", help="海区定义键")
            cli.add_argument("--planner", action="store_true", help="仅读取已打开的海运规划器")
        if command == "confirmation":
            cli.add_argument("--journal", metavar="KEY", help="请求日志专窗时须同时提供实例号、下标与名称")
            cli.add_argument("--instance", metavar="ID")
            cli.add_argument("--index", type=int, metavar="N")
            cli.add_argument("--name", metavar="TEXT")
        if command == "scan":
            cli.add_argument("--government", action="store_true", help="兼容保留，现默认已包含组阁预演")
            cli.add_argument("--no-government", action="store_true", help="跳过组阁预演")
        if command == "play":
            cli.add_argument("--resume", action="store_true", help="继续已投票的月中待办，不重发月令")
        if command == "run":
            cli.add_argument("--months", type=int, default=1, help="连续推进的月数，默认 1")
            cli.add_argument("--no-government", action="store_true", help="跳过组阁预演")
    opts = parser.parse_args(args)
    if opts.cmd == "start":
        print("已启动隔离游戏，PID", config.start(opts.runtime, resume=opts.resume).pid)
        return 0
    if opts.cmd == "setup":
        config.setup(opts.runtime, opts.game, opts.multi or [opts.seat], multi=bool(opts.multi))
        print("已生成隔离配置", config.PROFILE, *config.TAGS)
        return 0
    config.load(opts.runtime)
    from bridge import campaign
    if opts.cmd == "continuity":
        _show_json(campaign.diagnose_save(opts.save), on_report)
        return 0
    if opts.cmd in ("navigation", "confirmation"):
        tag = opts.seat if opts.seat is not None or len(config.TAGS) > 1 else config.TAGS[0]
        if tag not in config.TAGS:
            raise ValueError("请用 --seat 指定当前已登记的席位")
    if opts.cmd == "verify":
        campaign.verify_rounds()
        return 0
    lock = config.ROOT / "referee.lock"
    _acquire_lock(lock)
    try:
        if opts.cmd in ("decide", "event", "treaty"):
            campaign.decide_round(opts.cmd, vote=vote)
            return 0
        config.check_version()
        from bridge.engine import Bridge
        bridge = Bridge()
        if opts.cmd == "navigation":
            from bridge import navigation
            day = campaign.live_today(bridge, campaign.baseline(), tag)["date"]
            _show_json(navigation.preview(bridge, tag, day, army=opts.army, front=opts.front,
                                          fleet=opts.fleet, sea=opts.sea, planner=opts.planner), on_report)
        elif opts.cmd == "confirmation":
            from bridge import confirmation
            _show_json(confirmation.preview(bridge, tag, journal=opts.journal, instance=opts.instance,
                                            index=opts.index, name=opts.name), on_report)
        elif opts.cmd == "init":
            campaign.initialize(bridge, opts.save)
        elif opts.cmd == "scan":
            campaign.scan(bridge, not opts.no_government)
        elif opts.cmd == "play":
            campaign.play(bridge, opts.resume)
        elif opts.cmd == "run":
            campaign.run_months(bridge, opts.months, government=not opts.no_government, vote=vote)
    finally:
        lock.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--ssh-worker"]:
            from bridge.remote import serve
            sys.exit(serve(main))
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, IndexError) as exc:
        print(f"已停止。{exc}", file=sys.stderr)
        sys.exit(1)
