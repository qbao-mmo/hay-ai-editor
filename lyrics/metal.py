"""Keep Whisper's sparse alignment metadata and float64 DTW on CPU."""


def load(name, device):
    import whisper

    if device != "mps":
        return whisper.load_model(name, device=device)
    from whisper import timing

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
