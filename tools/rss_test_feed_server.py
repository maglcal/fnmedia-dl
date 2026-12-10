#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RSS 订阅本地测试源（fnmedia-dl rss 分支）。

零依赖，只用 Python 标准库 http.server，产出受控的 RSS 2.0 feed，覆盖
BEP 36 解析优先级、三层去重、三轴过滤、剧集去重 / 多版本择优 / 集数开关 /
遗漏检测、条件请求(304)、源停滞提醒等测试场景。

条目全部用假 hash（40 位 hex），不指向任何真实内容，只验证解析与逻辑链路。
不要开 auto_download 去真拉这些假 hash——拉不到元数据，只会堆 failed 任务。
要测派发链路就用一个你自己的真实种子链接单独测。

启动：
    python tools/rss_test_feed_server.py            # 默认 0.0.0.0:8088
    python tools/rss_test_feed_server.py 9000       # 换端口

本机测：浏览器开 http://127.0.0.1:8088/ 看场景清单
真机测：把本文件拷到 NAS 上 python3 跑，订阅 http://<NAS_IP>:8088/<场景>
        或在同网段 Windows 上跑，订阅 http://<Windows_IP>:8088/<场景>（放行 8088）

动态场景 /evolving：先订阅它，然后浏览器点首页的「发布下一集」，
再在应用里点该订阅的「立即检查」，可观察新条目被拉入 / 自动派发。
"""
from __future__ import annotations

import hashlib
import html
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

STATE = {"step": 0}          # /evolving 当前已发布到第几集
LOCK = threading.Lock()


def magnet(seed: str) -> str:
    """假磁力：40 位 hex（解析器要求 32~40 位）。"""
    return "magnet:?xt=urn:btih:" + seed * 40


def rss(items: list[str]) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\r\n'
        '<rss version="2.0" '
        'xmlns:torrent="http://xmlns.ezrss.it/0.1/" '
        'xmlns:media="http://search.yahoo.com/mrss/">'
        '<channel><title>RSS Test Feed</title>'
        '<link>http://example.invalid/</link>'
        '<description>fnmedia-dl rss branch test source</description>'
        + "".join(items) + "</channel></rss>"
    ).encode("utf-8")


def link_item(guid: str, title: str, link: str) -> str:
    return (f"<item><title>{html.escape(title)}</title>"
            f"<guid>{guid}</guid><link>{link}</link></item>")


def enc_item(guid: str, title: str, url: str, length: int = 0,
             typ: str = "application/x-bittorrent") -> str:
    return (f"<item><title>{html.escape(title)}</title>"
            f'<guid>{guid}</guid><enclosure url="{url}" '
            f'length="{length}" type="{typ}"/></item>')


# ---------------------------------------------------------------- 场景

def feed_basic() -> bytes:
    """基础：三条磁力入库 + 详情页普通链接不入库 + 播客音频不入库。"""
    return rss([
        link_item("b1", "DemoShow.S01E01.1080p", magnet("a")),
        link_item("b2", "DemoShow.S01E02.1080p", magnet("b")),
        link_item("b3", "DemoShow.S01E03.720p", magnet("c")),
        link_item("b4", "Detail page only (no magnet)",
                  "https://example.invalid/detail/4"),
        enc_item("b5", "Podcast audio (non-torrent)",
                 "https://example.invalid/e.mp3", 0, "audio/mpeg"),
    ])


def feed_episodes() -> bytes:
    """剧集：E01/E02/E03 + E01 的 PROPER 洗版 + E05（缺 E04 测遗漏）。"""
    return rss([
        link_item("e1", "DemoShow.S01E01.1080p", magnet("a")),
        link_item("e2", "DemoShow.S01E02.1080p", magnet("b")),
        link_item("e3", "DemoShow.S01E03.1080p", magnet("c")),
        link_item("e4", "DemoShow.S01E01.PROPER.1080p", magnet("d")),
        link_item("e5", "DemoShow.S01E05.1080p", magnet("e")),
    ])


def feed_filter() -> bytes:
    """过滤：must=1080p / must_not=CAM，四选一。"""
    return rss([
        link_item("f1", "Release.1080p.Good", magnet("a")),
        link_item("f2", "Release.CAM.Bad", magnet("b")),
        link_item("f3", "Release.2160p.Good", magnet("c")),
        link_item("f4", "Release.1080p.CAM", magnet("d")),
    ])


def feed_dupes() -> bytes:
    """去重：两条同资源身份（同 hash）不同 guid；两条同标题不同 hash。"""
    return rss([
        link_item("d1", "Same resource (first)", magnet("a")),
        link_item("d2", "Same resource (second)", magnet("a")),
        link_item("d3", "Same title different hash", magnet("b")),
        link_item("d4", "Same title different hash v2", magnet("c")),
    ])


def feed_stale() -> bytes:
    """停滞：空 feed（channel 无 item），配 stale_days 触发提醒。"""
    return rss([])


def feed_enclosure() -> bytes:
    """BEP 36 优先级：enclosure 同时撞 link 磁力 / infoHash / 描述磁力，
    应取 enclosure（.torrent + length 作大小）。"""
    return rss([
        '<item><title>Priority.Combo</title><guid>ge</guid>'
        f'<link>{magnet("b")}</link>'
        '<torrent:infoHash>' + "a" * 40 + '</torrent:infoHash>'
        '<enclosure url="https://example.invalid/file.torrent" '
        'length="123456" type="application/x-bittorrent"/>'
        f'<description>grab {magnet("c")}</description></item>',
    ])


def feed_evolving() -> bytes:
    """动态：step=N 表示已发布 E01..E0N，用「发布下一集」推进。"""
    with LOCK:
        step = STATE["step"]
    seeds = "abcdefghij"
    items = [link_item(f"v{i}", f"Evolving.S01E{i:02d}.1080p",
                       magnet(seeds[(i - 1) % len(seeds)]))
             for i in range(1, step + 1)]
    if not items:
        items = [link_item("v0", "Evolving waiting for episode 01",
                           "https://example.invalid/waiting")]
    return rss(items)


SCENES = {
    "basic": (feed_basic, "基础解析：3 条磁力入库，2 条非种子不入库", {}),
    "episodes": (feed_episodes, "剧集：去重 + PROPER 多版本择优 + 遗漏检测",
                 {"enabled": True, "priority": ["PROPER"], "omit_detect": True}),
    "filter": (feed_filter, "过滤：must=1080p、must_not=CAM → 只留第一条",
               {"must": ["1080p"], "must_not": ["CAM"]}),
    "dupes": (feed_dupes, "指纹去重：同 hash 只收一条，同标题不同 hash 都收", {}),
    "stale": (feed_stale, "源停滞：空 feed，配 stale_days=1 触发提醒", {}),
    "enclosure": (feed_enclosure, "BEP 36 优先级：enclosure 胜过 link/infoHash/描述",
                  {}),
    "evolving": (feed_evolving, "动态：点「发布下一集」后「立即检查」，看新条目进入",
                 {}),
}

INDEX_HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>fnmedia-dl RSS 测试源</title>
<style>
body{font:14px/1.6 -apple-system,Segoe UI,Microsoft YaHei,sans-serif;max-width:1000px;margin:32px auto;padding:0 16px;color:#222}
h1{font-size:22px}table{border-collapse:collapse;width:100%;margin-top:12px}
th,td{border:1px solid #ddd;padding:8px 10px;text-align:left;vertical-align:top}
th{background:#f6f6f6}code{background:#f2f2f2;padding:1px 5px;border-radius:3px}
button{font:inherit;padding:6px 14px;margin:4px 6px 4px 0;cursor:pointer}
.note{background:#fff8e1;border-left:4px solid #ffb300;padding:10px 14px;margin:14px 0}
</style></head><body>
<h1>fnmedia-dl · RSS 订阅测试源</h1>
<p>本机地址栏里把 <code>127.0.0.1:8088</code> 换成真机/同网段可访问的地址，填进应用的订阅框即可。所有条目是假 hash，不指向任何真实内容——<b>只测解析/去重/过滤/剧集逻辑，别开自动下载去真拉元数据</b>。</p>
<div class="note">建议每个场景单独建一个订阅；打开「立即检查」看条目，建议先关自动下载。剧集场景要开「剧集去重」，过滤场景要配过滤词，见下表。</div>
<table><tr><th>场景</th><th>订阅 URL</th><th>推荐配置</th><th>预期现象</th></tr>
__ROWS__
</table>
<h2>动态场景控制</h2>
<p>当前已发布到第 <b id="step">?</b> 集。</p>
<button onclick="act('/advance')">发布下一集</button>
<button onclick="act('/reset')">重置到第 0 集</button>
<p id="msg"></p>
<script>
function load(){fetch('/state').then(r=>r.json()).then(d=>document.getElementById('step').textContent=d.step)}
function act(p){fetch(p).then(r=>r.json()).then(d=>{document.getElementById('msg').textContent=JSON.stringify(d);load()})}
load();
</script>
</body></html>"""


