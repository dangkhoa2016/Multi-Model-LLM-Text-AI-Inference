"""Reserved GGUF adapter interface. No dynamic model downloading or inference."""


def load():
    raise RuntimeError("llama.cpp GPU worker not implemented; no checkpoint will be loaded")
