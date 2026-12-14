#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["anthropic>=1.0", "pydantic>=2", "feedparser>=6"]
# ///
"""每日新闻看板:抓取 RSS -> Claude 筛选/合并/中文摘要 -> 生成静态 HTML。

用法:
    uv run --script build.py            # 正常生成
    uv run --script build.py --no-ai    # 跳过 AI,只生成原始标题版
"""
from __future__ import annotations

import html
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import feedparser
from pydantic import BaseModel

from feeds import CATEGORIES, FEEDS

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
ARCHIVE = OUT / "archive"

MODEL = __import__("os").environ.get("NEWS_MODEL", "claude-opus-5-5")
_env = __import__("os").environ
# 后端:claude-code = 本机 Claude Code(订阅用量);api = Anthropic API(需要 API 额度)
BACKEND = _env.get("NEWS_BACKEND") or ("api" if _env.get("ANTHROPIC_API_KEY") else "claude-code")
CC_MODEL = _env.get("NEWS_CC_MODEL", "sonnet")
WINDOW_HOURS = 30        # 只看最近这么多小时内的新闻
MAX_PER_FEED = 20        # 每个源最多取多少条(取最新的)
SNIPPET_CHARS = 280      # 传给模型的每条摘要长度上限
USER_AGENT = "Mozilla/5.0 (compatible; news-dashboard/1.0)"


@dataclass
class Item:
    id: int
    category: str
    source: str
    title: str
    snippet: str
    link: str
    published: datetime | None


# ---------------------------------------------------------------- 抓取

