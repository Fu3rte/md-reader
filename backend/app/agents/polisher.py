"""Polisher Agent — combines all chapter HTML fragments into a complete,
styled reading page with embedded CSS, GSAP animations, and navigation.

Uses the DeepSeek LLM via ``DeepSeekClient`` to wrap chapter content
with a polished, mobile-responsive HTML document shell.
"""

from __future__ import annotations

from typing import Any

from app.agents.deepseek_client import DeepSeekClient

# ---------------------------------------------------------------------------
# Polisher system prompt (design spec §11.4)
# ---------------------------------------------------------------------------
POLISHER_SYSTEM_PROMPT = """你是一个 HTML 包装专家。你的输入是：
- 多个章节的 HTML 片段（每个片段包含语义化的章节内容）
- 每个片段附带章节 id 和标题

你需要：
1. 将所有章节 HTML 片段按顺序拼接成一个完整的 HTML 文档。
2. 注入统一的 CSS 样式（浅色阅读主题，移动端自适应，排版优化）。
3. 注入 GSAP CDN + ScrollTrigger 动画（滚动渐入、章节切换动画）。
4. 在页面顶部添加目录（Table of Contents）带锚点导航。
5. 添加"返回首页"链接（顶部和底部各一个）和"全文完"页脚。
6. 绝对不要修改任何章节内容 —— 只添加视觉包装和导航元素。

## 样式规范

- **配色**：白色背景 (#ffffff)，正文深色 (#1a1a1a)，代码块背景 (#f5f5f4)，链接色 (#2563eb)
- **字体**：正文使用 Inter + Noto Sans SC（中文字体），代码使用 Geist Mono
- **布局**：内容区域 max-width 720px，水平居中；移动端 640px 断点
- **排版**：line-height ≥ 1.8，字号 ≥ 16px（移动端保持可读性）
- **代码块**：带圆角 border-radius: 8px，适当 padding，水平可滚动

## GSAP 动画要求

- 引入 GSAP CDN (https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js)
- 引入 ScrollTrigger 插件 (https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/ScrollTrigger.min.js)
- 每个章节容器添加 .chapter-section 类，实现滚动进入时的淡入上移动画
- 目录添加平滑滚动

## 输出格式

输出完整的 HTML 文档，包含 <!DOCTYPE html>、<html>、<head>、<body> 标签。
内联 CSS 放在 <style> 中，GSAP 脚本放在页面底部 <script> 中。

不要输出任何额外说明文字，只输出 HTML 文档本身。"""


def _build_user_prompt(chapters: list[dict[str, Any]]) -> str:
    """Build the user-turn prompt embedding all chapter HTML fragments."""
    sections = []
    for ch in chapters:
        sections.append(
            f"## 章节 ID: {ch.get('id', '?')}\n"
            f"## 章节标题: {ch.get('title', '?')}\n\n"
            f"{ch.get('html', '')}\n"
            "---"
        )

    chapters_block = "\n\n".join(sections)

    return f"""请将以下 {len(chapters)} 个章节的 HTML 片段合并为一个完整的、经过美化的阅读页面。

## 章节列表

{chapters_block}

请严格按照要求生成完整的 HTML 文档。"""


async def polish_html(chapters: list[dict[str, Any]], api_key: str) -> str:
    """Combine all chapter HTML fragments into a complete, styled reading page.

    Parameters
    ----------
    chapters : list[dict[str, Any]]
        List of chapter dicts, each containing:
        - ``id``: str — section identifier (e.g. ``"s1"``)
        - ``title``: str — chapter heading text
        - ``html``: str — HTML fragment for this chapter's content
    api_key : str
        DeepSeek API key.

    Returns
    -------
    str
        Complete HTML document (``<!DOCTYPE html>`` through ``</html>``)
        with embedded CSS, GSAP animations, table of contents, and
        navigation elements.

    Raises
    ------
    ValueError
        If *chapters* is empty or ``api_key`` is empty.
    """
    if not chapters:
        raise ValueError("chapters list is empty — nothing to polish.")
    if not api_key or not api_key.strip():
        raise ValueError("api_key is required.")

    client = DeepSeekClient(api_key=api_key)

    user_prompt = _build_user_prompt(chapters)
    full_prompt = f"{POLISHER_SYSTEM_PROMPT}\n\n{user_prompt}"

    html_document = await client.invoke(full_prompt)
    return html_document
