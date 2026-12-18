"""Shared export sizes. Preview stays small; final text is rendered natively."""
RESOLUTIONS = {'1080p': (1920,1080), '2K': (2560,1440), '4K': (3840,2160)}


def dimensions(aspect_ratio='16:9', resolution='1080p'):
    if resolution == '720p':
        width,height=1280,720
    else:
        if resolution not in RESOLUTIONS:raise ValueError('Chọn chất lượng xuất 1080p, 2K hoặc 4K.')
        width,height=RESOLUTIONS[resolution]
    if aspect_ratio=='16:9':return width,height
    if aspect_ratio=='9:16':return height,width
    if aspect_ratio=='1:1':return height,height
    raise ValueError('Tỷ lệ chỉ hỗ trợ 16:9, 9:16 hoặc 1:1.')
