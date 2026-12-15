"""One OpenSSH process per command. The PC owns the referee, the controller owns the model."""
import argparse
import base64
from contextlib import redirect_stdout
import json
import os
import subprocess
import sys


def _command(directory, python):
    # Only ASCII reaches the login shell (cmd or PowerShell). CLI arguments travel on stdin.
    spec = json.dumps({"dir": directory, "python": python}).replace("'", "''")
    script = f"""$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$spec = ConvertFrom-Json '{spec}'
Set-Location -LiteralPath $spec.dir
& $spec.python -u -X utf8 v3.py --ssh-worker
exit $LASTEXITCODE"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return "powershell.exe -NoProfile -NonInteractive -OutputFormat Text -EncodedCommand " + encoded


def _send(stream, **message):
    print(json.dumps(message, separators=(",", ":")), file=stream, flush=True)


def control(argv):
    parser = argparse.ArgumentParser(description="内阁和 API 在本机，裁判、游戏和所有子命令路径在 Windows PC。")
    parser.add_argument("--ssh", required=True, metavar="HOST", help="OpenSSH 目标，如 game-host")
    parser.add_argument("--remote-dir", default=os.getenv("V3_REMOTE_DIR", "v3-agent"),
                        help="PC 上的仓库路径，默认 V3_REMOTE_DIR 或登录目录下的 v3-agent")
    parser.add_argument("--remote-python", default=os.getenv("V3_REMOTE_PYTHON", "python"),
                        help="PC 上的解释器，默认 V3_REMOTE_PYTHON 或 python")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="子命令及参数。demo/report 在本机输出 Markdown")
    opts = parser.parse_args(argv)
    if not opts.command:
        parser.error("请指定子命令，如 run --months 1")
    if opts.command[0] == "start":
        parser.error("start 需在 Windows PC 桌面执行")

    cmd = ["ssh", "-T", "--", opts.ssh, _command(opts.remote_dir, opts.remote_python)]
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("V3_API_")}
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8", env=env) as pc:
        _send(pc.stdin, argv=opts.command)
        for line in pc.stdout:
            message = json.loads(line)
            if "jobs" in message:
                from .campaign import decide_jobs
                _send(pc.stdin, votes=decide_jobs(message["jobs"]))
            else:
                sys.stdout.write(message["report"])
        return pc.wait()


def serve(main):
    wire = sys.stdout

    def receive():
        line = sys.stdin.readline()
        if not line:
            raise RuntimeError("主控已断开连接")
        return json.loads(line)

    def vote(jobs):
        _send(wire, jobs=jobs)
        return receive()["votes"]

    def report(output):
        _send(wire, report=output if isinstance(output, str) else output.read_text("utf-8"))

    with redirect_stdout(sys.stderr):
        return main(receive()["argv"], vote=vote, on_report=report)
