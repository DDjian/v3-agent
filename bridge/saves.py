"""Validate the whole AI table and save a write-once copy in the campaign directory."""
from __future__ import annotations

import hashlib
import shutil
from . import config as cfg


def filename(y, m):
    return cfg.ROOT / "evidence" / f"{y}.{m}.1.v3"


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify(turn, expected, *, bootstrap=False):
    seats = turn.seats()
    ids = {row[0] for row in seats.values()}
    disabled = {cid for cid, enabled in turn.ai.items() if enabled is False}
    if (turn.date != expected or not expected.endswith(".1") or set(seats) != set(cfg.TAGS)
            or len(ids) != len(cfg.TAGS) or turn.player not in ids
            or any(type(enabled) is not bool for _, enabled in seats.values())):
        raise ValueError(f"日期、玩家或登记席位不匹配，实际 {turn.date} {seats}")
    if disabled - ids or (not bootstrap and disabled != ids):
        raise ValueError(f"原生 AI 关闭范围不符。仅允许 {cfg.TAGS}，实际关闭的国家 ID 为 {sorted(disabled)}")


def archive(source, turn):
    from .intel import Turn
    y, m, _ = map(int, turn.date.split("."))
    target = filename(y, m)
    digest = sha(source)
    with source.open("rb") as src, target.open("xb") as out:
        shutil.copyfileobj(src, out)
    if sha(target) != digest or sha(source) != digest:
        raise ValueError("另存校验失败，暂停核对，勿重发")
    copied = Turn.load(target)
    verify(copied, turn.date)
    if copied.seats() != turn.seats():
        raise ValueError("另存时席位发生变化")
    return {"date": turn.date, "path": target.relative_to(cfg.ROOT).as_posix(),
            "sha256": digest, "bytes": target.stat().st_size, "seats": turn.seats()}
