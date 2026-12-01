"""Rasterize the labels shared by both MuJoCo render-loop adapters."""

from functools import lru_cache

import numpy as np


@lru_cache(maxsize=2)
def _font(size):
    from PIL import ImageFont

    return ImageFont.load_default(size=size)


@lru_cache(maxsize=128)
def label_image(text, color, subtitle=None):
    from PIL import Image, ImageDraw

    draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    title_color = tuple(int(round(channel * 255)) for channel in color)
    lines = [(text, _font(20), title_color)]
    if subtitle is not None:
        lines.append((subtitle, _font(16), (214, 214, 214)))
    bounds = [
        draw.multiline_textbbox((0, 0), line, font=font, spacing=2, align="center")
        for line, font, _ in lines
    ]
    width = max(box[2] - box[0] for box in bounds) + 8
    height = sum(box[3] - box[1] for box in bounds) + 8 + 2 * (len(lines) - 1)
    image = Image.new("RGB", (width, height), (17, 21, 28))
    draw = ImageDraw.Draw(image)
    top = 4
    for (line, font, fill), box in zip(lines, bounds):
        left = (width - (box[2] - box[0])) // 2
        draw.multiline_text((left - box[0], top - box[1]), line,
                            font=font, fill=fill, spacing=2, align="center")
        top += box[3] - box[1] + 2
    return np.asarray(image)
