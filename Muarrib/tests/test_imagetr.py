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


def manga_page() -> bytes:
    """A white page with two framed panels (drawings inside) and a caption line below them."""
    im = Image.new("RGB", (800, 600), "white")
    d = ImageDraw.Draw(im)
    for x0 in (40, 420):
        d.rectangle((x0, 40, x0 + 340, 400), outline=(0, 0, 0), width=4)
        d.line((x0 + 20, 380, x0 + 300, 80), fill=(0, 0, 0), width=3)
    d.rectangle((100, 480, 600, 505), fill=(30, 30, 30))
    return png(im)


class Detection(unittest.TestCase):
    def test_manga_panels_are_not_text(self):
        boxes = imagetr.detect(manga_page())
        self.assertEqual(len(boxes), 1)
        self.assertGreater(boxes[0].y0, 470)  # only the caption line

    def test_model_boxes_are_snapped_to_the_ink(self):
        data = instructions()
        # rough boxes in 0..1000 coordinates, a bit too big; one over empty white
        raw = '{"boxes": [[40, 230, 800, 330], [800, 800, 950, 950], [30, 240, 790, 320]]}'
        boxes = imagetr.boxes_from_model(raw, data)
        self.assertEqual(len(boxes), 1)               # empty one dropped, duplicate merged
        b = boxes[0]
        self.assertTrue(abs(b.x0 - 30) <= 2 and abs(b.y0 - 90) <= 2 and abs(b.x1 - 501) <= 2)

    def test_reading_and_kind(self):
        self.assertEqual(imagetr.parse_reading('{"text": "セーブ", "kind": "ui"}'), ("セーブ", "ui"))
        self.assertEqual(imagetr.parse_reading('{"text": "", "kind": "speech"}'), ("", "none"))
        self.assertEqual(imagetr.parse_reading("ドン"), ("ドン", "caption"))   # no JSON: whole reply is text
        self.assertEqual(imagetr.parse_reading('{"text": "x", "kind": "weird"}')[1], "caption")
        # the model asking for the image (it didn't see it) is never taken as the text
        self.assertEqual(imagetr.parse_reading(
            "Please provide the image you are referring to so that I can extract the text for you."), ("", "none"))
        # vertical Japanese, one column per line
        self.assertEqual(imagetr.parse_reading('{"text": "一体\\nどこから\\n降りれば\\nいいのだ", "kind": "speech"}'),
                         ("一体どこから降りればいいのだ", "speech"))
        self.assertEqual(imagetr.clean_reading("「space」 or 「右 クリック」"), "「space」 or 「右クリック」")

    def test_image_goes_before_the_instruction(self):
        from unittest import mock
        sent = {}

        class R:
            def raise_for_status(self):
                pass

            def json(self):
                return {"choices": [{"message": {"content": '{"text": "x", "kind": "ui"}'}}]}

        def post(url, json=None, timeout=None):
            sent.update(json)
            return R()
        with mock.patch("requests.post", post):
            imagetr.Reader("http://x/v1", "m").read_line(png(Image.new("RGB", (60, 30), "white")))
        content = sent["messages"][0]["content"]
        self.assertEqual([c["type"] for c in content], ["image_url", "text"])

    def test_fit_inside_a_box_wraps(self):
        data = png(Image.new("RGB", (400, 300), "white"))
        lay = imagetr.analyze(data)
        place = [100, 50, 220, 250]  # narrow and tall: like a speech bubble
        out = imagetr.render(data, lay, [(imagetr.Box(100, 50, 220, 250), "هذه جملة طويلة تحتاج عدة أسطر",
                                          {"fit": True})], FONT)
        a = np.asarray(Image.open(io.BytesIO(out)).convert("L"))
        ink = a < 128
        ys, xs = np.flatnonzero(ink.any(axis=1)), np.flatnonzero(ink.any(axis=0))
        self.assertTrue(xs.min() >= place[0] - 2 and xs.max() <= place[2] + 2)   # stays inside the box
        self.assertGreater(ys.max() - ys.min(), 60)                              # on several lines


class FakeReader:
    def read_line(self, png_bytes):
        return "Controls", "caption"

    def find_boxes(self, data):
        return [imagetr.Box(300, 250, 400, 280)]


