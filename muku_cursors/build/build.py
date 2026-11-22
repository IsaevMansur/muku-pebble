#!/usr/bin/env python3
"""Build Xcursor files directly from the accompanying SVGs (ImageMagick + Pillow)."""
from pathlib import Path
import io, math, struct, subprocess, xml.etree.ElementTree as ET
from PIL import Image

root=Path(__file__).resolve().parents[1]
scalable=root/'scalable'; cursors=root/'cursors'
sizes=(18,22,23,24,30,32,36,40,48,64,96,128)
animation_frames = 32
animation_delay_ms = 30
ns='{http://www.w3.org/2000/svg}'
arrow={'default','alias','context-menu','copy','help','no-drop','progress'}
hotspots={name:(1.65,2.5) for name in arrow}
# Hotspots in canvas coordinates after scaling the SVG silhouettes.
hotspots.update({'pointer':(11.93,1.65),'up-arrow':(16,3.1),'zoom-in':(13.54,13.54),'zoom-out':(13.54,13.54)})

def snap_edge(center, pixels):
    return math.floor(center - pixels / 2 + 0.5)

def snap_line(line, size):
    # Align the core while preserving the outline width and antialiased caps.
    scale = size / 32
    outline = float(line.get('data-outline-width', '0'))
    core = float(line.get('stroke-width')) - 2 * outline
    pixels = max(1, round(core * scale))
    for axis in ('x', 'y'):
        start, end = f'{axis}1', f'{axis}2'
        if line.get(start) == line.get(end):
            center = float(line.get(start)) * scale
            snapped = snap_edge(center, pixels) + pixels / 2
            line.set(start, str(snapped / scale))
            line.set(end, str(snapped / scale))
    width = pixels + 2 * outline * scale
    line.set('stroke-width', str(width / scale))

def snap_rect(rect, size):
    scale = size / 32
    for axis, extent in (('x', 'width'), ('y', 'height')):
        length = float(rect.get(extent)) * scale
        pixels = max(1, round(length))
        center = float(rect.get(axis)) * scale + length / 2
        rect.set(axis, str(snap_edge(center, pixels) / scale))
        rect.set(extent, str(pixels / scale))

def center_stem(path, axes, size):
    # Shift the whole silhouette so a narrow stem covers a center pixel.
    # Apply the shift in local coordinates before any SVG rotation.
    scale = size / 32
    pixels = max(1, math.floor(2 * scale))
    center = size / 2
    shift = (snap_edge(center, pixels) + pixels / 2 - center) / scale
    if shift:
        transform = path.get('transform', '')
        x = shift if 'x' in axes else 0
        y = shift if 'y' in axes else 0
        path.set('transform', f'{transform} translate({x:g} {y:g})'.strip())

def contrast_table(low, high, strength):
    midpoint = (low + high) / 2
    return [
        max(low, min(high, round(midpoint + (value - midpoint) * strength)))
        for value in range(256)
    ]

# Steepen transitions in the smallest raster while preserving the SVG palette.
small_cursor_levels = (
    contrast_table(0x30, 0xe8, 1.65) * 2
    + contrast_table(0x33, 0xe6, 1.65)
    + contrast_table(0, 255, 1.5)
)

