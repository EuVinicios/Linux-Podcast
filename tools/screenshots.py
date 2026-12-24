#!/usr/bin/env python3
"""Drive PodFlow through its screens and save PNG screenshots.

Used for README/AppStream screenshots and as a UI smoke test:

    xvfb-run -a python3 tools/screenshots.py --out data/screenshots
    xvfb-run -a python3 tools/screenshots.py --smoke     # offline, fast, no files

Runs with an isolated data directory (.test-data/) so it never touches the
user's real library.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "screenshots")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=820)
    parser.add_argument("--dark", action="store_true", help="force the dark style")
    parser.add_argument("--light", action="store_true", help="force the light style")
    parser.add_argument("--narrow", action="store_true", help="also capture a phone-sized layout")
    parser.add_argument("--flashcards", action="store_true", help="only capture the review dialog")
    parser.add_argument("--reading", action="store_true", help="show both transcript layouts offline")
    parser.add_argument("--english", action="store_true", help="show the global notebook with synthetic data")
    parser.add_argument("--smoke", action="store_true",
                        help="offline smoke test: visit every screen, write nothing")
    parser.add_argument("--wait", type=float, default=5.0, help="seconds to wait per screen")
    return parser.parse_args()


ARGS = parse_args()
if ARGS.smoke or ARGS.english or ARGS.reading:
    _tmp = tempfile.mkdtemp(prefix="podflow-smoke-")
    os.environ["XDG_DATA_HOME"] = os.path.join(_tmp, "data")
    os.environ["XDG_CACHE_HOME"] = os.path.join(_tmp, "cache")
    os.environ["PODFLOW_OFFLINE"] = "1"
    ARGS.wait = min(ARGS.wait, 0.6)
else:
    os.environ.setdefault("XDG_DATA_HOME", str(ROOT / ".test-data" / "data"))
    os.environ.setdefault("XDG_CACHE_HOME", str(ROOT / ".test-data" / "cache"))
os.environ.setdefault("PODFLOW_AUDIO_SINK", "fakesink")
os.environ.setdefault("GSK_RENDERER", "cairo")
os.environ.setdefault("NO_AT_BRIDGE", "1")
sys.path.insert(0, str(ROOT))

import src  # noqa: E402,F401  (sets GI versions, cleans the environment)
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from src.main import PodFlowApplication  # noqa: E402
from src.i18n import current_language  # noqa: E402
from src.models import (Episode, Podcast, StudyNote, TranscriptSegment, TranscriptWord,
                        make_episode_id)  # noqa: E402
from src.utils.text import split_translation_phrases  # noqa: E402

ERRORS: list[str] = []
_original_hook = sys.excepthook


def _excepthook(kind, value, tb) -> None:
    ERRORS.append("".join(traceback.format_exception(kind, value, tb)))
    _original_hook(kind, value, tb)


sys.excepthook = _excepthook

NERDCAST = "itunes:381816509"


class Director:
    def __init__(self, app: PodFlowApplication):
        self.app = app
        self.win = app.window
        self.steps: list[tuple[str, object, float]] = []

    def shot(self, name: str) -> None:
        if ARGS.smoke:
            return
        ARGS.out.mkdir(parents=True, exist_ok=True)
        # Render the whole window (it paints the background) and crop away the
        # client-side decoration margins around the content.
        ok, bounds = self.win.get_content().compute_bounds(self.win)
        if not ok:
            return
        width, height = int(bounds.get_width()), int(bounds.get_height())
        paintable = Gtk.WidgetPaintable.new(self.win)
        snapshot = Gtk.Snapshot()
        paintable.snapshot(snapshot, self.win.get_width(), self.win.get_height())
        node = snapshot.to_node()
        if node is None:
            return
        texture = self.win.get_native().get_renderer().render_texture(node, bounds)
        suffix = "-light" if ARGS.light else ""
        path = ARGS.out / f"{name}{suffix}.png"
        texture.save_to_png(str(path))
        print(f"saved {path} ({width}x{height})", flush=True)

    def add(self, label: str, action, wait: float | None = None) -> None:
        self.steps.append((label, action, ARGS.wait if wait is None else wait))

    def run(self) -> None:
        self._next()

    def _next(self) -> bool:
        if not self.steps:
            self.app.quit()
            return GLib.SOURCE_REMOVE
        label, action, wait = self.steps.pop(0)
        print(f"step: {label}", flush=True)
        try:
            action()
        except Exception:
            ERRORS.append(traceback.format_exc())
            traceback.print_exc()
        GLib.timeout_add(int(wait * 1000), self._next)
        return GLib.SOURCE_REMOVE

    # -- helpers ---------------------------------------------------------------------

    def section(self, name: str) -> None:
        self.win.show_section(name)

    def cue_latest(self) -> None:
        episode = self.app.db.latest_episode(NERDCAST)
        if episode is None:
            episode = next(iter(self.app.db.list_new_episodes(days=3650, limit=1)), None)
        if episode is not None:
            self.app.db.queue_clear()
            self.app.playback.cue(episode)
            episode.position = 0
            for other in self.app.db.list_episodes(NERDCAST, limit=6)[1:5]:
                self.app.db.queue_add(other.id)
            # A little progress makes "Continuar Ouvindo" meaningful.
            for index, other in enumerate(self.app.db.list_episodes(
                    "itunes:1477406521", limit=3)):
                self.app.db.save_progress(other.id, 600 + 420 * index, other.duration)
                self.app.db.mark_started(other.id)

    def open_study_demo(self) -> None:
        """Show the study panel with sample text and locally cached translations."""
        self.win.banner.set_revealed(False)
        language = current_language()
        show, title = {
            "pt_BR": ("Inglês em Contexto", "Como treinar a escuta no dia a dia"),
            "en": ("English in Context", "Everyday listening practice"),
            "es": ("Inglés en Contexto", "Cómo practicar la escucha a diario"),
        }[language]
        podcast = Podcast("demo:study", show, accent_color="#4359a1")
        episode = Episode(make_episode_id(podcast.id, guid="demo-study-1"), podcast.id,
                          title, duration=480)
        self.app.db.upsert_podcast(podcast)
        self.app.db.upsert_episodes(podcast.id, [episode])

        script = [
            ("Welcome to our listening practice. Today we’ll take it step by step.",
             ["Boas-vindas à nossa prática de escuta.", "Hoje vamos avançar passo a passo."]),
            ("Listen for the main idea first. You can come back to the details later.",
             ["Escute primeiro para captar a ideia principal.", "Você pode voltar aos detalhes depois."]),
            ("Pick one phrase you want to remember. Then say it out loud.",
             ["Escolha uma frase que você quer lembrar.", "Depois, diga a frase em voz alta."]),
            ("Try saying it again at your own pace. Notice which words stand out.",
             ["Tente repetir no seu ritmo.", "Perceba quais palavras se destacam."]),
        ]
        if ARGS.reading:
            # Short timed cues like those in a podcast RSS transcript.
            script = [
                ("What do you pay attention to first when you listen to a story?",
                 "Quando você ouve uma história, em que presta atenção primeiro?",
                 "Cuando escuchas una historia, ¿en qué te fijas primero?"),
                ("You might catch a few words and miss the rest.",
                 "Talvez você entenda algumas palavras e perca o resto.",
                 "Puede que entiendas algunas palabras y te pierdas el resto."),
                ("Try to pick up the main idea before you worry about the details.",
                 "Tente captar a ideia principal antes de se preocupar com os detalhes.",
                 "Intenta captar la idea principal antes de preocuparte por los detalles."),
                ("Then go back and listen for a phrase you could use in a conversation.",
                 "Depois, volte e procure ouvir uma frase que usaria numa conversa.",
                 "Después, vuelve atrás y escucha una frase que usarías en una conversación."),
                ("Say it out loud and notice which words stand out.",
                 "Diga em voz alta e perceba quais palavras se destacam.",
                 "Repítela en voz alta y fíjate en qué palabras destacan."),
                ("It will sound familiar the next time you hear it.",
                 "Na próxima vez que ouvir a frase, ela vai soar familiar.",
                 "La próxima vez que oigas la frase, te sonará familiar."),
            ]
            script = [(text, [es if language == "es" else pt]) for text, pt, es in script]
        segments = []
        translations = []
        for index, (text, parts) in enumerate(script):
            start = index * 8.0 + (120 if ARGS.reading else 0)
            tokens = text.split()
            interval = 7.0 / len(tokens)
            words = [TranscriptWord(token, start + i * interval, start + (i + 1) * interval)
                     for i, token in enumerate(tokens)]
            segment = TranscriptSegment(start, start + 7.0, text, words=words,
                                        source="rss" if ARGS.reading else "demo")
            assert len(split_translation_phrases(text)) == len(parts)
            segments.append(segment)
            translations.append((segment, parts))
        self.app.db.save_transcript_segments(episode.id, segments, replace=True)
        self.app.db.save_bilingual_translations(episode.id, translations)
        episode = self.app.db.get_episode(episode.id)
        episode.position = 138 if ARGS.reading else 9
        self.app.playback.cue(episode)
        self.win.open_now_playing()
        self.win.now_playing.transcript_button.set_active(True)
        self.win.now_playing.transcript_panel.bilingual_btn.set_active(True)

    def open_flashcards(self) -> None:
        self.win.banner.set_revealed(False)
        language = current_language()
        answers = {
            "en": ("step by step", "one step at a time", "Use it to break a big task into smaller steps."),
            "es": ("step by step", "paso a paso", "Se usa para dividir una tarea en pasos pequeños."),
            "pt_BR": ("step by step", "passo a passo", "Use para falar de algo que se faz em etapas, sem pressa."),
        }
        term, meaning, tip = answers[language]
        episode = self.app.playback.current
        for i, line in enumerate(self.app.db.list_transcript_segments(episode.id)):
            self.app.db.save_study_note(StudyNote(
                f"demo-card-{i}", episode.id, line.text, line.start, line.end, line.translation,
                f"• {term} — {meaning} ({tip})" if not i else "", True))
        self.win.now_playing.transcript_panel.notebook_toggle.set_active(ARGS.smoke)
        self.win.activate_action("win.flashcards", None)

    def open_english(self) -> None:
        db = self.app.db
        self.win.banner.set_revealed(False)
        now = int(time.time())
        samples = [
            ("Everyday English", "Making plans", "We’ll figure it out as we go.", "figure it out",
             "Vamos descobrir como fazer no caminho.", "Lo resolveremos sobre la marcha."),
            ("The Daily Walk", "Better habits", "Take it one step at a time.", "one step at a time",
             "Vá um passo de cada vez.", "Ve paso a paso."),
            ("Coffee Break Stories", "Old friends", "I ran into an old friend on the way home.", "ran into",
             "Encontrei um velho amigo por acaso no caminho de casa.", "Me encontré con un viejo amigo de camino a casa."),
            ("Everyday English", "Small talk", "Let’s catch up over coffee.", "catch up",
             "Vamos colocar o papo em dia tomando um café.", "Pongámonos al día con un café."),
            ("The Daily Walk", "Travel", "We set off just before sunrise.", "set off",
             "Partimos pouco antes do nascer do sol.", "Salimos justo antes del amanecer."),
        ]
        meanings = ("resolver", "um passo de cada vez", "encontrei por acaso", "colocar o papo em dia", "partir")
        if current_language() == "es":
            meanings = ("resolver", "paso a paso", "me encontré por casualidad", "ponerse al día", "salir")
        for i, (show, title, phrase, term, pt, es) in enumerate(samples):
            pod = Podcast("demo:" + show, show)
            episode = Episode(make_episode_id(pod.id, guid=title), pod.id, title, duration=960)
            db.upsert_podcast(pod)
            db.upsert_episodes(pod.id, [episode])
            translation = es if current_language() == "es" else pt
            note = StudyNote(f"sample:{i}", episode.id, phrase, 75 + 21*i, 79 + 21*i,
                             translation, f"• {term} — {meanings[i]}", saved=True, created_at=now-i)
            db.save_study_note(note)
            if not i:
                self.app.playback.cue(db.get_episode(episode.id))
        # Seed a week of activity for the screenshot in the isolated demo DB.
        cid = db._one("SELECT id FROM review_cards WHERE note_id='sample:4'")[0]
        for i, count in enumerate((4, 7, 0, 5, 9, 6, 3)):
            stamp = int((datetime.now() - timedelta(days=6-i)).timestamp())
            for _i in range(count):
                db._exec("INSERT INTO review_log VALUES(?,?,3,0)", (cid, stamp))
        db._exec("UPDATE review_cards SET due=?,reps=1 WHERE note_id IN ('sample:3','sample:4')", (now-1,))
        self.section("english")


def start(app: PodFlowApplication) -> None:
    if ARGS.dark:
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    elif ARGS.light:
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
    app.window.set_default_size(ARGS.width, ARGS.height)
    d = Director(app)
    wait = ARGS.wait
    if ARGS.english:
        d.add("inglês", d.open_english, 0.8)
        d.add("captura caderno", lambda: d.shot("english"), 0.2)
        d.add("cartões", lambda: d.win._page("english").tabs.set_active_name("cards"), 0.4)
        d.add("captura cartões", lambda: d.shot("cards"), 0.2)
        d.add("rotina", lambda: d.win._page("english").tabs.set_active_name("routine"), 0.4)
        d.add("captura rotina", lambda: d.shot("plan"), 0.2)
        d.run()
        return
    if ARGS.reading or ARGS.smoke:
        player = d.win.now_playing
        d.add("transcrição de exemplo", d.open_study_demo, 0.7)
        d.add("painel original", lambda: d.shot("study"), 0.1)
        d.add("modo leitura", lambda: player.reading_button.set_active(True), 0.8)
        d.add("captura leitura", lambda: d.shot("reading"), 0.1)
        d.add("aumentar texto", lambda: player.transcript_panel.larger.emit("clicked"), 0.5)
        d.add("texto ampliado", lambda: d.shot("reading-large"), 0.1)
        d.add("voltar ao player", lambda: player.reading_button.set_active(False), 0.6)
        d.add("painel restaurado", lambda: d.shot("restored"), 0.1)
        if ARGS.reading:
            d.run()
            return
    if ARGS.flashcards or ARGS.smoke:
        if not ARGS.smoke:
            d.add("transcrição de exemplo", d.open_study_demo, 0.5)
        d.add("treino do caderno", d.open_flashcards, 0.5)
        d.add("captura rotina", lambda: d.shot("routine"), 0.1)
        d.add("abrir cartão", lambda: d.win.get_visible_dialog()._next(), 0.4)
        d.add("mostrar resposta", lambda: d.win.get_visible_dialog()._reveal(), 0.5)
        d.add("captura flashcards", lambda: d.shot("flashcards"), 0.2)
        d.add("avaliar cartão", lambda: d.win.get_visible_dialog()._rate(3), 0.2)
        d.add("fechar treino", lambda: d.win.get_visible_dialog().close(), 0.4)
        d.add("voltar ao player", lambda: d.win.close_now_playing(), 0.3)
        if ARGS.smoke:
            d.add("área de inglês", lambda: d.section("english"), 0.4)
            d.add("biblioteca de cartões", lambda: d.win._page("english").tabs.set_active_name("cards"), 0.3)
            d.add("prática livre", lambda: d.win._page("english").practice.emit("clicked"), 0.4)
            d.add("revelar na prática", lambda: d.win.get_visible_dialog()._reveal(), 0.3)
            d.add("fechar prática", lambda: d.win.get_visible_dialog().close(), 0.4)
            d.add("rotina de estudo", lambda: d.win._page("english").tabs.set_active_name("routine"), 0.3)
        if ARGS.flashcards:
            d.run()
            return
    d.add("abrir NerdCast", lambda: d.win.open_podcast(NERDCAST), wait * 1.6)
    d.add("tocar último", d.cue_latest, 1.0)
    d.add("captura detalhe", lambda: d.shot("podcast"), 0.3)
    d.add("explorar", lambda: d.section("explore"), wait * 1.4)
    d.add("captura explorar", lambda: d.shot("explore"), 0.3)
    d.add("rankings", lambda: d.section("charts"), wait)
    d.add("captura rankings", lambda: d.shot("charts"), 0.3)
    d.add("top episódios", lambda: d.win._page("charts").stack.set_visible_child_name("episodes"),
          wait * 0.6)
    d.add("captura top episódios", lambda: d.shot("charts-episodes"), 0.3)
    d.add("ouvir agora", lambda: d.section("listen-now"), wait * 0.8)
    d.add("captura ouvir agora", lambda: d.shot("listen-now"), 0.3)
    d.add("fila", lambda: d.win.queue_split.set_show_sidebar(True), wait * 0.4)
    d.add("captura fila", lambda: d.shot("queue"), 0.3)
    d.add("fecha fila", lambda: d.win.queue_split.set_show_sidebar(False), 0.3)
    d.add("seguidos", lambda: d.section("following"), wait * 0.8)
    d.add("captura biblioteca", lambda: d.shot("library"), 0.3)
    for name in ("saved", "downloads", "latest", "history", "search"):
        d.add(name, lambda n=name: d.section(n), min(wait, 1.0))
    d.add("explorar para conta", lambda: d.section("explore"), wait * 0.6)
    d.add("conta", lambda: d.app.activate_action("account", None), wait * 0.4)
    d.add("captura conta", lambda: d.shot("sync"), 0.3)
    if ARGS.smoke:
        for provider in ("gpodder", "nextcloud", "custom"):
            d.add(f"login {provider}",
                  lambda p=provider: d.win.get_visible_dialog().get_visible_page()._open_login(p),
                  0.4)
            d.add(f"voltar {provider}", lambda: d.win.get_visible_dialog().pop_subpage(), 0.3)
    d.add("fecha conta", lambda: d.win.get_visible_dialog().close(), 0.4)
    if not ARGS.smoke:
        d.add("transcrição bilíngue de exemplo", d.open_study_demo, 0.8)
        d.add("captura modo estudo", lambda: d.shot("study"), 0.3)
        d.add("fechar execução", lambda: d.win.close_now_playing(), 0.3)
        d.add("preferências ia", lambda: d.app.activate_action("ai-preferences", None), 0.5)
        d.add("captura preferências ia", lambda: d.shot("ai-preferences"), 0.3)
        d.add("fecha preferências ia", lambda: d.win.get_visible_dialog().close(), 0.3)
    d.add("preferências gerais", lambda: d.app.activate_action("preferences", None), 0.5)
    d.add("captura idioma", lambda: d.shot("language"), 0.3)
    d.add("fecha preferências", lambda: d.win.get_visible_dialog().close(), 0.4)
    d.add("adicionar feed RSS", lambda: d.app.activate_action("add-feed", None), 0.5)
    d.add("captura adicionar feed RSS", lambda: d.shot("add-feed"), 0.3)
    d.add("fecha adicionar feed RSS", lambda: d.win.get_visible_dialog().close(), 0.4)
    if ARGS.smoke:
        d.add("tela de execução", lambda: d.win.open_now_playing(), 0.4)
        d.add("transcrição na execução", lambda: d.win.now_playing.transcript_button.set_active(True), 0.4)
        d.add("notas na execução", lambda: d.win.now_playing.notes_button.set_active(True), 0.3)
        d.add("fila na execução", lambda: d.win.now_playing.queue_button.set_active(True), 0.3)
        d.add("fechar execução", lambda: d.win.close_now_playing(), 0.3)
        d.add("preferências ia", lambda: d.app.activate_action("ai-preferences", None), 0.5)
        d.add("fecha preferências ia", lambda: d.win.get_visible_dialog().close(), 0.3)
        d.add("preferências", lambda: d.app.activate_action("preferences", None), 0.5)
        d.add("sobre", lambda: d.app.activate_action("about", None), 0.5)
        d.add("atalhos", lambda: d.app.activate_action("shortcuts", None), 0.5)
    if ARGS.narrow or ARGS.smoke:
        d.add("estreito", lambda: d.win.set_default_size(400, 820), wait)
        d.add("estreito explorar", lambda: d.section("explore"), wait)
        d.add("captura estreito", lambda: d.shot("narrow-explore"), 0.3)
        d.add("estreito detalhe", lambda: d.win.open_podcast(NERDCAST), wait)
        d.add("captura estreito detalhe", lambda: d.shot("narrow-podcast"), 0.3)
    d.run()


def main() -> int:
    app = PodFlowApplication()
    app.connect_after("activate", lambda a: GLib.timeout_add(800, lambda: start(a) or False))
    status = app.run([sys.argv[0]])
    if ERRORS:
        print(f"\n{len(ERRORS)} erro(s) durante a execução", file=sys.stderr)
        return 1
    return status


if __name__ == "__main__":
    sys.exit(main())
