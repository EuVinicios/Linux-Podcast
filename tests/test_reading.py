"""Exercise both layouts with the same GTK widgets and an offline transcript."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import tests  # noqa: F401
from gi.repository import Adw, Gtk

from src.core.database import Database
from src.core.player import PlayerState
from src.models import Episode, TranscriptSegment, TranscriptWord
from src.ui.components.now_playing import NowPlayingView
from src.ui.components.transcript_panel import TranscriptPanel
from tests.helpers import run_until


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "requires GTK")
class ReadingTests(unittest.TestCase):
    def setUp(self):
        Adw.init()
        self.db = Database(":memory:", seed=False)
        self.addCleanup(self.db.close)
        self.pb = Mock(disconnect=Mock(), volume=0.7, rate=1.25, position=49.0, duration=500.0,
                       state=PlayerState.PLAYING, is_buffering=False, sleep_mode=None,
                       current=Episode("ep", "p", "Podcast"))
        self.manager = Mock()
        self.segments = [TranscriptSegment(i * 4, i * 4 + 4, f"Sentence {i} " * 7,
                                           translation=f"Frase {i}")
                         for i in range(40)]
        self.manager.segments_for.return_value = self.segments
        self.manager.state_for.return_value = ("ready", "")
        self.manager.source_for.return_value = "rss"
        self.manager.is_live_active.return_value = False
        self.manager.ensure_free_transcript.return_value = True
        app = SimpleNamespace(db=self.db, playback=self.pb, transcription=self.manager,
                              ai=Mock(bilingual_default=False, configured=True))
        getter = patch("gi.repository.Gio.Application.get_default", return_value=app)
        getter.start()
        self.addCleanup(getter.stop)
        self.view = NowPlayingView()
        self.panel = self.view.transcript_panel
        self.window = Gtk.Window(child=self.view, default_width=1240, default_height=800)
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.window.set_child, None)
        self.window.present()
        self.assertFalse(self.view.reading_button.get_visible())
        self.view.transcript_button.set_active(True)
        self.assertTrue(run_until(lambda: self.panel.scroller.get_width() > 0))

    def test_partial_word_timings_never_replace_the_sentence(self):
        text = "Você & eu ouvimos juntos. O final também!"
        seg = TranscriptSegment(48, 54, text, words=[
            TranscriptWord("eu", 49, 49.3), TranscriptWord("FINAL", 52, 52.5)],
            translation="You and I listened together. The end too!",
            translation_parts=["You and I listened together.", "The end too!"])
        self.manager.segments_for.return_value = [seg]
        panel = self.panel
        panel._on_segments_updated(None, "ep")
        row = panel._rows[0]
        self.assertEqual(row.text_label.get_text(), text)
        self.assertIn("foreground", row.text_label.get_label())
        self.assertEqual(row.phrase_word_location(52.2)[1], len("Você & eu ouvimos juntos. O ".encode()))
        self.view.reading_button.set_active(True)
        panel.bilingual_btn.set_active(True)
        panel.update_position(52.2)
        labels = [lbl for lbl, _ in row._phrase_labels]
        self.assertEqual(" ".join(lbl.get_text() for lbl in labels), text)
        self.assertIn("foreground", labels[-1].get_label())
        panel.bilingual_btn.set_active(False)
        self.assertEqual(row.text_label.get_text(), text)

    def test_gaps_overlapping_cues_seeks_and_updated_end(self):
        self.manager.segments_for.return_value = [TranscriptSegment(48, 52, "First"),
                                                  TranscriptSegment(49, 50, "Aside"),
                                                  TranscriptSegment(80, 84, "Next")]
        panel = self.panel
        panel._on_segments_updated(None, "ep")
        for position, expected in [(47.9, -1), (48, 0), (48.99, 0), (49, 1), (50, 0),
                                   (52, -1), (79.99, -1), (80, 2), (200, -1), (48, 0)]:
            panel.update_position(position)
            self.assertEqual(panel._active_index, expected, position)
            self.assertEqual(sum(row._active for row in panel._rows), int(expected >= 0))
        self.manager.segments_for.return_value = [TranscriptSegment(48, 57, "First")]
        panel._on_segments_updated(None, "ep")
        panel.update_position(55)
        self.assertTrue(panel._rows[0]._active)
        self.assertEqual(panel._rows[0].segment.end, 57)

    def test_switch_preserves_study_and_playback(self):
        view, panel = self.view, self.panel
        self.assertFalse(view.reading_button.get_active())
        standard = list(view.player_box)
        width = panel.scroller.get_width()
        panel.bilingual_btn.set_active(True)
        panel.loop_btn.set_active(True)
        panel.search_toggle.set_active(True)
        panel.search_entry.set_text("sentence")
        self.assertTrue(run_until(lambda: panel._search_query == "sentence"))
        self.pb.reset_mock()
        self.manager.reset_mock()
        row = panel._rows[12]
        for _ in range(2):
            view.reading_button.set_active(True)
            self.assertTrue(run_until(lambda: panel.scroller.get_width() > width * 1.5))
            self.assertIs(view.reading_controls.get_center_widget(), view.transport)
            self.assertTrue(view.play_button.get_mapped())
            self.assertTrue(view.speed_button.get_mapped())
            self.assertTrue(row.translation_label.get_visible())
            self.assertTrue(panel.loop_btn.get_active())
            self.assertIs(panel._loop_segment, self.segments[12])
            self.assertIs(panel._rows[12], row)
            self.assertEqual(panel.search_entry.get_text(), "sentence")
            view.reading_button.set_active(False)
            self.assertTrue(run_until(lambda: panel.scroller.get_width() == width))
            self.assertEqual(list(view.player_box), standard)
            self.assertIs(view.panel_stack.get_visible_child(), panel)
            self.assertFalse(panel.size_controls.get_visible())
        self.pb.seek.assert_not_called()
        self.pb.play.assert_not_called()
        self.manager.start_live.assert_not_called()
        self.manager.ensure_free_transcript.assert_not_called()
        self.manager.translate_missing_segments.assert_not_called()

    def test_zoom_keeps_manual_position_and_only_affects_reading(self):
        view, panel = self.view, self.panel
        view.reading_button.set_active(True)
        self.assertTrue(run_until(lambda: panel.scroller.get_width() > 600 and not panel._reflow_source))
        panel._on_user_scrolled(None, 0, 1)
        row = panel._rows[24]
        adj = panel.scroller.get_vadjustment()
        adj.set_value(row.compute_bounds(panel.cues_box)[1].get_y() + 2)
        for _ in range(3):
            panel.larger.emit("clicked")
        self.assertTrue(run_until(lambda: not panel._reflow_source))
        self.assertTrue(panel.follow_btn.get_visible())
        self.assertLess(abs(adj.get_value() - row.compute_bounds(panel.cues_box)[1].get_y()), 8)
        self.assertFalse(panel.larger.get_sensitive())
        self.assertEqual(TranscriptPanel()._reading_size, 4)
        panel.follow_btn.emit("clicked")
        self.assertTrue(panel._auto_follow)
        self.assertTrue(run_until(lambda: adj.get_value() < row.compute_bounds(panel.cues_box)[1].get_y() - 200))
        view.reading_button.set_active(False)
        self.assertFalse(any(panel.cues_box.has_css_class(name) for name in panel._SIZES))

    def test_resize_new_segments_notebook_and_queue(self):
        view, panel = self.view, self.panel
        view.reading_button.set_active(True)
        view.set_compact(True)
        self.assertTrue(view.reading_button.get_active())
        self.assertEqual(panel._rows[0].get_orientation(), Gtk.Orientation.VERTICAL)
        view.set_compact(False)
        self.manager.segments_for.return_value = self.segments + [TranscriptSegment(160, 162, "New")]
        panel._on_segments_updated(None, "ep")
        self.assertEqual(panel._rows[-1].get_orientation(), Gtk.Orientation.HORIZONTAL)
        panel.notebook_toggle.set_active(True)
        self.assertFalse(panel.size_controls.get_visible())
        view.reading_button.set_active(False)
        self.assertEqual(panel.body_stack.get_visible_child_name(), "notebook")
        panel.notebook_toggle.set_active(False)
        view.reading_button.set_active(True)
        view.queue_button.set_active(True)
        self.assertFalse(view.reading_button.get_active())
        self.assertFalse(view.reading_button.get_visible())
        self.assertEqual(view.panel_stack.get_visible_child_name(), "queue")
        self.assertIs(view.footer.get_first_child(), view.speed_button)
