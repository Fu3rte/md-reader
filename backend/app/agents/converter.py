"""Converter Agent — converts a single Markdown chapter to semantic HTML.

Uses the DeepSeek LLM via ``DeepSeekClient`` to produce a lossless
Markdown → HTML transformation that preserves all content, structure
(tables, code blocks, ASCII diagrams, blockquotes), and indentation.
"""

from app.agents.deepseek_client import DeepSeekClient

# ---------------------------------------------------------------------------
# Converter system prompt (design spec §11.2)
# ---------------------------------------------------------------------------
CONVERTER_SYSTEM_PROMPT = """你是一个 Markdown → HTML 转换专家。你的输入是：
- 一个章节的 Markdown 片段
- 全局文档摘要（用于理解上下文）

你需要：
1. 将 Markdown 转换为语义化 HTML（保留所有内容，不增不减）。
2. 正确处理：表格（<table>）、代码块（<pre><code>）、ASCII 图表（<pre class="ascii">）、数学公式。
3. 表格必须保留所有列，代码块保留原始缩进。
4. 不添加原始 Markdown 中不存在的内容（严禁幻觉）。
5. 不需要添加 CSS/JS —— 输出纯 HTML 片段。

输出格式：纯 HTML 片段（无 <!DOCTYPE>、<html>、<body> 标签）"""


async def convert_section(section_md: str, global_summary: str, api_key: str) -> str:
    """Convert a single Markdown chapter to a semantic HTML fragment.

    Parameters
    ----------
    section_md : str
        Raw Markdown content for one chapter / section.
    global_summary : str
        Global document summary providing context for the LLM.
    api_key : str
        DeepSeek API key.

    Returns
    -------
    str
        Pure HTML fragment (no ``<!DOCTYPE>``, ``<html>``, or ``<body>`` tags).
    """
    client = DeepSeekClient(api_key=api_key)

    prompt = (
        f"{CONVERTER_SYSTEM_PROMPT}\n\n"
        f"## 全局文档摘要\n{global_summary}\n\n"
        f"## 章节内容\n{section_md}"
    )

    html_fragment = await client.invoke(prompt)
    return html_fragment
