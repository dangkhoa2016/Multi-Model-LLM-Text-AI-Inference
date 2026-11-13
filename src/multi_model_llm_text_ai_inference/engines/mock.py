"""Safe synthetic worker: neither interprets prompts nor fabricates financial output."""
from __future__ import annotations

from ..telemetry import empty_metrics


def evaluate_mock(model_id: str) -> tuple[dict, dict]:
    return (
        {
            "type": "mock",
            "synthetic": True,
            "message": "CPU mock only. No language model executed and no financial data was analyzed.",
            "model_id": model_id,
        },
        empty_metrics(),
    )
