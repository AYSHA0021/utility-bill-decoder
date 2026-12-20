"""Light, safe image clean-up before the bill goes to the vision model.

We only fix things that help reading (EXIF rotation, tiny images, washed-out
contrast) and cap the size so requests stay fast and cheap.
"""
from __future__ import annotations

import io

from PIL import Image, ImageOps

from .config import settings


class ImageError(ValueError):
    """The uploaded file is not a readable image."""


def prepare_image(raw: bytes) -> tuple[bytes, str]:
    """Return (jpeg_bytes, mime_type) ready for the LLM."""
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except Exception as exc:  # noqa: BLE001 - Pillow raises many types
        raise ImageError("This file is not a readable image. Use a PNG or JPG bill.") from exc

    img = ImageOps.exif_transpose(img)  # phone photos often carry a rotation flag
    img = img.convert("RGB")

    longest = max(img.size)
    target = settings.image_max_side
    if longest > target:
        scale = target / longest
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    elif longest < 1400:  # small screenshots: upscale so small digits stay legible
        scale = 1400 / longest
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)

    img = ImageOps.autocontrast(img, cutoff=1)

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=92)
    return out.getvalue(), "image/jpeg"
