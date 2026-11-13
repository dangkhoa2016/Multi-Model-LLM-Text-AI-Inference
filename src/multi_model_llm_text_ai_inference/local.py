"""Local command entrypoint. Requires explicit local token in environment."""


def run() -> None:
    import uvicorn
    uvicorn.run("multi_model_llm_text_ai_inference.api:create_api", factory=True,
                host="127.0.0.1", port=8000, reload=False, workers=1,
                proxy_headers=False)
