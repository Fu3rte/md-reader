"""Auditor Agent — validates generated HTML against source Markdown.

Checks completeness, table/code-block integrity, hallucination,
and length ratio. Returns a PASS / FAIL verdict with specific
issue descriptions.
"""

from __future__ import annotations

from app.agents.deepseek_client import DeepSeekClient

# ---------------------------------------------------------------------------
# Prompt template (Section 11.3 of the design spec)
# ---------------------------------------------------------------------------

AUDITOR_SYSTEM_PROMPT = """你是一个 HTML 质量审计员。对比原始 Markdown 片段和生成的 HTML，检查：

1. 章节完整性：HTML 是否包含该章节所有内容？
2. 表格校验：行列数是否与 MD 一致？列是否缺失？
3. 代码块校验：代码块数量和内容是否完全匹配？
4. 幻觉检测：HTML 中是否出现 MD 不存在的数字、专有名词、额外段落？
5. 长度比：HTML 文本长度 / MD 文本长度应在 0.8 ~ 1.5 之间。

输出：
- PASS：所有检查通过
- FAIL：列出具体缺失项、幻觉项、不一致项（格式："缺失：第X章表格缺少Y列"）

严格原则：宁可不美化，不可加料/减料。"""


def _build_user_prompt(source_md: str, generated_html: str) -> str:
    """Build the user-turn prompt embedding both source and generated content."""
    return f"""请审计以下内容。
            ## 原始 Markdown

            ```markdown
            {source_md}
            ```

            ## 生成的 HTML

            ```html
            {generated_html}
            ```

            请严格遵循上述检查清单，逐项审计。首先输出 PASS 或 FAIL，
            然后按每行一个问题的格式列出所有问题（如有）。

            输出格式示例（PASS）：
            PASS
            所有检查通过。

            输出格式示例（FAIL）：
            FAIL
            缺失：Markdown 中的 "## 三、关系类型" 章节在 HTML 中未找到
            幻觉：HTML 中出现了 "聚合关系" 的额外表格，原始 MD 不存在此表
            长度比异常：HTML文本长度/MD文本长度 = 1.8，超出 0.8~1.5 范围
            代码块数量不匹配：MD 有 3 个代码块，HTML 只有 2 个"""


def _parse_llm_response(response: str) -> dict:
    """Parse the LLM text response into a structured ``dict``.

    Expected format: first non-empty line is PASS or FAIL,
    remaining lines are issue descriptions.
    """
    lines = [line.strip() for line in response.strip().splitlines() if line.strip()]

    if not lines:
        return {"result": "FAIL", "issues": ["审计响应为空，无法判断"]}

    # First meaningful line determines the verdict
    verdict_line = lines[0].upper()
    if verdict_line.startswith("PASS"):
        result = "PASS"
        issues = [l for l in lines[1:] if l.upper() != "PASS"]
        if not issues:
            issues = ["所有检查通过。"]
    elif verdict_line.startswith("FAIL"):
        result = "FAIL"
        issues = [l for l in lines[1:] if l.upper() != "FAIL"]
        if not issues:
            issues = ["审计检测到不一致，但未提供具体描述。"]
    else:
        # Verdict not clearly stated — treat as FAIL with a note
        result = "FAIL"
        issues = [f"无法从响应中识别明确判定（预期 PASS 或 FAIL 开头）：{lines[0]}"]
        issues.extend(lines[1:])

    return {"result": result, "issues": issues}


async def audit_section(source_md: str, generated_html: str, api_key: str) -> dict:
    """Audit a single section's generated HTML against its source Markdown.

    Parameters
    ----------
    source_md : str
        Original Markdown content for the section.
    generated_html : str
        HTML fragment produced by the Converter Agent for this section.
    api_key : str
        DeepSeek API key.

    Returns
    -------
    dict
        ``{"result": "PASS" | "FAIL", "issues": ["issue1", ...]}``
    """
    client = DeepSeekClient(api_key=api_key)

    user_prompt = _build_user_prompt(source_md, generated_html)
    full_prompt = f"{AUDITOR_SYSTEM_PROMPT}\n\n{user_prompt}"

    response = await client.invoke(full_prompt)

    return _parse_llm_response(response)
