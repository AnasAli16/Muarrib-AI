"""Text drawn in images: finding the lines, redrawing them in Arabic, and the Tyrano flow."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muarrib.core import imagetr  # noqa: E402

FONT = Path(__file__).resolve().parents[1] / "fonts" / "Changa_Bold.ttf"


def png(im: Image.Image, fmt="PNG") -> bytes:
    out = io.BytesIO()
    im.save(out, fmt)
    return out.getvalue()


def instructions() -> bytes:
    """A white screen with a title and two lines of "text" (dark bars) on the left."""
    im = Image.new("RGB", (640, 360), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((20, 20, 200, 50), fill=(80, 80, 80))
    d.rectangle((30, 90, 500, 110), fill=(80, 80, 80))
    d.rectangle((30, 140, 420, 160), fill=(80, 80, 80))
    return png(im, "JPEG")


def button() -> bytes:
    """A transparent PNG whose white "text" touches the edges (like NEW GAME)."""
    im = Image.new("RGBA", (200, 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for x in range(0, 200, 25):  # thin strokes, like letters
        d.rectangle((x, 0, x + 5, 39), fill=(255, 255, 255, 255))
    return png(im)


class Analyze(unittest.TestCase):
    def test_plain_screen_lines(self):
        lay = imagetr.analyze(instructions())
        self.assertTrue(lay.plain)
        self.assertFalse(lay.transparent)
        self.assertEqual(len(lay.boxes), 3)
        b = lay.boxes[1]
        self.assertTrue(abs(b.x0 - 30) <= 2 and abs(b.x1 - 501) <= 2 and abs(b.y0 - 90) <= 2)

    def test_transparent_button(self):
        lay = imagetr.analyze(button())
        self.assertTrue(lay.plain and lay.transparent)
        self.assertEqual(len(lay.boxes), 1)

    def test_photo_is_skipped(self):
        rng = np.random.default_rng(1)
        noise = Image.fromarray(rng.integers(0, 255, (200, 300, 3), dtype=np.uint8))
        lay = imagetr.analyze(png(noise))
        self.assertFalse(lay.plain)
        self.assertEqual(lay.boxes, [])

    def test_blank_has_no_text(self):
        lay = imagetr.analyze(png(Image.new("RGB", (300, 200), "white")))
        self.assertEqual(lay.boxes, [])
        self.assertEqual(lay.reason, "no text")

    def test_crop_is_readable_size(self):
        lay = imagetr.analyze(button())
        im = Image.open(io.BytesIO(imagetr.crop(button(), lay.boxes[0])))
        self.assertGreaterEqual(im.height, 48)
        self.assertEqual(im.mode, "RGB")  # transparent text put on a contrasting background


class Render(unittest.TestCase):
    def test_redraw_mirrors_to_the_right(self):
        data = instructions()
        lay = imagetr.analyze(data)
        out = imagetr.render(data, lay, [(lay.boxes[1], "اختبار الرسم")], FONT)
        a = np.asarray(Image.open(io.BytesIO(out)).convert("RGB")).astype(int)
        ink = np.abs(a - 255).max(axis=2) > 60
        self.assertFalse(ink[92:108, 30:300].any())          # the old line's left part is erased
        cols = np.flatnonzero(ink[85:115].any(axis=0))
        self.assertGreater(cols.max(), 640 - 30 - 10)         # Arabic ends at the mirrored margin
        self.assertTrue(ink[20:50, 20:200].any())             # lines not translated stay
        self.assertEqual(Image.open(io.BytesIO(out)).format, "JPEG")

    def test_transparent_stays_transparent(self):
        data = button()
        lay = imagetr.analyze(data)
        out = Image.open(io.BytesIO(imagetr.render(data, lay, [(lay.boxes[0], "لعبة جديدة")], FONT)))
        self.assertEqual(out.mode, "RGBA")
        a = np.asarray(out)
        self.assertGreater((a[:, :, 3] == 0).mean(), 0.3)    # background still see-through
        self.assertGreater((a[:, :, 3] > 200).sum(), 50)     # and the Arabic drawn

    def test_clean_reading(self):
        self.assertEqual(imagetr.clean_reading("NONE"), "")
        self.assertEqual(imagetr.clean_reading('"NEW GAME"'), "NEW GAME")
        self.assertEqual(imagetr.clean_reading("<think>x</think>\n 操作について "), "操作について")


class FakeReader:
    def read(self, png_bytes):
        return "Controls"


class TyranoImages(unittest.TestCase):
    def test_read_translate_draw_restore(self):
        from muarrib.adapters import engines, tyrano
        from test_engines import FakeTr, make_game
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "Game"
            app = root / "resources" / "app"
            files = make_game(app)
            files["data/bgimage/help.jpg"] = instructions()
            files["data/bgimage/photo.png"] = png(Image.fromarray(
                np.random.default_rng(2).integers(0, 255, (100, 100, 3), dtype=np.uint8)))
            for n, b in files.items():
                (app / n).parent.mkdir(parents=True, exist_ok=True)
                (app / n).write_bytes(b)
            work = Path(d) / "work"
            work.mkdir()

            class Tr(FakeTr):
                def translate_all(self, texts, *a, **k):
                    out = super().translate_all(texts, *a, **k)
                    out.update({t: "التحكم" for t in texts if t == "Controls"})
                    return out

            ctx = engines.Ctx(Tr(), tyrano.MODE, lambda m: None, work=work)
            data = tyrano.read_images(root, ctx, FakeReader())
            self.assertEqual(len(data["data/bgimage/help.jpg"]["lines"]), 3)
            self.assertEqual(data["data/bgimage/photo.png"]["lines"], [])
            self.assertTrue(json.loads((work / tyrano.IMAGES_FILE).read_text(encoding="utf-8")))
            tyrano.run(root, ctx)
            self.assertNotEqual((app / "data/bgimage/help.jpg").read_bytes(), files["data/bgimage/help.jpg"])
            self.assertEqual((app / "data/bgimage/photo.png").read_bytes(), files["data/bgimage/photo.png"])
            # reading again skips images already read (no model calls)
            class Boom:
                def read(self, png_bytes):
                    raise AssertionError("read again")
            tyrano.read_images(root, ctx, Boom())
            tyrano.remove(root, lambda m: None)
            self.assertEqual((app / "data/bgimage/help.jpg").read_bytes(), files["data/bgimage/help.jpg"])


if __name__ == "__main__":
    unittest.main()