def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def fetch_feed(feed: dict) -> list[dict]:
    req = urllib.request.Request(feed["url"], headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        parsed = feedparser.parse(resp.read())
    if not parsed.entries:
        raise ValueError("源里没有任何条目")
    cutoff = datetime.now(timezone.utc) - timedelta(hours=WINDOW_HOURS)
    rows = []
    for e in parsed.entries:
        ts = e.get("published_parsed") or e.get("updated_parsed")
        published = datetime(*ts[:6], tzinfo=timezone.utc) if ts else None
        if published and published < cutoff:
            continue
        title, link = _clean(e.get("title", "")), e.get("link", "")
        if not title or not link.startswith("http"):
            continue
        rows.append({
            "category": feed["category"], "source": feed["name"], "title": title,
            "snippet": _clean(e.get("summary", ""))[:SNIPPET_CHARS],
            "link": link, "published": published,
        })
    rows.sort(key=lambda r: r["published"] or cutoff, reverse=True)
    return rows[:MAX_PER_FEED]


def fetch_all() -> tuple[list[Item], list[str]]:
    failed: list[str] = []
    rows: list[dict] = []

    def safe(feed):
        try:
            return fetch_feed(feed)
        except Exception as exc:  # 单个源失败不影响整体
            failed.append(f"{feed['name']}: {exc}")
            return []

    with ThreadPoolExecutor(max_workers=12) as pool:
        for result in pool.map(safe, FEEDS):
            rows.extend(result)

    seen, items = set(), []
    for r in rows:
        if r["link"] in seen:
            continue
        seen.add(r["link"])
        items.append(Item(id=len(items) + 1, **r))
    return items, failed


# ---------------------------------------------------------------- AI 摘要

Category = Literal["world", "business", "tech", "china", "korea"]


class Story(BaseModel):
    title: str            # 中文标题
    summary: str          # 2-3 句中文摘要
    why: str              # 一句话:为什么重要
    importance: int       # 1-5,5 最重要
    source_ids: list[int]  # 引用的原始条目编号


class Section(BaseModel):
    category: Category
    stories: list[Story]


class Briefing(BaseModel):
    overview: str             # 今日总览,3-4 句
    top_stories: list[Story]  # 全局最重要的 3-5 件事
    sections: list[Section]


SYSTEM = """你是一位资深国际新闻编辑,为一位中文读者编写每日晨间简报。

你会收到过去约 30 小时内来自多家媒体的新闻条目,每条带编号、分类提示、来源和标题。请:

1. 把报道同一事件的条目合并成一条新闻。被多家媒体同时报道是"大事"的强信号。
2. 选出真正重要的事:有实质影响的政治、外交、冲突、灾害、政策、市场和技术进展。忽略软新闻、评论、体育娱乐、产品测评和琐碎更新。
3. top_stories 放全局最重要的 3-5 件事;sections 按 world(国际时事)、business(财经市场)、tech(科技与 AI)、china(中国)、korea(韩国)分组,每组 3-6 条,没有值得报的可以更少。top_stories 里出现过的事不要在 sections 里重复。
4. 所有输出用简体中文。title 简洁具体;summary 用 2-3 句讲清楚发生了什么;why 用一句话说明为什么值得关注。人名、机构名首次出现时可保留原文。
5. 只根据给出的条目写,不要补充条目里没有的事实或数字;条目信息不足时就写得保守一些。
6. source_ids 填写该新闻依据的条目编号,只能用给出的编号。
7. importance 为 1-5 的整数,5 表示影响全球的重大事件。"""


def build_prompt(items: list[Item]) -> str:
    now = datetime.now(timezone.utc)
    lines = []
    for it in items:
        age = f"{int((now - it.published).total_seconds() // 3600)}小时前" if it.published else "时间未知"
        line = f"[{it.id}] ({it.category} | {it.source} | {age}) {it.title}"
        if it.snippet:
            line += f" — {it.snippet}"
        lines.append(line)
    return f"今天是 {datetime.now():%Y-%m-%d}。以下是新闻条目:\n\n" + "\n".join(lines)


def summarize_claude_code(items: list[Item]) -> Briefing:
    """用本机 Claude Code 的无界面模式生成摘要,走 Claude 订阅用量,不需要 API 额度。"""
    import json
    import os
    import shutil
    import subprocess

    claude = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    proc = subprocess.run(
        [claude, "-p", "--output-format", "json",
         "--json-schema", json.dumps(Briefing.model_json_schema()),
         "--system-prompt", SYSTEM, "--tools", "", "--model", CC_MODEL,
         "--no-session-persistence", "--strict-mcp-config", "--setting-sources", ""],
        input=build_prompt(items), capture_output=True, text=True, timeout=900, env=env, cwd=ROOT,
    )
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"claude 命令没有返回 JSON (exit {proc.returncode}): {(proc.stderr or proc.stdout)[:300]}")
    if data.get("is_error") or not data.get("structured_output"):
        raise RuntimeError(f"claude 命令失败: {str(data.get('result'))[:300]}")
    print(f"AI 摘要完成(Claude Code): 模型 {', '.join(data.get('modelUsage', {}))}, 用时 {data.get('duration_ms', 0) // 1000}s")
    return Briefing.model_validate(data["structured_output"])


def summarize_api(items: list[Item]) -> Briefing:
    import anthropic

    # 新闻里常有战争、网络攻击等内容;安全分类器误拒时自动换模型重试。
    # Haiku 不支持服务端 fallback,所以只对其他模型开启。
    fallback = {} if "haiku" in MODEL else {
        "betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    client = anthropic.Anthropic()
    response = client.beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        **fallback,
        output_config={"effort": "medium"},
        system=SYSTEM,
        messages=[{
            "role": "user",
            "content": build_prompt(items),
        }],
        output_format=Briefing,
    )
    if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
        raise RuntimeError(f"模型未返回完整结果 (stop_reason={response.stop_reason})")
    u = response.usage
    print(f"AI 摘要完成: 模型 {response.model}, 输入 {u.input_tokens} / 输出 {u.output_tokens} tokens")
    return response.parsed_output


# ---------------------------------------------------------------- 渲染