def render(svg, size, smooth=False):
    tree=ET.fromstring(svg)
    render_size = size * 3 if smooth else size
    tree.set('width',str(render_size)); tree.set('height',str(render_size))
    for element in tree.iter():
        if element.get('data-pixel-grid') in ('true', str(size)):
            if element.tag == ns+'line':
                snap_line(element, size)
            elif element.tag == ns+'rect':
                snap_rect(element, size)
        axes = element.get('data-center-stem')
        if axes:
            center_stem(element, axes, size)
        if size < 32:
            small_stroke = element.get('data-small-stroke-width')
            if small_stroke is not None:
                element.set('stroke-width', small_stroke)
            if size == 18 and element.get('data-hide-at-18') == 'true':
                element.set('display', 'none')
    data=ET.tostring(tree,encoding='utf-8')
    p=subprocess.run(['magick','-background','none','svg:-','png32:-'],input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
    im=Image.open(io.BytesIO(p.stdout)).convert('RGBA')
    if smooth:
        im = im.resize((size, size), Image.Resampling.LANCZOS)
    min_alpha, max_alpha = im.getchannel('A').getextrema()
    # At small sizes, thin antialiased strokes may lack a fully opaque pixel.
    if im.size != (size, size) or min_alpha != 0 or max_alpha < 240:
        raise ValueError(f'Expected a {size} px cursor with transparent and near-opaque pixels')
    if size == 18 and not smooth:
        return im.point(small_cursor_levels)
    return im

def image_chunk(im, size, hot, delay):
    # A centered hotspot belongs to the middle pixel on odd-sized canvases.
    x, y = (
        size // 2 if coord == 16 else min(size - 1, max(0, round(coord * size / 32)))
        for coord in hot
    )
    raw=bytearray()
    for r,g,b,a in im.getdata():
        raw.extend(((b*a+127)//255,(g*a+127)//255,(r*a+127)//255,a))
    return struct.pack('<9I',36,0xfffd0002,size,1,size,size,x,y,delay)+raw

def build(name, frames):
    chunks=[]; hot=hotspots.get(name,(16,16))
    delay = animation_delay_ms if len(frames) > 1 else 0
    for size in sizes:
        for frame in frames:
            chunks.append((size,image_chunk(render(frame,size, smooth=name in ('wait', 'progress')),size,hot,delay)))
    offset=16+12*len(chunks)
    toc=[]
    for size,chunk in chunks:
        toc.append(struct.pack('<3I',0xfffd0002,size,offset)); offset+=len(chunk)
    (cursors/name).write_bytes(struct.pack('<4I',0x72756358,16,0x10000,len(chunks))+b''.join(toc)+b''.join(c for _,c in chunks))

for path in sorted(scalable.glob('*.svg')):
    name=path.stem
    if name in ('wait','progress'):
        frames=[]; out=scalable/name; out.mkdir(exist_ok=True)
        for n in range(animation_frames):
            svg=ET.parse(path); indicator=next(e for e in svg.iter() if e.get('id')=='indicator')
            cx,cy=(16,16) if name=='wait' else (24,23)
            angle = n * 360 / animation_frames
            indicator.set('transform',f'rotate({angle:g} {cx} {cy})')
            data=ET.tostring(svg.getroot(),encoding='utf-8',xml_declaration=True)
            (out/f'{n:02}.svg').write_bytes(data); frames.append(data)
    else: frames=[path.read_bytes()]
    build(name,frames)
    print(name,flush=True)

aliases={
 'arrow':'default','left_ptr':'default','top_left_arrow':'default','X_cursor':'default',
 'hand1':'grab','hand2':'pointer','pointing_hand':'pointer','openhand':'grab','closedhand':'grabbing',
 'cross':'crosshair','cross_reverse':'crosshair','diamond_cross':'crosshair','tcross':'crosshair','plus':'cell',
 'xterm':'text','ibeam':'text','watch':'wait','left_ptr_watch':'progress','half-busy':'progress','question_arrow':'help','left_ptr_help':'help',
 'all-resize':'all-scroll','fleur':'all-scroll','move':'all-scroll','dnd-move':'all-scroll',
 'dnd-copy':'copy','dnd-link':'alias','dnd-ask':'context-menu','dnd-no-drop':'no-drop','dnd-none':'no-drop',
 'forbidden':'not-allowed','crossed_circle':'not-allowed','circle':'not-allowed','link':'alias',
 'n-resize':'ns-resize','s-resize':'ns-resize','top_side':'ns-resize','bottom_side':'ns-resize','sb_v_double_arrow':'ns-resize','size_ver':'ns-resize','v_double_arrow':'ns-resize',
 'e-resize':'ew-resize','w-resize':'ew-resize','left_side':'ew-resize','right_side':'ew-resize','sb_h_double_arrow':'ew-resize','size_hor':'ew-resize','h_double_arrow':'ew-resize',
 'nw-resize':'nwse-resize','se-resize':'nwse-resize','top_left_corner':'nwse-resize','bottom_right_corner':'nwse-resize','bd_double_arrow':'nwse-resize','size_fdiag':'nwse-resize',
 'ne-resize':'nesw-resize','sw-resize':'nesw-resize','top_right_corner':'nesw-resize','bottom_left_corner':'nesw-resize','fd_double_arrow':'nesw-resize','size_bdiag':'nesw-resize',
 '00000000000000020006000e7e9ffc3f':'progress','08e8e1c95fe2fc01f976f1e063a24ccd':'progress','3ecb610c1bf2410f44200f48c40d3599':'progress',
 '1081e37283d90000800003c07f3ef6bf':'copy','6407b0e94181790501fd1e167b474872':'copy','b66166c04f8c3109214a4fbd64a50fc8':'copy',
 '3085a0e285430894940527032f8b26df':'alias','640fb0e74195791501fd1ed57b41487f':'alias','a2a266d0498c3104214a47bd64ab0fc8':'alias',
 '5c6cd98b3f3ebcb1f9c7f1c204630408':'help','d9ce0ab605698f320427677b458ad60b':'help',
 '9d800788f1b08800ae810202380a0822':'pointer','e29285e634086352946a0e7090d73106':'pointer',
 '03b6e0fcb3499374a867c041f52298f0':'not-allowed','00008160000006810000408080010102':'ns-resize',
 '4498f0e0c1937ffe01fd06f973665830':'all-scroll','9081237383d90e509aa00f00170e968f':'all-scroll','fcf21c00b30f7e3f83fe0dfd12e71cff':'all-scroll'}
for alias,target in aliases.items():
    link=cursors/alias
    if link.is_symlink(): link.unlink()
    link.symlink_to(target)
