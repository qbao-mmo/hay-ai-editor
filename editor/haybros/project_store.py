"""Project-specific lyric storage and atomic writes; never modifies imported masters.

Stable ID is based on the resolved audio path rather than the filename alone.
This keeps same-named masters from different albums or directories isolated.
"""
from __future__ import annotations
from pathlib import Path
import hashlib
import os
import re
import shutil
import tempfile


def project_key(audio: Path) -> str:
    audio = Path(audio).expanduser().resolve()
    stem = re.sub(r'[^A-Za-z0-9_.-]+', '_', audio.stem).strip('._')[:58] or 'audio'
    # On Windows, casefold normalizes the most common case-insensitive paths.
    token = hashlib.sha256(os.path.normcase(str(audio)).encode('utf-8')).hexdigest()[:12]
    return f'{stem}-{token}'


def owned_lyric_path(root:Path,audio:Path,kind:str) -> Path:
    if kind not in ('edited.lrc','visual.json'):
        raise ValueError('Unsupported owned-file kind')
    return Path(root)/'lyrics'/f'{project_key(audio)}.{kind}'


def legacy_lyric_path(root:Path,audio:Path,kind:str) -> Path:
    if kind not in ('edited.lrc','visual.json'):
        raise ValueError('Unsupported owned-file kind')
    return Path(root)/'lyrics'/f'{Path(audio).stem}.{kind}'


def atomic_write(path:Path,content:str,encoding:str='utf-8') -> Path:
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    # Preserve one previous revision before replacing a working edit.
    if path.exists():
        previous=path.read_bytes()
        if previous==content.encode(encoding):return path
        shutil.copy2(path,path.with_suffix(path.suffix+'.bak'))
    tmp_name=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding=encoding,dir=path.parent,
                                         prefix='.hay-write-',suffix='.tmp',delete=False) as fh:
            tmp_name=fh.name
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name,path)
        return path
    finally:
        if tmp_name and os.path.exists(tmp_name):os.unlink(tmp_name)
