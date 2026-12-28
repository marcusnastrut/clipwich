"""Checks that need no video, graphics card or internet. Run in the Clipwich folder: python -m unittest discover tests"""
import threading, unittest
from unittest import mock
import core, downloads, engine, polite

LINK = "https://www.twitch.tv/videos/1"
STYLE = {"captions": "highlight", "color": "yellow", "position": "low"}


def words(*items):
    return [dict(zip(("start", "end", "word", "who"), i)) for i in items]


def shown(text):
    """The captions in a subtitle file: (start, end, text)."""
    rows = [l.split(",", 9) for l in text.splitlines() if l.startswith("Dialogue:")]
    return [(r[1], r[2], r[9]) for r in rows]


class Downloads(unittest.TestCase):
    def test_times(self):
        for text, seconds in (("1:20:00", 4800), ("2:05", 125), ("5.5", 5.5), ("0:00:01.25", 1.25)):
            self.assertEqual(downloads.clock_seconds(text), seconds)
        for text in ("inf", "nan", "-5", "1:-20", "1e3", "", "1::2", "soon"):
            with self.assertRaises(ValueError, msg=text):
                downloads.clock_seconds(text)

    def test_only_known_sites(self):
        self.assertEqual(downloads.site_of("https://youtu.be/abc"), "YouTube")
        self.assertIsNone(downloads.site_of("https://notyoutube.com/abc"))
        self.assertIsNone(downloads.site_of("https://youtube.com.example.org/abc"))

    def test_retry_after_cancel_downloads_once(self):
        tried, finished = [], threading.Event()

        def attempt(queue, item, split):
            tried.append(item["id"])
            return ""
        with mock.patch.object(downloads.Queue, "_attempt", attempt):
            q = downloads.Queue({}, lambda item: finished.set())
            before = set(threading.enumerate())
            for _ in range(downloads.AT_ONCE):         # every slot is taken, so the download has to wait
                q.slots.acquire()
            first = q.add(LINK)[0]
            q.cancel(first["id"])
            q.retry(first["id"])
            workers = set(threading.enumerate()) - before
            for _ in range(downloads.AT_ONCE):
                q.slots.release()
            for t in workers:
                t.join(5)
        self.assertTrue(finished.is_set())
        self.assertEqual(len(tried), 1)
        self.assertEqual([i["status"] for i in q.items], ["done"])


class Captions(unittest.TestCase):
    def make(self, said, **style):
        return shown(engine.captions(said, 10, 20, (1080, 1920), {**STYLE, **style}, ""))

    def test_times_count_from_the_start_of_the_clip(self):
        rows = self.make(words((9, 9.5, "before"), (11, 11.5, "Hello"), (25, 26, "after")), captions="plain")
        self.assertEqual(rows, [("0:00:01.00", "0:00:01.50", "Hello")])

    def test_one_person_never_has_two_captions_at_once(self):
        rows = self.make(words((11, 13, "One."), (12, 12.5, "two"), (12.4, 14, "three"), (12.6, 13, "four"), (12.8, 13, "five")))
        self.assertTrue(rows)
        for a, b in zip(rows, rows[1:]):
            self.assertLessEqual(a[1], b[0])

    def test_everybody_has_their_own_captions(self):
        rows = self.make(words((11, 12, "Hi", 0), (11.2, 12, "- Hey", 1)), captions="plain")
        self.assertEqual([r[2] for r in rows], ["Hi", "{\\c" + engine.COLORS["cyan"] + "}Hey"])

    def test_speech_cannot_add_subtitle_commands(self):
        self.assertEqual(engine.clean("{\\b1}hi\nyou"), "(/b1)hi you")

    def test_repeated_phrase_is_kept_once(self):
        said = words(*((i, i + 0.9, w) for i, w in enumerate(["come", "over", "here"] * 5)))
        kept, stuck = engine.find_loops(said)
        self.assertEqual([w["word"] for w in kept], ["come", "over", "here"])
        self.assertEqual(len(stuck), 1)
        self.assertEqual(engine.find_loops(words((0, .2, "no"), (.3, .5, "no"), (.6, .8, "no"), (.9, 1, "no")))[1], [])

    def test_misheard_words(self):
        fixed = engine.fix_words(words((0, 1, "Chad's"), (1, 2, "with"), (2, 3, "jinxy.")), core.DEFAULTS["fixes"])
        self.assertEqual([w["word"] for w in fixed], ["Chat's", "with", "Jynxzi."])


class Texts(unittest.TestCase):
    def test_no_swearing(self):
        for text, tame in (("What the fuck is that", "What is that"), ("Holy shit he did it", "Oh wow he did it"),
                           ("Assassin in a class cockpit", "Assassin in a class cockpit"), ("fuck", "")):
            self.assertEqual(polite.tame(text), tame)
        self.assertTrue(polite.first("fuck", "").strip())


if __name__ == "__main__":
    unittest.main()
