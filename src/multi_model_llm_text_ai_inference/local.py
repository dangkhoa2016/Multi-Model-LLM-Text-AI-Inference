"""Local command entrypoint. Requires explicit local token in environment."""


def run() -> None:
    import uvicorn
    from .autoscaling import positive_int
    uvicorn.run("multi_model_llm_text_ai_inference.api:create_api", factory=True,
                host="127.0.0.1", port=positive_int("LOCAL", "PORT", 8000, 65535), reload=False, workers=1,
                proxy_headers=False)