CSS = """
:root{--bg:#f6f4ef;--card:#fff;--ink:#1c1b19;--muted:#6f6b63;--line:#e4e0d6;--accent:#b4411f}
@media(prefers-color-scheme:dark){:root{--bg:#151412;--card:#1e1d1a;--ink:#ece9e2;--muted:#9a958a;--line:#2e2c27;--accent:#e8825f}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 -apple-system,"PingFang SC","Noto Sans SC","Microsoft YaHei",sans-serif}
main{max-width:1080px;margin:0 auto;padding:40px 20px 80px}
header{border-bottom:2px solid var(--ink);padding-bottom:18px;margin-bottom:28px}
h1{font-size:34px;margin:0;letter-spacing:.02em}
.date{color:var(--muted);font-size:14px;margin-top:4px}
.overview{font-size:17px;margin:18px 0 0;max-width:820px}
.notice{background:var(--card);border-left:3px solid var(--accent);padding:10px 14px;margin:18px 0 0;font-size:14px;color:var(--muted)}
h2{font-size:14px;letter-spacing:.14em;color:var(--accent);margin:40px 0 14px;font-weight:700}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(320px,1fr))}
.top .grid{grid-template-columns:repeat(auto-fill,minmax(420px,1fr))}
article{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.top article{border-top:3px solid var(--accent)}
h3{font-size:17px;line-height:1.4;margin:0 0 6px}
.top h3{font-size:20px}
p{margin:0 0 8px}
.why{color:var(--muted);font-size:14px}
.why b{color:var(--ink);font-weight:600}
.meta{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;font-size:12.5px;color:var(--muted);margin-top:10px}
.meta a{color:var(--muted);text-decoration:none;border-bottom:1px solid var(--line)}
.meta a:hover{color:var(--accent);border-color:var(--accent)}
.dots{letter-spacing:2px;color:var(--accent)}
.dots i{color:var(--line);font-style:normal}
ul.raw{list-style:none;margin:0;padding:0}
ul.raw li{padding:9px 0;border-bottom:1px solid var(--line)}
ul.raw a{color:var(--ink);text-decoration:none}
ul.raw a:hover{color:var(--accent)}
ul.raw span{color:var(--muted);font-size:12.5px;margin-left:8px}
footer{margin-top:48px;padding-top:16px;border-top:1px solid var(--line);font-size:13px;color:var(--muted)}
footer a{color:var(--muted);margin-right:12px}
@media(max-width:480px){.top .grid,.grid{grid-template-columns:1fr}h1{font-size:28px}}
"""

WEEKDAYS = "一二三四五六日"
esc = html.escape


def story_html(story: Story, by_id: dict[int, Item]) -> str:
    level = max(1, min(5, story.importance))
    dots = "●" * level + f"<i>{'●' * (5 - level)}</i>"
    links, seen = [], set()
    for sid in story.source_ids:
        it = by_id.get(sid)
        if it and it.source not in seen:  # 每家媒体只列一个链接
            seen.add(it.source)
            links.append(f'<a href="{esc(it.link, quote=True)}" target="_blank" rel="noopener">{esc(it.source)}</a>')
    return (
        f"<article><h3>{esc(story.title)}</h3><p>{esc(story.summary)}</p>"
        f'<p class="why"><b>为什么重要:</b>{esc(story.why)}</p>'
        f'<div class="meta"><span class="dots" title="重要度 {level}/5">{dots}</span>{"".join(links)}</div></article>'
    )


def briefing_body(b: Briefing, items: list[Item]) -> str:
    by_id = {it.id: it for it in items}
    parts = [f'<section class="top"><h2>今日头条</h2><div class="grid">'
             + "".join(story_html(s, by_id) for s in b.top_stories) + "</div></section>"]
    sections = {s.category: s for s in b.sections}
    for key, label in CATEGORIES.items():
        sec = sections.get(key)
        if not sec or not sec.stories:
            continue
        stories = sorted(sec.stories, key=lambda s: -s.importance)
        parts.append(f'<section><h2>{esc(label)}</h2><div class="grid">'
                     + "".join(story_html(s, by_id) for s in stories) + "</div></section>")
    return "".join(parts)


