"""Reserved adapter interface. Not safe to use until the GPU trial is approved."""


def load():
    raise RuntimeError("Strata Qwen GPU worker not implemented; no checkpoint will be loaded")