class Stages(unittest.TestCase):
    def test_detect_approve_read_approve_draw(self):
        import types
        from unittest import mock
        from muarrib import service
        from muarrib.adapters import tyrano
        from muarrib.core.cache import TranslationCache
        from test_engines import FakeTr, make_game

        class Tr(FakeTr):
            def translate_all(self, texts, *a, **k):
                out = super().translate_all(texts, *a, **k)
                out.update({t: "التحكم" for t in texts if t == "Controls"})
                return out

        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            root = d / "G"
            app = root / "resources" / "app"
            files = make_game(app)
            files["data/bgimage/help.jpg"] = instructions()
            files["data/bgimage/photo.png"] = png(Image.fromarray(
                np.random.default_rng(2).integers(0, 255, (100, 100, 3), dtype=np.uint8)))
            for n, b in files.items():
                (app / n).parent.mkdir(parents=True, exist_ok=True)
                (app / n).write_bytes(b)
            caches = []

            def cache(name, *a):
                caches.append(TranslationCache(name, d / "cache"))
                return caches[-1]
            with mock.patch.object(service, "TranslationCache", cache), \
                    mock.patch.object(service, "WORK_DIR", d / "work"), \
                    mock.patch.object(service, "SETTINGS_FILE", d / "settings.json"), \
                    mock.patch.object(service.subprocess, "Popen"), \
                    mock.patch.object(service.os, "startfile", create=True):
                s = service.Service()
                s.cfg, s.log = {}, lambda m: None
                s.progress = lambda *a: None
                s.detection = types.SimpleNamespace(engine="tyrano", extra={}, root=root)
                s._bg = lambda name, fn: fn()
                s._reader = lambda: FakeReader()
                s._translator = lambda: Tr()
                help_ = "data/bgimage/help.jpg"
                ctx = types.SimpleNamespace(translator=Tr(), mode="shape", log=lambda m: None, progress=None,
                                            should_stop=None, cache_only=True, font_file=None, work=s._work())

                # ① fast detection on every image
                s.images_detect(None, "fast")
                items = {it["name"]: it for it in s.images_list()["items"]}
                self.assertEqual(items[help_]["stage"], "boxes")
                self.assertEqual(len(items[help_]["lines"]), 3)
                self.assertNotIn("data/bgimage/photo.png", items)
                self.assertGreaterEqual(s.images_list(True)["total"], 2)
                # AI detection replaces one image's boxes
                s.images_detect([help_], "ai")
                self.assertEqual(len(s.images_list()["items"][0]["lines"]), 1)
                s.images_detect([help_], "fast")

                # ② the user removes a box, adds one and approves
                lines = items[help_]["lines"][:2] + [{"box": [400, 300, 600, 340]}]
                s.image_save(help_, lines, "boxes_ok")
                tyrano.run(root, ctx)
                self.assertEqual((app / help_).read_bytes(), files[help_])  # nothing drawn before approval

                # ③ read and translate
                s.images_read(None)
                rec = s._images_data()[help_]
                self.assertEqual(rec["stage"], "read")
                self.assertTrue(all(l["text"] == "Controls" and l["kind"] == "caption" and l["use"]
                                    for l in rec["lines"]))
                tyrano.run(root, ctx)
                self.assertEqual((app / help_).read_bytes(), files[help_])  # still waits for approval

                # ④ approve the text: now it is drawn
                self.assertEqual(s.images_stage([help_], "text_ok")["changed"], 1)
                tyrano.run(root, ctx)
                self.assertNotEqual((app / help_).read_bytes(), files[help_])

                # a line unticked (not translated) stays as it was drawn
                view = s.image_view(help_, [dict(l, use=False) for l in rec["lines"]])
                self.assertEqual(view["result"], view["original"])

                # PhotoCraft from the original: that file replaces the drawing in the game
                r = s.image_open_editor(help_, "original")
                self.assertEqual(Path(r["path"]).read_bytes(), files[help_])
                Path(r["path"]).write_bytes(b"HAND")
                tyrano.run(root, ctx)
                self.assertEqual((app / help_).read_bytes(), b"HAND")
                s.image_discard_edit(help_)
                tyrano.remove(root, lambda m: None)
                self.assertEqual((app / help_).read_bytes(), files[help_])
                for c in caches:
                    c.close()


if __name__ == "__main__":
    unittest.main()
