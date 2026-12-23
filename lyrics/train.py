"""Decoder LoRA for native Whisper. Save only deltas, optimizer and validation history."""

import torch
import whisper
from torch import nn

from .common import C, Path, digest, json, save
from .ingest import norm
from .provenance import membership
from .sync import evaluate


class Delta(nn.Module):
    def __init__(self, layer, rank):
        super().__init__()
        self.base = layer
        self.down = nn.Linear(layer.in_features, rank, bias=False)
        self.up = nn.Linear(rank, layer.out_features, bias=False)
        nn.init.zeros_(self.up.weight)

    def forward(self, x):
        return self.base(x) + self.up(self.down(x.float())).to(x.dtype)


def attach(model, rank):
    model.requires_grad_(False)
    for block in model.decoder.blocks:
        for att in (block.attn, block.cross_attn):
            for name in ("query", "value"):
                setattr(att, name, Delta(getattr(att, name), rank).to(model.device))
    return {k: v for k, v in model.named_parameters() if v.requires_grad}


def restore(model, path, name):
    state = torch.load(path, map_location="cpu", weights_only=True)
    if state["model"] != name:
        raise ValueError("Adapter backbone mismatch")
    params = attach(model, state["rank"])
    if params.keys() != state["weights"].keys():
        raise ValueError("Adapter layers mismatch")
    with torch.no_grad():
        for k, v in params.items():
            v.copy_(state["weights"][k])
    model.eval()


def train(c):
    t = c["train"]
    root = Path(c["output"]).expanduser()
    manifest = root / "manifest.jsonl"
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    train = [r for r in rows if r["split"] == "train"]
    val = [r for r in rows if r["split"] == "validation"]
    if not train or not val:
        raise ValueError("Need reviewed songs in both splits")
    if {r["group"] for r in train} & {r["group"] for r in val}:
        raise ValueError("Group leakage")
    development = membership(rows, root)
    from .metal import load

    torch.manual_seed(t.get("seed", 42))
    torch.set_num_threads(c["threads"])
    m = load(c["model"], t["device"], lean=False)
    params = attach(m, t["rank"])
    opt = torch.optim.AdamW(params.values(), lr=t["lr"])
    checkpoint = root / "last.pt"
    history = []
    best = float("inf")
    stale = 0
    key = [digest(manifest), c["model"], t, development]
    if checkpoint.exists():
        state = torch.load(checkpoint, map_location="cpu", weights_only=True)
        if key != state["key"]:
            raise ValueError("New dataset/config requires separate output folder")
        m.load_state_dict(state["weights"], strict=False)
        opt.load_state_dict(state["optimizer"])
        history, best, stale = state["history"], state["best"], state["stale"]

    # The encoder is frozen. Cache bounded features on host RAM for repeat epochs.
    from functools import lru_cache

    @lru_cache(maxsize=t.get("cache_chunks", 96))
    def features(path):
        x = whisper.load_audio(str(root / path))
        mel = whisper.log_mel_spectrogram(
            whisper.pad_or_trim(x), n_mels=m.dims.n_mels
        ).to(m.device)

        with torch.no_grad():
            return m.encoder(mel[None])[0].cpu()

    def sequence(r):
        tok = whisper.tokenizer.get_tokenizer(
            m.is_multilingual,
            language=r["language"],
            task="transcribe",
            num_languages=m.num_languages,
        )
        prefix = [*tok.sot_sequence, tok.no_timestamps]
        ids = prefix + tok.encode(" " + r["text"]) + [tok.eot]
        if len(ids) > m.dims.n_text_ctx:
            raise ValueError("Split long label")
        return torch.tensor(ids[:-1]), torch.tensor(
            [-100] * (len(prefix) - 1) + ids[len(prefix) :]
        )

    for epoch in range(len(history), t["epochs"]):
        if stale >= t["patience"]:
            break
        m.train()
        opt.zero_grad()
        order = torch.randperm(
            len(train), generator=torch.Generator().manual_seed(epoch)
        )
        batches = [order[i : i + t["batch"]] for i in range(0, len(train), t["batch"])]
        for i, idx in enumerate(batches):
            batch = [train[j] for j in idx]
            xs, ys = zip(*(sequence(r) for r in batch))
            pad = nn.utils.rnn.pad_sequence
            encoded = torch.stack([features(r["audio"]) for r in batch]).to(m.device)
            logits = m.decoder(pad(xs, batch_first=True).to(m.device), encoded)
            loss = nn.functional.cross_entropy(
                logits.transpose(1, 2),
                pad(ys, batch_first=True, padding_value=-100).to(m.device),
            )
            n = t["accumulate"]
            if not torch.isfinite(loss):
                raise ValueError("Non-finite LoRA loss")
            (loss / min(n, len(batches) - i // n * n)).backward()
            if (i + 1) % n == 0 or i == len(batches) - 1:
                nn.utils.clip_grad_norm_(params.values(), 1.0)
                opt.step()
                opt.zero_grad()
        m.eval()
        scores = []
        with torch.no_grad():
            for r in val:
                options = whisper.DecodingOptions(
                    language=r["language"], without_timestamps=True, fp16=False
                )
                pred = whisper.decode(
                    m, features(r["audio"]).to(m.device), options
                ).text
                scores.append(
                    evaluate(
                        [{"text": r["text"], "start": None}],
                        [{"text": norm(pred)}],
                        c["tolerance"],
                    )
                )
        metrics = {k: sum(s[k] for s in scores) / len(scores) for k in ("wer", "cer")}
        history.append(metrics)
        print(epoch, metrics, flush=True)
        improved = metrics["wer"] < best
        stale = 0 if improved else stale + 1
        best = min(best, metrics["wer"])
        state = {
            "development": development,
            "model": c["model"],
            "rank": t["rank"],
            "weights": {k: v.detach().cpu() for k, v in params.items()},
        }
        for filename in ["best.pt", "last.pt"] if improved else ["last.pt"]:
            if filename == "last.pt":
                state.update(
                    key=key,
                    history=history,
                    best=best,
                    stale=stale,
                    optimizer=opt.state_dict(),
                )
            torch.save(state, root / "checkpoint.tmp")
            (root / "checkpoint.tmp").replace(root / filename)
        save(root / "history.json", history)


if __name__ == "__main__":
    train(C)
