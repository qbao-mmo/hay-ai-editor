"""Record development-set membership without embedding local paths or lyric text."""

import hashlib
import wave
from pathlib import Path

from .common import digest
from .ingest import norm


def group_id(group):
    name = norm(group)
    if not name:
        raise ValueError("Missing song group")
    return hashlib.sha256(name.encode()).hexdigest()


def pcm_id(path):
    """Hash PCM frames only, ignoring the WAV container's metadata."""
    h = hashlib.sha256()
    with wave.open(str(path)) as audio:
        h.update(
            str(
                (audio.getframerate(), audio.getnchannels(), audio.getsampwidth())
            ).encode()
        )
        while data := audio.readframes(65536):
            h.update(data)
    return h.hexdigest()


def membership(rows, root=None):
    """Include validation because it determines the selected checkpoint."""
    groups, recordings, pcm, chunks = {}, {}, {}, {}

    def register(mapping, key, split):
        if mapping.setdefault(key, split) != split:
            raise ValueError("Overlapping train and validation data")

    for row in rows:
        split = row["split"]
        if split not in {"train", "validation"}:
            raise ValueError("Unknown development split")
        register(groups, group_id(row["group"]), split)
        path = Path(row["audio"])
        if len(path.parts) > 1:
            register(recordings, path.parts[0], split)
        if row.get("mix_pcm"):
            register(pcm, row["mix_pcm"], split)
        if root is not None:
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("Expected relative chunk path")
            chunk = root / path
            if "sha256" in row and digest(chunk) != row["sha256"]:
                raise ValueError(f"Changed audio chunk: {path}")
            register(chunks, pcm_id(chunk), split)
    return {
        "groups": sorted(groups),
        "recordings": sorted(recordings),
        "mix_pcm": sorted(pcm),
        "chunks": sorted(chunks),
    }
