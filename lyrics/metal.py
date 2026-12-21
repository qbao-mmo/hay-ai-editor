"""Keep Whisper's sparse alignment metadata and float64 DTW on CPU."""


def mapped_enabled(name, device):
    from .common import C

    return device == "mps" and name in C.get("metal", {}).get("mapped_models", [])


def load(name, device, *, mapped=None):
    import whisper

    if device != "mps":
        return whisper.load_model(name, device=device)
    from whisper import timing

    from .mapped import cached_model, load_mapped

    if mapped is None:
        mapped = mapped_enabled(name, device)
    checkpoint = cached_model(whisper, name) if mapped else None
    if checkpoint is not None:
        net = load_mapped(whisper, name, checkpoint, device)
    else:
        net = whisper.load_model(name, device="cpu")
        net.encoder.to(device)
        net.decoder.to(device)
    if not getattr(timing.dtw, "_cpu_for_mps", False):
        original = timing.dtw

        def dtw(matrix):
            return original(matrix.cpu() if matrix.device.type == "mps" else matrix)

        dtw._cpu_for_mps = True
        timing.dtw = dtw
    return net
