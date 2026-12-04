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


class Styles(unittest.TestCase):
    def test_hide_size_offset_colour(self):
        data = instructions()
        lay = imagetr.analyze(data)
        out = imagetr.render(data, lay, [(lay.boxes[0], "عنوان", {"hide": True}),
                                         (lay.boxes[1], "سطر", {"color": "#ff0000", "align": "left", "dx": 5})], FONT)
        a = np.asarray(Image.open(io.BytesIO(out)).convert("RGB")).astype(int)
        self.assertFalse((np.abs(a[15:55, 15:210] - 255).max(axis=2) > 60).any())   # hidden: erased only
        red = (a[:, :, 0] > 180) & (a[:, :, 1] < 90) & (a[:, :, 2] < 90)
        cols = np.flatnonzero(red[80:120].any(axis=0))
        self.assertTrue(len(cols) and cols.min() < 120)                              # left-aligned, red

    def test_same_height_lines_share_a_size(self):
        im = Image.new("RGB", (600, 200), "white")
        d = ImageDraw.Draw(im)
        d.rectangle((20, 20, 300, 40), fill=(0, 0, 0))
        d.rectangle((20, 80, 300, 100), fill=(0, 0, 0))
        data = png(im)
        lay = imagetr.analyze(data)
        long = "نص طويل جداً " * 8
        out = imagetr.render(data, lay, [(lay.boxes[0], "قصير"), (lay.boxes[1], long)], FONT)
        a = np.asarray(Image.open(io.BytesIO(out)).convert("L"))
        rows = lambda y0, y1: np.flatnonzero((a[y0:y1] < 128).any(axis=1))
        h1, h2 = len(rows(0, 60)), len(rows(60, 140))
        self.assertLessEqual(abs(h1 - h2), 4)  # the short line is not drawn bigger than the long one


class ReviewService(unittest.TestCase):
    def test_list_view_save_and_hand_edit(self):
        import types
        from unittest import mock
        from muarrib import service
        from muarrib.adapters import tyrano
        from muarrib.core.cache import TranslationCache
        from test_engines import make_game
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            root = d / "G"
            app = root / "resources" / "app"
            files = make_game(app)
            files["data/bgimage/help.jpg"] = instructions()
            for n, b in files.items():
                (app / n).parent.mkdir(parents=True, exist_ok=True)
                (app / n).write_bytes(b)
            caches = []

            def cache(name, *a):
                caches.append(TranslationCache(name, d / "cache"))
                return caches[-1]
            with mock.patch.object(service, "TranslationCache", cache), \
                    mock.patch.object(service, "WORK_DIR", d / "work"), \
                    mock.patch.object(service, "SETTINGS_FILE", d / "settings.json"):
                s = service.Service()
                s.cfg, s.log = {}, lambda m: None
                s.detection = types.SimpleNamespace(engine="tyrano", extra={}, root=root)
                ctx = types.SimpleNamespace(work=s._work(), log=lambda m: None, progress=None, should_stop=None)
                s._work().mkdir(parents=True)
                tyrano.read_images(root, ctx, FakeReader())
                lst = s.images_list()
                self.assertEqual(len(lst["items"]), 1)
                self.assertEqual(lst["items"][0]["missing"], 3)
                lines = lst["items"][0]["lines"]
                lines[0]["ar"] = "التحكم"                      # typed by the user: into the memory
                lines.append({"box": [400, 300, 600, 340], "text": "", "ar": "سطر مضاف"})
                lines[1]["style"] = {"hide": True}
                self.assertTrue(s.image_save("data/bgimage/help.jpg", lines)["ok"])
                cache("G").close()
                self.assertEqual(cache("G").get_many(["Controls"]), {"Controls": "التحكم"})
                saved = json.loads((s._work() / "images.json").read_text(encoding="utf-8"))["data/bgimage/help.jpg"]
                self.assertEqual(saved["lines"][3]["ar"], "سطر مضاف")
                self.assertNotIn("ar", saved["lines"][0])
                view = s.image_view("data/bgimage/help.jpg")
                self.assertTrue(view["result"].startswith("data:image/jpeg;base64,"))
                self.assertNotEqual(view["result"], view["original"])
                # a hand-finished version replaces the drawing in the game
                edited = tyrano.edit_path(s._work(), "data/bgimage/help.jpg")
                edited.parent.mkdir(parents=True)
                edited.write_bytes(b"HAND")
                from test_engines import FakeTr
                tyrano.run(root, types.SimpleNamespace(translator=FakeTr(), mode="shape", log=lambda m: None,
                                                       progress=None, should_stop=None, cache_only=True,
                                                       font_file=None, work=s._work()))
                self.assertEqual((app / "data/bgimage/help.jpg").read_bytes(), b"HAND")
                self.assertTrue(s.image_discard_edit("data/bgimage/help.jpg")["ok"])
                self.assertFalse(edited.exists())
                for c in caches:
                    c.close()


if __name__ == "__main__":
    unittest.main()
