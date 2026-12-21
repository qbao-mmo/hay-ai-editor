"""Load a verified local Whisper archive without allocating duplicate full models."""

import os
from pathlib import Path

from .common import digest


def cached_model(whisper, name):
    """Only use the fast path for official archives with known alignment heads."""
    url = getattr(whisper, "_MODELS", {}).get(name)
    if not url or name not in getattr(whisper, "_ALIGNMENT_HEADS", {}):
        return None
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    path = cache / "whisper" / url.split("/")[-1]
    if not path.is_file():
        return None
    if digest(path) != url.split("/")[-2]:
        raise ValueError(f"Whisper checkpoint checksum mismatch: {path.name}")
    return path


def load_mapped(whisper, name, path, device):
    import torch
    from whisper.model import AudioEncoder, LayerNorm, ModelDimensions, TextDecoder

    class MappedWhisper(whisper.Whisper):
        def __init__(self, dims):
            # Initialize only parameter shapes. Sparse heads have no meta kernel.
            torch.nn.Module.__init__(self)
            self.dims = dims
            with torch.device("meta"):
                self.encoder = AudioEncoder(
                    dims.n_mels,
                    dims.n_audio_ctx,
                    dims.n_audio_state,
                    dims.n_audio_head,
                    dims.n_audio_layer,
                )
                self.decoder = TextDecoder(
                    dims.n_vocab,
                    dims.n_text_ctx,
                    dims.n_text_state,
                    dims.n_text_head,
                    dims.n_text_layer,
                )
            self.set_alignment_heads(whisper._ALIGNMENT_HEADS[name])
            # This non-persistent causal mask isn't stored in the state dict.
            self.decoder.mask = torch.full(
                (dims.n_text_ctx, dims.n_text_ctx), float("-inf")
            ).triu_(1)

    state = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
    net = MappedWhisper(ModelDimensions(**state["dims"]))
    net.load_state_dict(state["model_state_dict"], strict=True, assign=True)
    del state
    # Whisper's linear/conv layers cast to the input dtype at use time. Keep
    # encoder weights in archive precision, but normalize and decode in FP32.
    for module in net.encoder.modules():
        if isinstance(module, LayerNorm):
            module.float()
    net.encoder.to(device)
    net.decoder.to(device, dtype=torch.float32)
    return net
