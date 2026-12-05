#!/usr/bin/env python3
"""Build both Pebble Xcursor themes from the SVGs in the repository root."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
SIZES = (18, 22, 23, 24, 30, 32, 36, 40, 48, 64, 96, 128)
FRAME_COUNT = 32
FRAME_DELAY = 30
GRAPHITE = "#303033"
PAPER = "#e8e8e6"
ET.register_namespace("", "http://www.w3.org/2000/svg")

HOTSPOTS = dict.fromkeys(
    ("default", "alias", "context-menu", "copy", "help", "no-drop", "progress"),
    (1.65, 2.5),
)
HOTSPOTS.update({
    "pointer": (10.98, 2.0),
    "up-arrow": (16, 4.0),
    "zoom-in": (13.0, 13.0),
    "zoom-out": (13.0, 13.0),
})

ALIASES = {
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


def align_to_pixels(element, size):
    scale = size / 32
    if element.get("data-pixel-grid") == "true":
        for axis, extent in (("x", "width"), ("y", "height")):
            length = float(element.get(extent)) * scale
            pixels = max(1, round(length))
            center = float(element.get(axis)) * scale + length / 2
            start = math.floor(center - pixels / 2 + 0.5)
            element.set(axis, str(start / scale))
            element.set(extent, str(pixels / scale))

    axes = element.get("data-center-stem", "")
    if axes:
        # Center the dark stem on whole pixels in its local coordinates.
        pixels = max(1, math.floor(2 * scale + 0.25))
        center = size / 2
        snapped = math.floor(center - pixels / 2 + 0.5) + pixels / 2
        shift = (snapped - center) / scale
        x = shift if "x" in axes else 0
        y = shift if "y" in axes else 0
        transform = element.get("transform", "")
        element.set("transform", f"{transform} translate({x:g} {y:g})".strip())


def prepare_svg(source, size, pure):
    root = ET.parse(source).getroot()
    for element in root.iter():
        if size <= 22 and element.get("data-hide-at-18") == "true":
            element.set("display", "none")
        if size > 22 and element.get("data-show-at-small") == "true":
            element.set("display", "none")
        small_stroke = element.get("data-small-stroke-width")
        if size < 32 and small_stroke is not None:
            element.set("stroke-width", small_stroke)
        align_to_pixels(element, size)
        if pure:
            for attribute in ("fill", "stroke"):
                color = element.get(attribute)
                if color == "#c95d4c":
                    element.set(attribute, GRAPHITE)
    return root


def set_spinner_frame(indicator, frame):
    phase = frame / FRAME_COUNT
    circumference = math.tau * float(indicator.get("r"))
    # Vary the length around the moving midpoint so both caps move forward.
    sweep = 100 + 45 * math.sin(math.tau * phase)
    angle = -45 + 360 * phase - sweep / 2
    cx, cy = indicator.get("cx"), indicator.get("cy")
    indicator.set("stroke-dasharray", f"{circumference * sweep / 360:.5f} {circumference:.5f}")
    indicator.set("transform", f"rotate({angle:.5f} {cx} {cy})")


def build_cursor(source, destination, pure):
    with TemporaryDirectory(prefix=".pebble-", dir=destination.parent) as directory:
        temp = Path(directory)
        config = []
        for size in SIZES:
            root = prepare_svg(source, size, pure)
            indicator = root.find(".//*[@id='indicator']")
            frame_count = FRAME_COUNT if indicator is not None else 1
            outline = None
            if pure and indicator is not None:
                spinner = next(parent for parent in root.iter() if indicator in parent)
                outline = deepcopy(indicator)
                del outline.attrib["id"]
                outline.set("stroke", PAPER)
                spinner.insert(list(spinner).index(indicator), outline)
                indicator.set("stroke", GRAPHITE)
                indicator.set("stroke-width", str(float(outline.get("stroke-width")) * 0.6))
            hot = HOTSPOTS.get(source.stem, (16, 16))
            x, y = (size // 2 if coord == 16 else round(coord * size / 32) for coord in hot)
            for frame in range(frame_count):
                if indicator is not None:
                    set_spinner_frame(indicator, frame)
                if outline is not None:
                    set_spinner_frame(outline, frame)
                png = f"{size}-{frame}.png"
                subprocess.run(
                    ["rsvg-convert", "-w", str(size), "-h", str(size), "-o", png],
                    input=ET.tostring(root),
                    cwd=temp,
                    check=True,
                )
                delay = f" {FRAME_DELAY}" if indicator is not None else ""
                config.append(f"{size} {x} {y} {png}{delay}\n")

        (temp / "cursor.conf").write_text("".join(config))
        subprocess.run(
            ["xcursorgen", "cursor.conf", "cursor"],
            cwd=temp,
            check=True,
        )
        (temp / "cursor").replace(destination / source.stem)


def build_theme(output, directory, title, pure):
    theme = output / directory
    cursors = theme / "cursors"
    cursors.mkdir(parents=True, exist_ok=True)
    sources = sorted(ROOT.glob("*.svg"))

    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(lambda source: build_cursor(source, cursors, pure), sources))

    for alias, target in ALIASES.items():
        link = cursors / alias
        try:
            link.symlink_to(target)
        except FileExistsError:
            if not link.is_symlink() or link.readlink() != Path(target):
                raise
    (theme / "index.theme").write_text(f"[Icon Theme]\nName={title}\n")
    print(theme)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT, help="Parent directory for both themes")
    output = parser.parse_args().output.resolve()
    build_theme(output, "muku_cursors", "Muku Pebble", pure=False)
    build_theme(output, "muku_pebble_pure", "Muku Pebble Pure", pure=True)


if __name__ == "__main__":
    main()
