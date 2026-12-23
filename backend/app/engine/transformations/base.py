"""Transformation protocol and shared output validation."""

from typing import Protocol

from PIL import Image


class ImageTransformation(Protocol):
    """A reusable operation that returns a transformed Pillow image."""

    name: str

    def apply(self, image: Image.Image) -> Image.Image: ...
