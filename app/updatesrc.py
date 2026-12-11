#!/usr/bin/env python3
"""更新源解析：多源检查 + 下载候选（Gitee 国内镜像优先，GitHub 兜底）。

背景：GitHub Releases 在国内访问慢/超时。发行资产由 tools/sync_repobox.py
自动同步到自建 RepoBox（raw 直链国内快），插件优先从镜像检查与下载，
失败按源自动重试、回退官方源。

config 的 update 段：
  sources   [{name, type, ...}] 并发查询全部源，取版本号最高者为准
            （同版本保留排在前面的源，下载走国内镜像更快）。
            源顺序只是「同版本时的优先级」，不是「命中第一个就停」：
            镜像源漏同步新发行版时，若按第一个可用为准，会把旧版本当成
            权威答案，用户永远检查不到新版本（0.2.1 事故根因）。
            type=gitee（国内优先，Gitee 镜像仓发行版）| repobox
            （base_url 留空自动跳过）| github（官方兜底）。
  timeout   单次请求超时秒（默认 15）
  retries   单个源的请求尝试次数（默认 2，间隔递增）

RepoBox 清单（镜像仓库根部 latest.json，由同步脚本生成）：
  {"version","tag","published_at","notes","html_url",
   "assets":[{"name","path","size","sha256"}]}
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx

GITHUB_API = "https://api.github.com"
GITEE_API = "https://gitee.com/api/v5"


class SourceError(RuntimeError):
    """更新源不可用 / 清单异常（用户可见中文）。"""


# ------------------------------------------------------------ 工具

def _safe_int(v) -> int:
    """清单字段容错转 int：非数字/空一律按 0 处理，不让 ValueError 逃逸。"""
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0

def resolve_sources(cfg: dict) -> list[dict]:
    """取有效更新源（按配置序）：未配置 / 未知类型的源自动跳过。"""
    out: list[dict] = []
    for s in (cfg.get("update") or {}).get("sources") or []:
        if not isinstance(s, dict):
            continue
        typ = s.get("type")
        if typ == "repobox":
            base = (s.get("base_url") or "").rstrip("/")
            if not base:
                continue                      # 未配域名 → 跳过（保持旧版行为）
            out.append({**s, "base_url": base})
        elif typ == "gitee":
            if s.get("repo"):
                out.append(dict(s))
        elif typ == "github":
            if s.get("repo"):
                out.append(dict(s))
    return out


def allowed_prefixes(cfg: dict) -> list[str]:
    """镜像资产下载地址白名单前缀（供 updater 放行校验用）。"""
    out = []
    for s in resolve_sources(cfg):
        if s.get("type") == "repobox":
            out.append(f"{s['base_url']}/raw/{s.get('repo') or 'fnmedia-dl'}/")
        elif s.get("type") == "gitee":
            out.append(f"https://gitee.com/{s['repo']}/releases/download/")
    return out


def strip_ver(s: str) -> str:
    """发布标识 → 纯版本号：剥 main-v / v 前缀（新格式 main-vX.Y.Z 与
    旧格式 vX.Y.Z 兼容），供版本比较与 UI 显示统一用 X.Y.Z。"""
    s = (s or "").strip()
    if s.lower().startswith("main-v"):
        return s[6:].strip()
    return s.lstrip("vV").strip()


def _ver_tuple(v: str) -> tuple[int, ...]:
    """版本号 → 数字元组（N 段，不足 3 段补零，不截断）。

    支持分支测试版四段号 v0.1.36.1（主版本号 0.1.36 + 分支序号 1）：
    主线三段 0.1.36 / 0.1.37 与分支四段 0.1.36.1 同规则比较。
    """
    import re
    nums: list[int] = []
    for piece in (v or "").split("."):
        m = re.search(r"\d+", piece)
        nums.append(int(m.group()) if m else 0)
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def _ver_newer(a: str, b: str) -> bool:
    """a 是否比 b 新：不同段数自动补零对齐后按字典序比较。

    分支四段与主线三段混比：0.1.36 < 0.1.36.1 < 0.1.37。
    """
    ta, tb = _ver_tuple(a), _ver_tuple(b)
    n = max(len(ta), len(tb))
    ta += (0,) * (n - len(ta))
    tb += (0,) * (n - len(tb))
    return ta > tb


def _get(client: httpx.Client, url: str, *, headers: dict,
         timeout: float, retries: int,
         ok_status: tuple[int, ...] = (200,),
         follow_redirects: bool = False) -> httpx.Response:
    """GET + 重试：网络类错误/非预期状态码按 attempts 重试，间隔递增。"""
    last = "请求失败"
    for attempt in range(max(1, int(retries))):
        try:
            resp = client.get(url, headers=headers, timeout=timeout,
                              follow_redirects=follow_redirects)
            if resp.status_code not in ok_status:
                raise SourceError(f"HTTP {resp.status_code}")
            return resp
        except (httpx.HTTPError, SourceError) as exc:
            last = str(exc)
            if attempt < retries - 1:
                time.sleep(0.5 * (attempt + 1))
    raise SourceError(last)


# ------------------------------------------------------------ 源适配

def _fill_sib_sha256(assets: list[dict], client: httpx.Client,
                     timeout: float) -> None:
    """发行配套 .sha256 资产 → 回填各 fpk 资产哈希（失败不阻断）。

    GitHub/Gitee 的资产下载地址都会 302 到 CDN 资产主机（实测 release
    资产恒 302），抓哈希文本必须跟随跳转，否则生产里抓空、fail-closed
    直接拒绝下载；哈希文本被跳转顶掉最坏只造成校验不符（fail-closed），
    不影响 fpk 本体逐跳白名单的下载闸。"""
    for asset in assets:
        if asset["name"].endswith(".fpk"):
            sib = next((x for x in assets
                        if x["name"] == asset["name"] + ".sha256"), None)
            if sib and sib["url"]:
                try:
                    text = _get(client, sib["url"], headers={},
                                timeout=timeout, retries=1,
                                follow_redirects=True).text
                    cand = (text.strip().split() or [""])[0].lower()
                    # 形状校验：必须是 64 位十六进制；HTML 错误页首词不采信
                    if (len(cand) == 64
                            and all(c in "0123456789abcdef" for c in cand)):
                        asset["sha256"] = cand
                except SourceError:
                    pass


def _fetch_repobox(src: dict, client: httpx.Client, *,
                   timeout: float, retries: int, current: str) -> dict:
    base, repo = src["base_url"], src.get("repo") or "fnmedia-dl"
    headers = {"user-agent": f"fnmedia-dl/{current}"}
    if src.get("token"):
        headers["Authorization"] = f"Bearer {src['token']}"
    resp = _get(client, f"{base}/raw/{repo}/latest.json",
                headers=headers, timeout=timeout, retries=retries)
    try:
        data = resp.json()
    except ValueError:
        raise SourceError("清单不是合法 JSON")
    if not isinstance(data, dict) or not data.get("version"):
        raise SourceError("清单格式异常（缺 version）")
    assets = []
    for a in data.get("assets") or []:
        if not isinstance(a, dict):
            continue
        path = a.get("path") or a.get("name") or ""
        if not path:
            continue
        assets.append({
            "name": a.get("name") or path.rsplit("/", 1)[-1],
            "url": f"{base}/raw/{repo}/{path}",
            "size": _safe_int(a.get("size")),
            "sha256": str(a.get("sha256") or "").lower(),
        })
    return {"version": strip_ver(str(data.get("version") or "")),
            "tag": data.get("tag") or "",
            "notes": data.get("notes") or "",
            "html_url": data.get("html_url") or "",
            "assets": assets}


def _fetch_github(src: dict, client: httpx.Client, *,
                  timeout: float, retries: int, current: str) -> dict:
    repo = src["repo"]
    headers = {"accept": "application/vnd.github+json",
               "user-agent": f"fnmedia-dl/{current}"}
    if src.get("token"):
        headers["authorization"] = f"Bearer {src['token']}"
    resp = _get(client, f"{GITHUB_API}/repos/{repo}/releases/latest",
                headers=headers, timeout=timeout, retries=retries,
                ok_status=(200, 404))
    if resp.status_code == 404:
        # releases/latest 的 404 有两种语义，必须区分：
        # 仓库不存在（被删/改名）→ 源不可用，不能误报「无更新」；
        # 仓库存在但尚无 release → 「暂无发布版本」的空清单。
        repo_resp = _get(client, f"{GITHUB_API}/repos/{repo}",
                         headers=headers, timeout=timeout, retries=1,
                         ok_status=(200, 404))
        if repo_resp.status_code == 404:
            raise SourceError(f"GitHub 仓库不存在或不可访问：{repo}")
        return {"version": "", "tag": "",
                "notes": "仓库暂无发布版本",
                "html_url": f"https://github.com/{repo}/releases",
                "assets": []}
    try:
        data = resp.json()
    except ValueError:
        raise SourceError("响应不是合法 JSON")
    assets = [{"name": a.get("name") or "",
               "url": a.get("browser_download_url") or "",
               "size": _safe_int(a.get("size")),
               "sha256": ""}
              for a in (data.get("assets") or []) if isinstance(a, dict)]
    _fill_sib_sha256(assets, client, timeout)
    tag = str(data.get("tag_name") or "").strip()
    return {"version": strip_ver(tag), "tag": tag,
            "notes": data.get("body") or "",
            "html_url": data.get("html_url")
            or f"https://github.com/{repo}/releases",
            "assets": assets}


def _fetch_gitee(src: dict, client: httpx.Client, *,
                 timeout: float, retries: int, current: str) -> dict:
    """Gitee 发行版（国内镜像仓）：响应形状近 GitHub，但 release 无
    html_url（代码合成）、资产无 size 字段（置 0，下载走跳过大小校验）。

    404 / 缺 tag_name 一律按「源不可用」抛 SourceError 落入下一源——
    Gitee 是镜像角色：镜像仓未建/未公开/未同步时不能把「空清单」误报成
    「无更新」，必须让检查继续落到 GitHub 兜底源。"""
    repo = src["repo"]
    headers = {"user-agent": f"fnmedia-dl/{current}"}
    if src.get("token"):
        headers["Authorization"] = f"token {src['token']}"
    resp = _get(client, f"{GITEE_API}/repos/{repo}/releases/latest",
                headers=headers, timeout=timeout, retries=retries,
                ok_status=(200, 404))
    if resp.status_code == 404:
        raise SourceError("镜像仓不可用或暂无发布版本")
    try:
        data = resp.json()
    except ValueError:
        raise SourceError("响应不是合法 JSON")
    if not isinstance(data, dict):
        raise SourceError("响应格式异常")
    tag = str(data.get("tag_name") or "").strip()
    if not tag or not strip_ver(tag):
        raise SourceError("发行版缺少 tag_name 或版本号为空")
    assets = [{"name": a.get("name") or "",
               "url": a.get("browser_download_url") or "",
               "size": _safe_int(a.get("size")),
               "sha256": ""}
              for a in (data.get("assets") or []) if isinstance(a, dict)]
    _fill_sib_sha256(assets, client, timeout)
    return {"version": strip_ver(tag), "tag": tag,
            "notes": data.get("body") or "",
            "html_url": data.get("html_url")
            or f"https://gitee.com/{repo}/releases/tag/{tag}",
            "assets": assets}


_FETCHERS = {"repobox": _fetch_repobox, "github": _fetch_github,
             "gitee": _fetch_gitee}


# ------------------------------------------------------------ 归一化

def _syntactic_url(src: dict, tag: str, name: str) -> str:
    """按约定推导某资产在该源上的直链（用作下载回退候选）。
    布局约定：RepoBox 同步脚本存 releases/{tag}/{name}（tools/sync_repobox.py），
    GitHub/Gitee 为 releases/download/{tag}/{name}。"""
    if not name or ".." in name or not tag:
        return ""
    if src.get("type") == "repobox":
        return (f"{src['base_url']}/raw/{src.get('repo') or 'fnmedia-dl'}"
                f"/releases/{tag}/{name}")
    if src.get("type") == "github":
        return (f"https://github.com/{src['repo']}/releases/"
                f"download/{tag}/{name}")
    if src.get("type") == "gitee":
        return (f"https://gitee.com/{src['repo']}/releases/"
                f"download/{tag}/{name}")
    return ""


def _normalize(current: str, src: dict, info: dict, cfg: dict,
               notice: str = "") -> dict:
    ver = info.get("version") or ""
    tag = info.get("tag") or f"main-v{ver}"
    # 跨源回退候选按新旧两种 tag 命名各合成一份（main-vX.Y.Z / 旧 vX.Y.Z），
    # 某源目录布局与 tag 命名对不上时另一条仍可命中
    tags = [tag]
    if ver:
        for t in (f"main-v{ver}", f"v{ver}"):
            if t not in tags:
                tags.append(t)
    assets = []
    for a in info.get("assets") or []:
        if not a.get("url"):
            continue
        fallbacks: list[str] = []
        for other in resolve_sources(cfg):
            for t in tags:
                u = _syntactic_url(other, t, a["name"])
                if u and u != a["url"] and u not in fallbacks:
                    fallbacks.append(u)
        assets.append({**a, "fallback_urls": fallbacks})
    latest = info.get("version") or ""
    return {"ok": True, "current": current, "latest": latest or current,
            "has_update": bool(latest) and _ver_newer(latest, current),
            "url": info.get("html_url") or "",
            "notes": (info.get("notes") or "")[:2000],
            "source": src.get("name") or src.get("type") or "",
            "notice": notice,
            "assets": assets,
            "fetched_at": int(time.time())}


# ------------------------------------------------------------ 入口

def _fetch_all(sources: list[dict], client: httpx.Client, *,
               timeout: float, retries: int, current: str
               ) -> tuple[list[tuple[dict, dict]], list[str]]:
    """并发查询全部源（单源仍内部重试 retries 次）。

    返回 (按配置顺序排列的成功结果, 失败说明)。并发而非串行的理由：
    既然要「问遍所有源」，串行会把最坏耗时叠成各源之和（一个源网络
    黑洞就吃掉 timeout×retries），前端请求会被拖死；并发下总耗时
    约等于最慢的那个源。"""
    jobs = [(i, s) for i, s in enumerate(sources)
            if _FETCHERS.get(s.get("type") or "")]
    if not jobs:
        return [], []
    slots: list[tuple[dict, dict] | None] = [None] * len(sources)
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as pool:
        futures = {
            pool.submit(_FETCHERS[s["type"]], s, client, timeout=timeout,
                        retries=retries, current=current): (i, s)
            for i, s in jobs
        }
        for fut in as_completed(futures):
            idx, src = futures[fut]
            name = src.get("name") or src.get("type") or ""
            try:
                slots[idx] = (src, fut.result())
            except SourceError as exc:
                errors.append(f"源「{name}」不可用（{exc}）")
    return [x for x in slots if x], errors


def _pick_newest(results: list[tuple[dict, dict]]
                 ) -> tuple[dict, dict]:
    """从多个源的结果里挑版本最高的那份。

    同版本不换源（保留配置里靠前的，通常就是国内镜像，下载更快）；
    版本号为空（仓库暂无发行版）的源不参与竞争。"""
    best_src, best = results[0]
    best_ver = best.get("version") or ""
    for src, info in results[1:]:
        ver = info.get("version") or ""
        if ver and _ver_newer(ver, best_ver):
            best_src, best, best_ver = src, info, ver
    return best_src, best


def _notice(results: list[tuple[dict, dict]], best: tuple[dict, dict],
            errors: list[str]) -> str:
    """检查结果提示（仅在「有源不可用」或「用了非首选源」时出现）。

    正常路径（首选源可用且版本最新）保持空串，不给用户添噪音。"""
    best_name = best[0].get("name") or best[0].get("type") or ""
    msgs = list(errors)
    if errors:
        msgs.append(f"已自动切换到备用源「{best_name}」完成检查，"
                    f"更新流程不受影响")
    first_src, first_info = results[0]
    if best[0] is not first_src:
        first_name = first_src.get("name") or first_src.get("type") or ""
        first_ver = first_info.get("version") or "无"
        best_ver = best[1].get("version") or ""
        msgs.append(f"源「{first_name}」最新仅到 {first_ver}，"
                    f"已按较新的「{best_name}」v{best_ver} 判定")
    return "；".join(msgs)


def check(cfg: dict, current: str,
          client: httpx.Client | None = None) -> dict:
    """多源检查更新：并发问遍所有源，取版本号最高者为准；
    每个源内部重试 retries 次；全部失败才抛 SourceError（含逐源原因）。

    为什么不是「第一个可用为准」：镜像源（Gitee / RepoBox）漏同步新发行版
    时会稳稳返回旧版本，一旦它排在最前，检查结果就被钉死在旧版本上，
    用户看到「已是最新」而实际早有新版（2026-12-11 0.2.1 事故）。"""
    own = client is None
    client = client or httpx.Client(trust_env=True)   # 官方源可走系统代理
    try:
        sources = resolve_sources(cfg)
        if not sources:
            raise SourceError("未配置任何更新源（update.sources）")
        upd = cfg.get("update") or {}
        timeout = float(upd.get("timeout") or 15)
        retries = int(upd.get("retries") or 2)
        results, errors = _fetch_all(sources, client, timeout=timeout,
                                     retries=retries, current=current)
        if not results:
            raise SourceError("全部更新源不可用：" + "；".join(errors))
        best = _pick_newest(results)
        return _normalize(current, best[0], best[1], cfg,
                          notice=_notice(results, best, errors))
    finally:
        if own:
            client.close()
