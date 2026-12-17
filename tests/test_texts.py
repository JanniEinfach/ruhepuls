"""Both languages must be complete, and every key the program uses must exist."""

import json
import re
import unittest

import helpers  # noqa: F401 - puts the program on the search path

from ruhepuls import texts
from ruhepuls.catalog import defaults
from ruhepuls.core.paths import PACKAGE

LANGUAGES = ("de", "en")


def flat(node, prefix=""):
    """Every text with its path, lists by position."""
    if isinstance(node, dict):
        return {key: text for name, part in node.items() for key, text in flat(part, f"{prefix}{name}.").items()}
    if isinstance(node, list):
        return {key: text for index, part in enumerate(node) for key, text in flat(part, f"{prefix}{index}.").items()}
    return {prefix.rstrip("."): node}


def places(text):
    return sorted(set(re.findall(r"\{(\w+)(?::\w+)?\}", text)))


class Completeness(unittest.TestCase):
    def test_both_languages_have_the_same_keys(self):
        german, english = (flat(texts.catalogue(name)) for name in LANGUAGES)
        self.assertEqual(sorted(german), sorted(english))

    def test_both_languages_use_the_same_values(self):
        german, english = (flat(texts.catalogue(name)) for name in LANGUAGES)
        for key, text in german.items():
            self.assertEqual(places(text), places(english[key]), key)

    def test_singular_texts_belong_to_a_plural(self):
        english = flat(texts.catalogue("en"))
        for key in english:
            if key.endswith("_one"):
                self.assertIn("count", places(english[key.removesuffix("_one")]), key)

    def test_links_are_the_same(self):
        german, english = (flat(texts.catalogue(name)) for name in LANGUAGES)
        links = {key: text for key, text in german.items() if ".links." in key}
        self.assertTrue(links)
        self.assertEqual(links, {key: english[key] for key in links})
        for link in links.values():
            self.assertRegex(link, r"^https://")

    def test_formats_exist(self):
        for language in LANGUAGES:
            for key, text in flat(texts.catalogue(language)).items():
                for kind in re.findall(r"\{\w+:(\w+)\}", text):
                    self.assertIn(kind, texts.FORMATS, key)

    def test_every_tweak_leftover_has_texts(self):
        for language in LANGUAGES:
            for entry in [*defaults.entries(), {"id": "tcp-ack"}]:
                for key in (f"settings.default-{entry['id']}.title", f"advice.default-{entry['id']}"):
                    self.assertIsInstance(texts.find(language, key), str, key)


class UsedKeys(unittest.TestCase):
    """Keys that are written down in the source code."""

    def sources(self, folder, pattern):
        return {path: path.read_text(encoding="utf-8") for path in (PACKAGE / folder).rglob(pattern)}

    def known(self, key):
        self.assertIsNotNone(texts.find("en", key), key)

    def test_health_reasons(self):
        code = (PACKAGE / "measure" / "health.py").read_text(encoding="utf-8")
        reasons = set(re.findall(r'(?:GOOD|ATTENTION|PROBLEM|UNKNOWN), "([a-z-]+)"', code))
        self.assertGreater(len(reasons), 20)
        for reason in reasons:
            self.known(f"health.{reason}.title")
            self.known(f"health.{reason}.text")

    def test_advice_reasons(self):
        for path, code in self.sources("catalog", "*.py").items():
            for reason in re.findall(r'Advice\(\s*Level\.\w+(?: if [^,]+)?, "([a-z-]+)"', code):
                with self.subTest(path.name):
                    self.known(f"advice.{reason}")

    def test_error_codes(self):
        for path, code in self.sources(".", "*.py").items():
            for reason in re.findall(r'(?:Problem|JobFailed)\("([a-z.-]+)"', code):
                with self.subTest(path.name):
                    self.known(reason if "." in reason else f"errors.{reason}")

    def test_guard_reasons(self):
        for name in ("guard.py", "remove.py"):
            code = (PACKAGE / "storage" / name).read_text(encoding="utf-8")
            for reason in re.findall(r'(?:Refused|Verdict\((?:False|True),)\s*\(?"([a-z-]+)"', code):
                self.known(f"guard.{reason}")

    def test_keys_of_the_window(self):
        found = {}
        for path, code in self.sources("web", "*.js").items():
            for key in re.findall(r'\bt\(\s*"([a-zA-Z_.-]+)"', code):
                found[key] = path.name
        for key, name in found.items():
            with self.subTest(name):
                self.known(key)


class Formatting(unittest.TestCase):
    def test_numbers_follow_the_language(self):
        facts = {"letter": "C", "free": 12.5 * 2**30, "bytes": 1907 * 2**30}
        self.assertEqual(texts.say("de", "health.space-fine.text", facts), "12,5 GB von 1.907 GB sind frei.")
        self.assertEqual(texts.say("en", "health.space-fine.text", facts), "12.5 GB of 1,907 GB are free.")

    def test_days(self):
        self.assertIn(
            "12.10.2027", texts.say("de", "health.windows-supported.text", {"name": "W", "end": "2027-10-12"})
        )
        self.assertIn(
            "2027-10-12", texts.say("en", "health.windows-supported.text", {"name": "W", "end": "2027-10-12"})
        )

    def test_small_and_large_times(self):
        self.assertEqual(texts.FORMATS["micro"](250, "en"), "250 µs")
        self.assertEqual(texts.FORMATS["micro"](1250, "de"), "1,2 ms")
        self.assertEqual(texts.FORMATS["bits"](2.5e9, "de"), "2,5 Gbit/s")
        self.assertEqual(texts.FORMATS["bits"](1e8, "en"), "100 Mbit/s")

    def test_singular(self):
        self.assertEqual(texts.say("de", "advice.default-tcp-ack", {"count": 1}), "Ein Wert ist gesetzt.")
        self.assertEqual(texts.say("de", "advice.default-tcp-ack", {"count": 13}), "13 Werte sind gesetzt.")

    def test_missing_values_are_named(self):
        self.assertIn("not available", texts.say("en", "health.network-up.text", {}))

    def test_unknown_key_stays_visible(self):
        self.assertEqual(texts.say("en", "no.such.key"), "no.such.key")

    def test_known_items_have_both_languages(self):
        known = json.loads((PACKAGE / "storage" / "known.json").read_text(encoding="utf-8"))
        for item in known["items"]:
            for field in ("title", "what", "after", "advice"):
                if item.get(field):
                    self.assertEqual(sorted(item[field]), ["de", "en"], item["id"])
        for path, hint in known["folders"].items():
            self.assertEqual(sorted(hint), ["de", "en"], path)


if __name__ == "__main__":
    unittest.main()
