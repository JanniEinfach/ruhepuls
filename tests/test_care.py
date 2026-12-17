"""The repair tools of Windows say "success" even when they have found damage."""

import io
import unittest
from unittest import mock

import helpers  # noqa: F401 - puts the program on the search path

from ruhepuls import care, texts

# Shortened output of a real PC (Windows 11 25H2)
DISM_DAMAGED = "The component store is repairable.\nThe operation completed successfully."
DISM_CLEAN = "No component store corruption detected.\nThe operation completed successfully."
SFC_DAMAGED = "Windows Resource Protection found integrity violations.\nFor online repairs, details are included"
SFC_CLEAN = "Windows Resource Protection did not find any integrity violations."
SFC_CLEAN_DE = "Der Windows-Ressourcenschutz hat keine Integritätsverletzungen gefunden."
SFC_DAMAGED_DE = "Der Windows-Ressourcenschutz hat Integritätsverletzungen gefunden."
SFC_FIXED = "Windows Resource Protection found corrupt files and successfully repaired them."


class VerdictTest(unittest.TestCase):
    def test_the_text_decides_and_not_the_code(self):
        for dism, sfc, expected in (
            (DISM_CLEAN, SFC_CLEAN, "clean"),
            (DISM_CLEAN, SFC_CLEAN_DE, "clean"),
            (DISM_DAMAGED, SFC_CLEAN, "damaged"),
            (DISM_CLEAN, SFC_DAMAGED, "damaged"),
            (DISM_CLEAN, SFC_DAMAGED_DE, "damaged"),
            (DISM_CLEAN, "Proteção de Recursos do Windows ...", "unclear"),
            (DISM_CLEAN, SFC_FIXED, "repaired"),
        ):
            with self.subTest(dism=dism, sfc=sfc):
                self.assertEqual(care.verdict("check", [*dism.splitlines(), *sfc.splitlines()], ["0", "0"]), expected)
        self.assertEqual(care.verdict("cleanup", [], ["0", "0"]), "clean")
        self.assertEqual(care.verdict("cleanup", [], ["87", "87"]), "damaged")

    def test_every_verdict_has_words(self):
        for meaning in care.WORST_FIRST:
            for language in ("de", "en"):
                self.assertIsInstance(texts.find(language, f"care.{meaning}"), str)


class OutputTest(unittest.TestCase):
    def test_german_answer_in_utf_16(self):
        raw = f"{SFC_DAMAGED_DE}\r\n{SFC_CLEAN_DE}\r\n".encode("utf-16-le")
        self.assertEqual(list(care.pieces(io.BufferedReader(io.BytesIO(raw)))), [SFC_DAMAGED_DE, SFC_CLEAN_DE])

    def test_lines_written_over_each_other(self):
        raw = (
            b"[== 4.3% ]\r[==== 100.0% ]\r\n"
            + "Verification 1% complete.\r\n".encode("utf-16-le")
            + "Prüfung".encode("oem")
        )
        self.assertEqual(
            list(care.pieces(io.BufferedReader(io.BytesIO(raw)))),
            ["[== 4.3% ]", "[==== 100.0% ]", "Verification 1% complete.", "Prüfung"],
        )

    def run_with(self, output, stopped=lambda: False):
        process = mock.MagicMock(stdout=io.BufferedReader(io.BytesIO(output.encode())))
        process.__enter__.return_value = process
        parts = []
        with mock.patch.object(care.subprocess, "Popen", return_value=process):
            answer = care.run("check", lambda part, _note: parts.append(part), stopped)
        return answer, parts, process

    def test_progress_goes_through_both_tools(self):
        output = f"[ 50.0% ]\r[ 100.0% ]\n{DISM_CLEAN}\n10%\r100%\n{SFC_CLEAN}\nRESULT 0 0\n"
        answer, parts, _ = self.run_with(output)
        self.assertEqual(parts, [0.25, 0.5, 0.55, 1.0])
        self.assertEqual((answer["verdict"], answer["codes"]), ("clean", ["0", "0"]))
        self.assertNotIn("RESULT 0 0", answer["lines"])

    def test_stopping_and_unknown_orders(self):
        answer, _, process = self.run_with("10%\n", stopped=lambda: True)
        self.assertEqual(answer, {"error": "stopped"})
        process.terminate.assert_called_once()
        self.assertEqual(care.run("format", lambda *_: None, lambda: False), {"error": "unknown-action"})


if __name__ == "__main__":
    unittest.main()
