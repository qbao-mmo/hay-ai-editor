"""Non-destructive lyric transformations. ASR is separate from timing estimates."""
from copy import deepcopy
from .lyric_workspace import LyricsRow

def transform(project, *, offset=0.0, max_words=0, close_overlaps=False):
    result=deepcopy(project)
    changes=[]
    if offset:
        if any(r.start+offset<0 or r.end+offset>result.duration for r in result.rows):
            raise ValueError('Dịch timing sẽ vượt đầu hoặc cuối audio. Hãy giảm độ lệch.')
        for r in result.rows:
            r.start+=offset; r.end+=offset
            r.words=[(t+offset,w) for t,w in r.words]
        changes.append(f'Dịch toàn bài {offset:+.3f} giây')
    if close_overlaps:
        for a,b in zip(result.rows,result.rows[1:]):
            if a.end>b.start:
                if b.start<=a.start or any(t>=b.start for t,_ in a.words):
                    raise ValueError('Có từ đang hát trong đoạn chồng lấn. Cần chỉnh thủ công để giữ timing từng từ.')
                a.end=b.start
                changes.append('Rút đuôi câu chồng lấn')
    if max_words:
        if max_words<2:raise ValueError('Mỗi câu cần ít nhất 2 từ')
        rows=[]
        for r in result.rows:
            tokens=r.text.split()
            if len(tokens)<=max_words:
                rows.append(r);continue
            if not r.words or len(r.words)!=len(tokens) or any(w!=s for (_,w),s in zip(r.words,tokens)):
                raise ValueError('Câu dài chưa có timing từng từ tương ứng. Tạo AI Lyrics hoặc chỉnh từng từ trước khi tách.')
            for i in range(0,len(tokens),max_words):
                words=r.words[i:i+max_words]
                start=r.start if i==0 else words[0][0]
                end=r.words[i+max_words][0] if i+max_words<len(tokens) else r.end
                visual=deepcopy(r.visual);visual.emphasis=-1
                rows.append(LyricsRow(start,end,' '.join(w for _,w in words),words[:],visual))
            changes.append('Ngắt câu dài theo timing từng từ')
        result.rows=rows
    result.validate()
    return result, changes
