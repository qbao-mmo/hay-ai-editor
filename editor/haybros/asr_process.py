"""ASR runs outside the GUI process so a native alignment crash cannot close it."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile


def transcribe_isolated(audio,output_base,*,progress=None,**options):
    from .core import subproc_args
    with tempfile.TemporaryDirectory(prefix='hay-asr-') as temp:
        folder=Path(temp);job=folder/'job.json';result_file=folder/'result.json'
        config=dict(audio=str(audio),output_base=str(output_base),options=options)
        env=os.environ.copy()
        source=str(Path(__file__).resolve().parents[1])
        env['PYTHONPATH']=source+os.pathsep+env.get('PYTHONPATH','')
        env['PYTHONIOENCODING']='utf-8'
        crashed=False
        for attempt in range(2):
            if attempt:config['options']['initial_word_timestamps']=False
            job.write_text(json.dumps(config,ensure_ascii=False),encoding='utf-8')
            result_file.unlink(missing_ok=True)
            with tempfile.TemporaryFile() as stderr:
                process=subprocess.Popen([sys.executable,'-u','-m','haybros.asr_process',str(job),str(result_file)],
                    stdout=subprocess.PIPE,stderr=stderr,text=True,encoding='utf-8',errors='replace',env=env,**subproc_args())
                for line in process.stdout:
                    try:
                        event=json.loads(line)
                        if event.get('status') and progress:progress(event['status'])
                    except ValueError:continue
                process.stdout.close();code=process.wait()
                stderr.seek(0);detail=stderr.read().decode('utf-8','replace')[-2500:]
            native_crash=code in (-6,-8,-11) or (code & 0xffffffff) in (0xc0000005,0xc0000094)
            if native_crash and not attempt:
                crashed=True
                if progress:progress('Bộ căn từng từ bị dừng. App vẫn giữ dự án; đang thử xuất lyrics theo câu…')
                continue
            if not result_file.is_file():
                raise RuntimeError(f'Bộ nhận diện dừng trước khi ghi lyrics (mã {code}). Dự án đang sửa được giữ nguyên.\n'+detail)
            result=json.loads(result_file.read_text(encoding='utf-8'))
            if not result.get('success'):raise RuntimeError(result.get('error') or detail or 'Nhận diện chưa hoàn tất.')
            paths=[Path(value) for value in result['outputs']]
            if not paths or not all(path.is_file() and path.stat().st_size for path in paths):
                raise RuntimeError('Bộ nhận diện báo xong nhưng chưa có đủ file lyrics. Kiểm tra thư mục xuất.')
            if crashed:
                info=Path(str(output_base)+'.lyrics-info.json')
                data=json.loads(info.read_text(encoding='utf-8')) if info.is_file() else {}
                data.setdefault('warnings',[]).append('Bộ căn từng từ bị dừng ở tiến trình riêng; đã xuất timing theo câu, cần nghe kiểm tra.')
                info.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
            return paths,result['count'],result.get('confidence'),result.get('language')
        raise RuntimeError('Bộ nhận diện chưa xuất được lyrics sau khi thử lại.')


def main():
    job,result=map(Path,sys.argv[1:3])
    config=json.loads(job.read_text(encoding='utf-8'))
    def report(message):print(json.dumps({'status':message},ensure_ascii=False),flush=True)
    try:
        from .lyrics import transcript_to_files
        paths,count,confidence,language=transcript_to_files(Path(config['audio']),Path(config['output_base']),
            progress=report,**config['options'])
        payload=dict(success=True,outputs=[str(path) for path in paths],count=count,confidence=confidence,language=language)
    except Exception as exc:
        payload=dict(success=False,error=f'{type(exc).__name__}: {exc}')
    result.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')


if __name__=='__main__':main()
