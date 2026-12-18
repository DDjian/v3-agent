"""One local game and one set of registered seats per referee process."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from importlib import import_module
from pathlib import Path

SUPPORTED = ("GBR", "FRA", "PRU")
_TAG_RE = re.compile(r"^[A-Z0-9]{2,4}$")
DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "runtime"
TAGS = ["GBR"]
plugin = None
ROOT, GAME = DEFAULT_ROOT, None
PROFILE, MOD, RUNS = ROOT / "profile", ROOT / "mod", ROOT / "rounds"
METHODS, REGIONS, NATIVE, GOODS, BUILDINGS = {}, [], {}, [], []
CATALOGUE = {k: {} for k in ("law", "research", "institution")}


def configure(root, game, tags, *, multi=False):
    global ROOT, GAME, PROFILE, MOD, RUNS, plugin
    if not tags or len(set(tags)) != len(tags) or any(not isinstance(t, str) or not _TAG_RE.fullmatch(t) for t in tags):
        raise ValueError("席位必须是不同的 2-4 位大写国家代码（如 GBR、FRA、PRU）")
    if multi is not (len(tags) > 1):
        raise ValueError("单国仅允许一个席位。多国请用 --multi 指定至少两个不同国家")
    plugin = None
    if multi:
        try:
            plugin = import_module("extensions.multi_agent")
        except ModuleNotFoundError as exc:
            raise ValueError("缺少仓库内的 extensions/multi_agent.py，无法启用多国模式") from exc
    TAGS[:] = tags
    ROOT, GAME = Path(root).resolve(), Path(game).resolve() / "game"
    PROFILE, MOD, RUNS = ROOT / "profile", ROOT / "mod", ROOT / "rounds"


def load_tables(tables):
    for target, key in ((METHODS, "methods"), (NATIVE, "native")):
        target.clear()
        target.update(tables[key])
    REGIONS[:] = tables["regions"]
    GOODS[:] = tables["goods"]
    BUILDINGS[:] = discover_buildings(GAME) or sorted(set(tables.get("buildings") or ()))
    for group, mapping in CATALOGUE.items():
        mapping.clear()
        mapping.update(tables["catalogue"][group])


def discover_buildings(game):
    """Read every building type defined by the installed game, including enabled content files."""
    if not game:
        return []
    root = Path(game) / "common/buildings"
    if not root.is_dir():
        return []
    found = set()
    for source in sorted(root.rglob("*.txt")):
        text = re.sub(r"(?m)#.*$", "", source.read_text("utf-8-sig"))
        found.update(re.findall(r"(?m)^building_([A-Za-z0-9_]+)\s*=\s*\{", text))
    return sorted(found)


def localization(game):
    # Keep only the three exact reverse lookups used by the save auditor.
    common = game / "common"
    keys = {}
    for group, folder in (("law", "laws"), ("research", "technology/technologies"),
                          ("institution", "institutions")):
        for source in (common / folder).rglob("*.txt"):
            for key in re.findall(r"(?m)^(\w+)\s*=\s*\{", source.read_text("utf-8-sig")):
                keys[key] = group
    result = {k: {} for k in CATALOGUE}
    for source in (game / "localization/simp_chinese").rglob("*.yml"):
        for key, label in re.findall(r'(?m)^\s*(\w+):\d*\s*"([^"\r\n]+)"', source.read_text("utf-8-sig")):
            if key in keys:
                mapping = result[keys[key]]
                if mapping.setdefault(label, key) != key:
                    mapping[label] = None  # Ambiguous labels go to manual review.
    return result


def extract_tables(game):
    from . import adviser, mechanics
    data = mechanics.extract(game)
    data["native"] = adviser.extract(game)
    goods = (game / "common/goods/00_goods.txt").read_text("utf-8-sig")
    data["goods"] = re.findall(r"(?m)^(\w+)\s*=\s*\{", goods)
    data["catalogue"] = localization(game)
    data["buildings"] = discover_buildings(game)
    if (not data["methods"] or not data["regions"] or not data["buildings"]
            or not all(data["catalogue"].values())
            or set(data["goods"]) != set(data["native"]["base_price"])):
        raise ValueError("本机数据表或简中本地化不完整，请核对安装目录和版本")
    return data


def check_version():
    settings = GAME.parent / "launcher/launcher-settings.json"
    version = json.loads(settings.read_text("utf-8-sig"))["rawVersion"]
    if version != "1.15.3":
        print(f"提示：检测到游戏版本 {version}（原测试基于 1.15.3），继续运行。", file=sys.stderr)
    for path in (GAME.parent / "binaries/victoria3.exe", GAME / "gui/eventwindow.gui",
                 GAME / "gui/politics_panel_reform_government.gui"):
        if not path.is_file():
            raise FileNotFoundError(path)


def setup(root, game, tags, *, multi=False):
    from . import engine
    configure(root, game, tags, multi=multi)
    if ROOT.is_relative_to(GAME.parent) or (ROOT.exists() and any(
            item.name != "reports" for item in ROOT.iterdir())):
        raise ValueError("请选择游戏安装外的空运行目录，勿覆盖历史档或个人配置")
    check_version()
    tables = extract_tables(GAME)
    ROOT.mkdir(parents=True, exist_ok=True)
    engine.setup()
    (ROOT / "evidence").mkdir()
    (ROOT / "tables.json").write_text(json.dumps(tables, ensure_ascii=False), "utf8")
    (ROOT / "config.json").write_text(json.dumps({
        "game": str(GAME.parent), "seats": TAGS, "multi": multi
    }, ensure_ascii=False, indent=2), "utf8")
    load_tables(tables)


def load(root):
    root = Path(root).resolve()
    if not (root / "config.json").is_file():
        raise ValueError(f"请先运行 setup。找不到 {root / 'config.json'}")
    spec = json.loads((root / "config.json").read_text("utf8"))
    configure(root, spec["game"], spec["seats"], multi=spec["multi"])
    if ROOT.is_relative_to(GAME.parent):
        raise ValueError("运行目录不可位于游戏目录中")
    load_tables(json.loads((ROOT / "tables.json").read_text("utf8")))


def start(root, *, resume=False):
    """在 Windows 交互桌面启动已配置的独立游戏。"""
    if os.environ.get("SSH_CONNECTION"):
        raise RuntimeError("请在 Windows 游戏 PC 的桌面终端运行 start，SSH 会话无法显示游戏窗口")
    load(root)
    exe = GAME.parent / "binaries/victoria3.exe"
    args = [str(exe), "-gdpr-compliant", "-debug_mode",
            f"-userdir={PROFILE.as_posix()}", "-windowed", "-filewatcher"]
    if resume:
        args.append("-continuelastsave")
    return subprocess.Popen(args, cwd=exe.parent)
