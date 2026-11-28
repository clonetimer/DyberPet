"""R1-F2: bounded single-shot screen payload, never a URL or file path."""
import base64
import hashlib
import struct
from dataclasses import dataclass

MAX_PNG_BYTES = 1024 * 1024
MAX_SIDE = 1600
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def png_dimensions(png):
    # Actual images are produced by Qt locally. Check the byte and decoded
    # dimension bounds again at the transport boundary; do not fetch URLs.
    if (type(png) is not bytes or not 33 <= len(png) <= MAX_PNG_BYTES
            or png[:8] != PNG_SIGNATURE or png[8:16] != b"\x00\x00\x00\x0dIHDR"):
        raise ValueError("截图格式无效或超过 1 MiB")
    width, height = struct.unpack(">II", png[16:24])
    if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
        raise ValueError("截图像素尺寸超限")
    return width, height


def image_part(png):
    png_dimensions(png)
    return {"type": "image_url", "image_url": {
        "url": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}}


@dataclass(frozen=True)
class ScreenApproval:
    scope: tuple
    question: str
    png: bytes
    digest: str

    @classmethod
    def create(cls, scope, question, png):
        png_dimensions(png)
        question = question.strip()
        if not 1 <= len(question) <= 2000:
            raise ValueError("请输入 1–2000 字符的问题")
        return cls(tuple(scope), question, png, hashlib.sha256(png).hexdigest())

    def check(self, scope):
        png_dimensions(self.png)
        if (self.scope != tuple(scope) or not 1 <= len(self.question) <= 2000
                or self.digest != hashlib.sha256(self.png).hexdigest()):
            raise ValueError("截图授权已失效，请重新预览和确认")
