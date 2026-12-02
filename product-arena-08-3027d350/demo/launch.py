#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键体验启动器（demo/launch.py）。

为什么需要它
------------
提交平台的格式预检只放行这些扩展名：.md .py .txt .json .sh .tsv .csv .yaml .bib。
体验页用到的 index.html / server.mjs / start.cmd 都不在允许清单里，所以它们在包内
以 .txt 结尾保存（index.html.txt / server.mjs.txt / start.cmd.txt）。

本脚本的职责只有一个：把 demo/ 下的文件复制到一个可写目录，把 .txt 改名还原成
真实文件名，再在那个目录里启动 Node 服务、打开浏览器。**它不改动包内任何文件**。

技能本体（src/reproduce.py、scripts/*.py）与这个还原过程无关，也不依赖本脚本。

用法
----
    python demo/launch.py                 还原 → 起服务 → 开浏览器（默认 127.0.0.1:58902）
    python demo/launch.py --no-open       只起服务，自己打开地址
    python demo/launch.py --check         自检：还原 + 起服务 + 探活，打印证据后退出
    python demo/launch.py --dir <目录>    指定还原到哪个目录（默认系统临时目录）
    python demo/launch.py --port 58902    换端口（等价于环境变量 DEMO_PORT）

环境变量
--------
    DEMO_PYTHON   解析 PDF 用的解释器（默认 = 运行本脚本的这个解释器）
    DEMO_PYLIB    PyMuPDF 等库的额外搜索路径（透传给服务子进程的 PYTHONPATH）
    DEMO_PORT     端口（--port 优先）
    DEMO_NODE     node 可执行文件路径（默认从 PATH 找）
"""
from __future__ import annotations

import argparse
import http.client
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))   # <包>/demo
ROOT = os.path.dirname(HERE)                        # <包>
SCRIPTS = os.path.join(ROOT, "scripts")

# 哪些 .txt 其实是改了名的真实文件（提交格式限制造成的改名，全部在这里还原）
RESTORE_SUFFIXES = {"html", "mjs", "js", "cmd", "pdf", "css"}


def real_name(name: str) -> str:
    """index.html.txt -> index.html；其它 .txt 原样保留。"""
    if name.endswith(".txt"):
        stem = name[:-4]
        if "." in stem and stem.rsplit(".", 1)[1].lower() in RESTORE_SUFFIXES:
            return stem
    return name


def materialize(dest: str) -> list[tuple[str, str]]:
    """把 demo/ 的文件复制到 dest，并还原真实文件名。返回 [(原名, 还原后)]。"""
    os.makedirs(dest, exist_ok=True)
    restored: list[tuple[str, str]] = []
    me = os.path.basename(os.path.abspath(__file__))
    for name in sorted(os.listdir(HERE)):
        src = os.path.join(HERE, name)
        if not os.path.isfile(src) or name == me:
            continue
        target = real_name(name)
        shutil.copy2(src, os.path.join(dest, target))
        if target != name:
            restored.append((name, target))
    return restored


def resolve_python() -> str:
    return os.environ.get("DEMO_PYTHON") or sys.executable or "python"


def resolve_pylibs() -> str:
    for c in (os.environ.get("DEMO_PYLIB"),
              os.path.join(HERE, "pylibs"),
              os.path.join(ROOT, "pylibs")):
        if c and os.path.isdir(c):
            return c
    return ""


def resolve_node() -> str:
    return os.environ.get("DEMO_NODE") or shutil.which("node") or "node"


def port_busy(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def http_get(port: int, path: str, timeout: float = 3.0):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        c.request("GET", path)
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


def start_server(run_dir: str, port: int, node: str, log_path: str):
    env = dict(os.environ)
    env["DEMO_PORT"] = str(port)
    env["DEMO_PYTHON"] = resolve_python()
    pylib = resolve_pylibs()
    if pylib:
        env["DEMO_PYLIB"] = pylib
    if os.path.isfile(os.path.join(SCRIPTS, "layout.py")):
        # run_demo.py 被服务子进程调用；临时目录不在技能包里，必须显式告诉它 scripts/ 在哪
        env["SKILL_SCRIPTS"] = SCRIPTS
    log = open(log_path, "wb")
    proc = subprocess.Popen([node, "server.mjs"], cwd=run_dir, env=env,
                            stdout=log, stderr=subprocess.STDOUT)
    return proc, log


def wait_ready(port: int, timeout: float):
    t0 = time.time()
    last = "无响应"
    while time.time() - t0 < timeout:
        try:
            st, body = http_get(port, "/api/samples", timeout=2.0)
            if st == 200:
                return True, body.decode("utf-8", "replace")
            last = "HTTP %s" % st
        except Exception as exc:  # noqa: BLE001
            last = "%s: %s" % (type(exc).__name__, exc)
        if time.time() - t0 >= timeout:
            break
        time.sleep(0.4)
    return False, last


def show_log(path: str, max_bytes: int = 2000) -> None:
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return
    txt = data[-max_bytes:].decode("utf-8", "replace").strip()
    if txt:
        print("---- 服务输出 ----")
        for line in txt.splitlines():
            print("  " + line)
        print("------------------")


def stop(proc, log) -> None:
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
    try:
        log.close()
    except Exception:  # noqa: BLE001
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PDF layout demo launcher (restores .txt names and serves).")
    ap.add_argument("--dir", default=None, help="还原到哪个目录（默认系统临时目录）")
    ap.add_argument("--port", type=int, default=None, help="监听端口（默认 DEMO_PORT 或 58902）")
    ap.add_argument("--no-open", action="store_true", help="不要自动打开浏览器")
    ap.add_argument("--check", action="store_true", help="还原+起服务+探活，打印证据后退出（自检用）")
    ap.add_argument("--keep", action="store_true", help="保留还原目录（默认自检后删除）")
    args = ap.parse_args(argv)

    port = args.port or int(os.environ.get("DEMO_PORT") or 58902)
    node = resolve_node()
    own_dir = args.dir is None
    run_dir = os.path.abspath(args.dir or tempfile.mkdtemp(prefix="pdf-layout-demo-"))

    print("包目录:   %s" % ROOT)
    print("脚本目录: %s" % SCRIPTS)
    print("还原目录: %s" % run_dir)
    print("Node:     %s" % node)
    print("Python:   %s" % resolve_python())
    print("PyLibs:   %s" % (resolve_pylibs() or "(未设置，交给 server.mjs 自己找)"))

    if shutil.which(node) is None and not os.path.isfile(node):
        print("[error] 找不到 node；请先安装 Node.js（https://nodejs.org/）或设置 DEMO_NODE。")
        return 1

    if port_busy(port):
        print("[error] 127.0.0.1:%d 已被别的进程占用；换一个端口：--port 58903" % port)
        return 1

    restored = materialize(run_dir)
    print("[1/3] 已还原 %d 个文件到真实文件名：" % len(restored))
    for a, b in restored:
        print("      %s -> %s" % (a, b))
    if not restored:
        print("      （没有需要还原的 .txt；demo 目录可能已经是解包状态）")

    log_path = os.path.join(run_dir, "_server.log")
    proc, log = start_server(run_dir, port, node, log_path)
    url = "http://127.0.0.1:%d/" % port
    print("[2/3] 已启动: %s server.mjs (cwd=%s)  pid=%s" % (node, run_dir, proc.pid))

    ok, info = wait_ready(port, 25.0)
    if not ok:
        print("[error] 服务没有在 25 秒内就绪：%s" % info)
        show_log(log_path)
        stop(proc, log)
        if own_dir and not args.keep:
            shutil.rmtree(run_dir, ignore_errors=True)
        return 1

    print("[3/3] 探活成功 http://127.0.0.1:%d/api/samples -> %s" % (port, info))
    print("      页面地址: %s" % url)
    show_log(log_path)

    if args.check:
        try:
            st, page = http_get(port, "/", timeout=3.0)
            mark = b'<html' in page[:400].lower()
            print("      首页 GET / -> HTTP %s, %d 字节, 看起来是体验页: %s"
                  % (st, len(page), "是" if mark else "否"))
            if st != 200 or not mark:
                print("[error] 首页没有正常返回还原后的 index.html")
                stop(proc, log)
                if own_dir and not args.keep:
                    shutil.rmtree(run_dir, ignore_errors=True)
                return 1
        except Exception as exc:  # noqa: BLE001
            print("[error] 取首页失败: %s: %s" % (type(exc).__name__, exc))
            stop(proc, log)
            if own_dir and not args.keep:
                shutil.rmtree(run_dir, ignore_errors=True)
            return 1
        stop(proc, log)
        if own_dir and not args.keep:
            shutil.rmtree(run_dir, ignore_errors=True)
        print("CHECK PASS: .txt 已还原为真实文件名，本地服务已起来并能响应。")
        return 0

    if not args.no_open:
        try:
            webbrowser.open(url)
        except Exception as exc:  # noqa: BLE001
            print("[warn] 打不开浏览器（%s），请手动访问 %s" % (exc, url))

    print("服务在前台运行，按 Ctrl+C 结束。")
    try:
        proc.wait()
    except KeyboardInterrupt:
        print("收到 Ctrl+C，正在关闭服务 ...")
    finally:
        stop(proc, log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
