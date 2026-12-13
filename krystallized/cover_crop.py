"""Frame a song jacket using the same crop controls as a background."""
from pathlib import Path

from PIL import Image

from .background import frame_media
from .crop_dialog import CropDialog


def crop_cover(parent, image: Image.Image, name="当前封面") -> Image.Image | None:
    dialog = CropDialog(parent, Path(name), "cover", ratio=1., image=image)
    try:
        if dialog.exec():
            return frame_media(image, (1024, 1024), **dialog.values)
    finally:
        dialog.deleteLater()
    return None
