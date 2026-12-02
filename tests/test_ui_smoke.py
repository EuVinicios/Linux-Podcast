import os
import subprocess
import sys
import unittest
from pathlib import Path

import tests  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"),
                     "precisa de um display (use xvfb-run)")
class UiSmokeTest(unittest.TestCase):
    def test_bilingual_pairs_keep_the_original_cue_and_word_highlight(self):
        from gi.repository import Adw, Gtk

        from src.models import TranscriptSegment, TranscriptWord
        from src.ui.components.transcript_panel import _CueRow

        Adw.init()
        first, second = "We need to earn trust,", "and then we can move forward."
        translations = ["Precisamos conquistar confiança,", "e então podemos seguir em frente."]
        text = f"{first} {second}"
        segment = TranscriptSegment(0, 11, text, words=[
            TranscriptWord(word, i, i + 1) for i, word in enumerate(text.split())
        ])
        sought = []
        row = _CueRow(segment, bilingual=True, on_seek=sought.append,
                      on_study=None, on_repeat=None)
        row.set_state(active=True, past=False, position=5.5)
        self.assertTrue(row.text_label.get_visible())

        segment.translation_parts = translations
        row.set_bilingual(True)
        original, offset = row.phrase_word_location(5.5)
        self.assertEqual(original.get_text(), second)
        self.assertEqual(offset, 0)
        self.assertIn("foreground=", original.get_label())
        phrase_box = original.get_parent()
        self.assertEqual([child.get_text() for child in phrase_box],
                         [first, translations[0], second, translations[1]])
        click = next(controller for controller in original.observe_controllers()
                     if isinstance(controller, Gtk.GestureClick))
        click.emit("released", 1, 0.0, 0.0)
        self.assertEqual(sought, [segment])

        row.set_bilingual(False)
        self.assertFalse(phrase_box.get_visible())
        self.assertTrue(row.text_label.get_visible())
        self.assertEqual(row.text_label.get_text(), text)

    def test_every_screen_opens(self):
        env = dict(os.environ)
        env.setdefault("GSK_RENDERER", "cairo")
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "screenshots.py"), "--smoke"],
                                cwd=ROOT, env=env, capture_output=True, text=True, timeout=180)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output[-4000:])
        self.assertNotIn("Traceback", output)
        self.assertNotIn("-CRITICAL", output, output[-4000:])
        self.assertIn("step: atalhos", output)


if __name__ == "__main__":
    unittest.main()
