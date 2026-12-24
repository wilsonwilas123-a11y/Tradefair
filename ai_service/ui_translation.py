"""Translate trusted app UI catalog strings through the private LM Studio endpoint."""

import json
from typing import Any

import httpx


class UITranslationError(RuntimeError):
    """The configured model did not return a valid keyed translation object."""


async def translate_ui_strings(
    *,
    base_url: str,
    model: str,
    target_locale: str,
    texts: dict[str, str],
) -> dict[str, str]:
    prompt = (
        "Translate the values in this JSON object from English into the app locale "
        f"{target_locale}. These are short TradeFair user-interface labels and messages. "
        "Keep every key unchanged. Preserve placeholders such as {{name}}, numbers, "
        "currency symbols, and product/company names exactly. Return only one valid JSON "
        "object with exactly the same keys and translated string values; do not add markdown "
        "or explanations.\n\n"
        f"{json.dumps(texts, ensure_ascii=False)}"
    )
    async with httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        timeout=httpx.Timeout(45.0, connect=3.0),
    ) as client:
        response = await client.post(
            "/chat/completions",
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
                "max_tokens": 4096,
            },
        )
    response.raise_for_status()
    try:
        content = response.json()["choices"][0]["message"]["content"]
        translated: Any = json.loads(content)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise UITranslationError("The translation model returned invalid JSON.") from exc
    if (
        not isinstance(translated, dict)
        or set(translated) != set(texts)
        or any(not isinstance(value, str) or not value.strip() for value in translated.values())
    ):
        raise UITranslationError("The translation model returned an incomplete catalog.")
    return translated
