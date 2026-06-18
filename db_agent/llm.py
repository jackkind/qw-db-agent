from __future__ import annotations

import json
from dataclasses import dataclass

from openai import OpenAI

from db_agent.config import LlmConfig
from db_agent.prompts import SQL_SYSTEM_PROMPT


@dataclass(frozen=True)
class SqlGenerationResult:
    thought: str
    sql: str


class SqlGenerator:
    def __init__(self, config: LlmConfig) -> None:
        self.client = OpenAI(api_key=config.api_key, base_url=config.base_url)
        self.model = config.model

    def generate_sql(
        self, db_type: str, question: str, schema_context: str, max_rows: int
    ) -> SqlGenerationResult:
        response = self.client.chat.completions.create(
            model=self.model,
            temperature=0,
            messages=[
                {"role": "system", "content": SQL_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"数据库类型：{db_type}\n"
                        f"数据库结构：\n{schema_context}\n\n"
                        f"最大返回行数：{max_rows}\n"
                        f"用户问题：{question}\n\n"
                        "返回 JSON，不要使用 Markdown 代码块。格式："
                        '{"thought":"一句话说明查询思路","sql":"一条 SQL"}'
                    ),
                },
            ],
        )
        content = response.choices[0].message.content or ""
        return _parse_generation_result(content)

    def generate_oracle_sql(
        self, question: str, schema_context: str, max_rows: int
    ) -> SqlGenerationResult:
        return self.generate_sql("oracle", question, schema_context, max_rows)


def _parse_generation_result(text: str) -> SqlGenerationResult:
    stripped = _strip_code_fence(text)
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError:
        return SqlGenerationResult(thought="模型未返回结构化思路，直接使用返回内容作为 SQL。", sql=stripped)

    thought = str(payload.get("thought") or "根据问题和表结构生成只读查询。").strip()
    sql = str(payload.get("sql") or "").strip()
    return SqlGenerationResult(thought=thought, sql=_strip_code_fence(sql))


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    return stripped.rstrip(";")
