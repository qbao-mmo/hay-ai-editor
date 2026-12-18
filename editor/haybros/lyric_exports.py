"""Publish complete UTF-8 lyric files, with staging and rollback on write errors."""
from pathlib import Path
import os
import tempfile


def new_lyric_base(folder,audio):
    import re,unicodedata,uuid
    stem=re.sub(r'[\\/:\x00]','_',unicodedata.normalize('NFC',Path(audio).stem))[:48].strip('. ') or 'audio'
    return Path(folder)/(stem+'-'+uuid.uuid4().hex[:8])


def primary_lyric_output(outputs):
    import json
    primary=Path(outputs[0]);report=primary.with_suffix('.lyrics-info.json')
    info=json.loads(report.read_text(encoding='utf-8-sig')) if report.is_file() else {}
    if not info.get('word_timestamps',True):
        return next((Path(path) for path in outputs if Path(path).suffix=='.srt'),primary)
    return primary


def write_lyric_files(payloads):
    staged=[];committed=[];previous={}
    try:
        for target,text in payloads:
            target=Path(target)
            target.parent.mkdir(parents=True,exist_ok=True)
            previous[target]=target.read_bytes() if target.exists() else None
            with tempfile.NamedTemporaryFile(dir=target.parent,prefix='.hay-lyrics-',suffix='.tmp',delete=False) as handle:
                temp=Path(handle.name);staged.append((temp,target))
                handle.write(text.encode('utf-8-sig'));handle.flush();os.fsync(handle.fileno())
            # Verify decoding before any user-facing file is replaced.
            assert temp.read_text(encoding='utf-8-sig')==text
        for temp,target in staged:
            os.replace(temp,target);committed.append(target)
        return [Path(target) for target,_ in payloads]
    except OSError as exc:
        for target in reversed(committed):
            old=previous[target]
            if old is None:target.unlink(missing_ok=True)
            else:
                with tempfile.NamedTemporaryFile(dir=target.parent,prefix='.hay-restore-',delete=False) as handle:
                    handle.write(old);restore=Path(handle.name)
                try:os.replace(restore,target)
                finally:restore.unlink(missing_ok=True)
        folders=', '.join(dict.fromkeys(str(Path(target).parent) for target,_ in payloads))
        raise RuntimeError('Không ghi được file lyrics tại '+folders+'. Chọn thư mục xuất có quyền ghi.\n'+str(exc)) from exc
    finally:
        for temp,_ in staged:temp.unlink(missing_ok=True)
