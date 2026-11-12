"""Never invent measurements: unavailable values remain null."""


def empty_metrics() -> dict:
    return {
        "queue_ms": None, "cold_start_ms": None, "load_ms": None,
        "prefill_ms": None, "decode_ms": None, "total_ms": None,
        "input_tokens": None, "output_tokens": None,
        "peak_gpu_memory_mib": None, "peak_cpu_memory_mib": None,
        "gpu_utilization_percent": None, "estimated_cost_usd": None,
    }
