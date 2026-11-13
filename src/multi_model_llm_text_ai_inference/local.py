"""Local command entrypoint. Requires explicit local token in environment."""


def run() -> None:
    import uvicorn
    uvicorn.run("multi_model_llm_text_ai_inference.api:production_app", factory=True,
                host="127.0.0.1", port=8000, reload=False)