def raw_body(items: list[Item]) -> str:
    parts = []
    for key, label in CATEGORIES.items():
        rows = [it for it in items if it.category == key]
        rows.sort(key=lambda it: it.published.timestamp() if it.published else 0, reverse=True)
        rows = rows[:15]
        if not rows:
            continue
        lis = "".join(
            f'<li><a href="{esc(it.link, quote=True)}" target="_blank" rel="noopener">{esc(it.title)}</a>'
            f"<span>{esc(it.source)}</span></li>" for it in rows)
        parts.append(f'<section><h2>{esc(label)}</h2><ul class="raw">{lis}</ul></section>')
    return "".join(parts)


def page(body: str, overview: str, notice: str, stats: str, archive_prefix: str) -> str:
    now = datetime.now()
    past = sorted((p.stem for p in ARCHIVE.glob("*.html")), reverse=True)[:8]
    archive_links = "".join(f'<a href="{archive_prefix}{d}.html">{d}</a>' for d in past)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>每日新闻看板 · {now:%Y-%m-%d}</title><style>{CSS}</style></head>
<body><main>
<header><h1>每日新闻看板</h1>
<div class="date">{now:%Y年%m月%d日} 星期{WEEKDAYS[now.weekday()]} · 生成于 {now:%H:%M}</div>
{f'<p class="overview">{esc(overview)}</p>' if overview else ''}
{f'<div class="notice">{esc(notice)}</div>' if notice else ''}
</header>
{body}
<footer><div>{esc(stats)}</div><div style="margin-top:8px">往期:{archive_links or '暂无'}</div></footer>
</main></body></html>"""


# ---------------------------------------------------------------- 主流程

def main() -> int:
    use_ai = "--no-ai" not in sys.argv
    ARCHIVE.mkdir(parents=True, exist_ok=True)

    items, failed = [], []
    for attempt in range(3):  # 电脑刚唤醒时网络可能还没连上
        items, failed = fetch_all()
        if items:
            break
        print(f"没有抓到任何新闻(第 {attempt + 1} 次),60 秒后重试…")
        time.sleep(60)
    if not items:
        print("抓取失败,保留上一次的页面。", *failed, sep="\n  ")
        return 1
    print(f"抓到 {len(items)} 条新闻,{len(FEEDS) - len(failed)}/{len(FEEDS)} 个源成功")
    for f in failed:
        print(f"  失败: {f}")

    overview = notice = ""
    body = None
    if use_ai:
        try:
            briefing = summarize_claude_code(items) if BACKEND == "claude-code" else summarize_api(items)
            overview, body = briefing.overview, briefing_body(briefing, items)
        except Exception as exc:
            import anthropic
            if isinstance(exc, anthropic.AuthenticationError) or "api_key" in str(exc) or "credentials" in str(exc).lower():
                notice = "未找到可用的 Anthropic 凭据,今天显示的是未经 AI 筛选的原始标题。"
            elif isinstance(exc, anthropic.RateLimitError):
                notice = "Anthropic API 限流,今天显示的是未经 AI 筛选的原始标题。"
            elif isinstance(exc, anthropic.APIConnectionError):
                notice = "无法连接 Anthropic API,今天显示的是未经 AI 筛选的原始标题。"
            else:
                notice = f"AI 摘要失败({type(exc).__name__}),今天显示的是未经 AI 筛选的原始标题。"
            print(f"AI 摘要失败: {type(exc).__name__}: {exc}")
    else:
        notice = "以 --no-ai 模式生成:未经 AI 筛选的原始标题。"
    if body is None:
        body = raw_body(items)

    stats = f"来源 {len(FEEDS) - len(failed)}/{len(FEEDS)} 个 · 原始条目 {len(items)} 条" + (f" · {'Claude Code ' + CC_MODEL if BACKEND == 'claude-code' else MODEL}" if not notice else "")
    today = f"{datetime.now():%Y-%m-%d}"
    (ARCHIVE / f"{today}.html").write_text(page(body, overview, notice, stats, ""), encoding="utf-8")
    (OUT / "index.html").write_text(page(body, overview, notice, stats, "archive/"), encoding="utf-8")
    print(f"已生成 {OUT / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
