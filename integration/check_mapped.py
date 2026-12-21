"""Compare stored bytes, computed logits and word timing with official Whisper."""

import argparse
import gc
import resource
from pathlib import Path


def verify(name, audio, language, device):
    import torch
    import whisper

    from lyrics.mapped import cached_model
    from lyrics.metal import load

    torch.set_num_threads(2)
    x = whisper.load_audio(str(audio))
    path = cached_model(whisper, name)
    if path is None:
        raise ValueError("Need a cached checkpoint")
    with torch.no_grad():
        outputs = []
        for mapped in [False, True]:
            net = load(name, device, mapped=mapped)
            mel = whisper.log_mel_spectrogram(
                whisper.pad_or_trim(x), n_mels=net.dims.n_mels
            ).to(device)
            features = net.embed_audio(mel[None])
            tok = whisper.tokenizer.get_tokenizer(
                net.is_multilingual,
                language=language,
                task="transcribe",
                num_languages=net.num_languages,
            )
            tokens = torch.tensor([tok.sot_sequence], device=device)
            scores = net.logits(tokens, features)
            result = net.transcribe(
                x,
                language=language,
                word_timestamps=True,
                fp16=False,
                temperature=0.0,
                condition_on_previous_text=False,
            )
            words = [
                (w["word"], w["start"], w["end"])
                for s in result["segments"]
                for w in s["words"]
            ]
            stored = sum(p.element_size() * p.numel() for p in net.parameters())
            print(
                "mapped",
                mapped,
                "weights_mib",
                round(stored / 2**20, 1),
                "words",
                len(words),
                "peak_rss",
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                flush=True,
            )
            outputs.append(
                (features.cpu(), scores.cpu(), words, net.alignment_heads.to_dense())
            )
            del net, features, scores
            gc.collect()
            if device == "mps":
                torch.mps.empty_cache()
        assert outputs[0][2] and outputs[0][2] == outputs[1][2]
        for i in [0, 1, 3]:
            diff = (outputs[0][i].float() - outputs[1][i].float()).abs().max().item()
            print("max_delta", i, diff, flush=True)
            torch.testing.assert_close(
                outputs[0][i], outputs[1][i], rtol=1e-5, atol=1e-5
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path)
    parser.add_argument("--model", default="small")
    parser.add_argument("--language", default="vi")
    parser.add_argument("--device", choices=["mps"], default="mps")
    args = parser.parse_args()
    verify(args.model, args.audio, args.language, args.device)
