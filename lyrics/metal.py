"""Keep Whisper's sparse alignment metadata and float64 DTW on CPU."""


def mapped_enabled(name, device):
    from .common import C

    return device == "mps" and name in C.get("metal", {}).get("mapped_models", [])


def load_tags(c):
    """Loader markers stored in stage signatures (empty on the default path)."""
    from .ct2 import tags

    return ["mapped"] if mapped_enabled(c["model"], c["device"]) else tags(c)


def lean_cpu_enabled(device):
    from .common import C

    return device == "cpu" and bool(C.get("lean_cpu", False))


def load_lean_cpu(whisper, name):
    """Load an official checkpoint on CPU with a small committed-memory peak.

    The official files store FP16 weights. Whisper's Linear and Conv1d cast their
    weight to the activation dtype on every call, so the encoder can stay as
    memory-mapped FP16 tensors and produce the same numbers as the standard
    loader, which upcasts those same FP16 values. The decoder runs once per
    token, so it is upcast to FP32 once to avoid repeating that cast.
    """
    import os

    import torch

    root = os.path.join(
        os.getenv("XDG_CACHE_HOME", os.path.join(os.path.expanduser("~"), ".cache")),
        "whisper",
    )
    path = whisper._download(whisper._MODELS[name], root, False)
    ckpt = torch.load(path, map_location="cpu", mmap=True, weights_only=True)
    dims = whisper.model.ModelDimensions(**ckpt["dims"])
    # Mirror Whisper.__init__ but allocate no weights; its sparse buffer has no
    # meta kernel, so set_alignment_heads below creates it on CPU instead.
    net = whisper.model.Whisper.__new__(whisper.model.Whisper)
    torch.nn.Module.__init__(net)
    net.dims = dims
    with torch.device("meta"):
        net.encoder = whisper.model.AudioEncoder(
            dims.n_mels, dims.n_audio_ctx, dims.n_audio_state,
            dims.n_audio_head, dims.n_audio_layer,
        )
        net.decoder = whisper.model.TextDecoder(
            dims.n_vocab, dims.n_text_ctx, dims.n_text_state,
            dims.n_text_head, dims.n_text_layer,
        )
    net.load_state_dict(ckpt["model_state_dict"], assign=True)
    del ckpt
    keep = (whisper.model.Linear, whisper.model.Conv1d)
    for module in net.encoder.modules():
        for key, value in list(module._parameters.items()):
            if value is not None and not isinstance(module, keep):
                module._parameters[key] = torch.nn.Parameter(
                    value.float(), requires_grad=False
                )
    net.decoder.float()
    # Match the standard loader, which copies the stored values into FP32.
    net.encoder.register_buffer(
        "positional_embedding", net.encoder.positional_embedding.float()
    )
    # The non-persistent mask was created on the meta device.
    mask = torch.empty(net.dims.n_text_ctx, net.dims.n_text_ctx).fill_(-float("inf"))
    net.decoder.register_buffer("mask", mask.triu_(1), persistent=False)
    net.set_alignment_heads(whisper._ALIGNMENT_HEADS[name])
    for p in net.parameters():
        p.requires_grad_(False)
    return net.eval()


def load(name, device, *, mapped=None, lean=True):
    import whisper

    # Adapters attach trainable layers, so they keep the standard loader.
    if lean and lean_cpu_enabled(device) and name in whisper._MODELS:
        return load_lean_cpu(whisper, name)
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