def index_html(base: str) -> bytes:
    rows = []
    for name, (_, desc, cfg) in SCENES.items():
        cfgtxt = "、".join(f"{k}={v}" for k, v in cfg.items()) or "默认"
        rows.append(
            f"<tr><td>{html.escape(name)}</td>"
            f'<td><a href="/{name}">{base}/{name}</a></td>'
            f"<td><code>{html.escape(cfgtxt)}</code></td>"
            f"<td>{html.escape(desc)}</td></tr>")
    return INDEX_HTML.replace("__ROWS__", "".join(rows)).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code: int, body: bytes, ctype: str, etag: str = "") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if etag:
            self.send_header("ETag", etag)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:                     # noqa: N802
        path = urlparse(self.path).path.lstrip("/")
        base = f"http://{self.headers.get('Host', '127.0.0.1:8088')}"
        if path == "":
            return self._send(200, index_html(base), "text/html; charset=utf-8")
        if path == "state":
            with LOCK:
                step = STATE["step"]
            return self._send(200, ('{"step":%d}' % step).encode(),
                              "application/json; charset=utf-8")
        if path in ("advance", "reset"):
            with LOCK:
                if path == "advance":
                    STATE["step"] += 1
                else:
                    STATE["step"] = 0
                step = STATE["step"]
            return self._send(200, ('{"ok":true,"step":%d}' % step).encode(),
                              "application/json; charset=utf-8")
        scene = SCENES.get(path)
        if not scene:
            return self._send(404, b"unknown scene", "text/plain; charset=utf-8")
        body = scene[0]()
        etag = '"' + hashlib.md5(body).hexdigest() + '"'
        # 条件请求：连续「立即检查」走 304，测无更新/停滞路径
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.end_headers()
            return
        self._send(200, body, "application/rss+xml; charset=utf-8", etag)

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[rss-test] " + (fmt % args) + "\n")


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8088
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"RSS test source listening on http://0.0.0.0:{port}/")
    print("Scenes:", ", ".join(SCENES))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()


if __name__ == "__main__":
    main()
