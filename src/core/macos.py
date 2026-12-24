"""macOS integration provided by the native application bundle."""

from gi.repository import GLib

from .player import PlayerState


def connect_media(playback, host):
    def command(name):
        def execute():
            getattr(playback, name)()
            return GLib.SOURCE_REMOVE
        GLib.idle_add(execute)

    def update(*_args):
        episode = playback.current
        rate = playback.rate if playback.state == PlayerState.PLAYING else 0
        host.playing(episode.title if episode else "", episode.podcast_title if episode else "",
                     playback.position, playback.duration, rate)

    host.commands(command)
    for signal in ("episode-changed", "state-changed", "seeked", "rate-changed"):
        playback.connect(signal, update)
