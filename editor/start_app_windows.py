"""Windows GUI entrypoint with a durable crash log for Pythonw launcher."""
from __future__ import annotations
import os
import sys
import traceback
from pathlib import Path

support=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'HAY AI Editor v3.21'
support.mkdir(parents=True,exist_ok=True)
log=support/'app.log'
try:
    from haybros.auto_video_ui import main
    main()
except BaseException:
    with log.open('a',encoding='utf-8') as f:
        f.write('\n--- HAY AI Editor v3.21 crash ---\n')
        traceback.print_exc(file=f)
    raise
