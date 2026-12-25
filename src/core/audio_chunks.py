"""Extract short 16 kHz mono WAV audio slices using GStreamer (no external tools)."""

from __future__ import annotations

import io
import threading
import time
import wave

from gi.repository import Gst

from ..i18n import _

_RATE = 16000
_SAMPLE_BYTES = 2


class AudioExtractionError(Exception):
    pass


class AudioExtractionCancelled(Exception):
    pass


def extract_wav_chunk(uri: str, start_sec: float, end_sec: float, *,
                      cancel: threading.Event | None = None,
                      timeout: float = 45.0) -> bytes:
    """Decode ``[start_sec, end_sec)`` from ``uri`` into 16 kHz mono 16-bit WAV bytes.

    Works on local ``file://`` URIs as well as HTTP/HTTPS podcast streams.
    Return empty bytes for an empty range or EOF, never for a timeout.
    Call this only from a background worker thread.
    """
    if cancel is not None and cancel.is_set():
        raise AudioExtractionCancelled()
    if not Gst.is_initialized():
        Gst.init(None)

    start_sec = max(0.0, float(start_sec))
    end_sec = float(end_sec)
    max_frames = round((end_sec - start_sec) * _RATE)
    if max_frames <= 0:
        return b""

    pipeline = Gst.Pipeline.new("podflow-chunk-extractor")
    src = Gst.ElementFactory.make("uridecodebin", "src")
    convert = Gst.ElementFactory.make("audioconvert", "convert")
    resample = Gst.ElementFactory.make("audioresample", "resample")
    capsfilter = Gst.ElementFactory.make("capsfilter", "caps")
    sink = Gst.ElementFactory.make("appsink", "sink")

    if not all((pipeline, src, convert, resample, capsfilter, sink)):
        raise AudioExtractionError(_("Elementos do GStreamer para áudio não disponíveis"))

    src.set_property("uri", uri)
    caps = Gst.Caps.from_string(f"audio/x-raw,format=S16LE,channels=1,rate={_RATE}")
    capsfilter.set_property("caps", caps)
    sink.set_property("sync", False)
    sink.set_property("emit-signals", False)
    sink.set_property("max-buffers", 32)
    sink.set_property("drop", False)

    for element in (src, convert, resample, capsfilter, sink):
        pipeline.add(element)

    if not (convert.link(resample) and resample.link(capsfilter) and capsfilter.link(sink)):
        raise AudioExtractionError(_("Não foi possível montar o pipeline de extração"))

    linked = threading.Event()

    def on_pad_added(_element, pad: Gst.Pad) -> None:
        if linked.is_set():
            return
        pad_caps = pad.get_current_caps() or pad.query_caps(None)
        if pad_caps is None or pad_caps.is_empty():
            return
        name = pad_caps.get_structure(0).get_name()
        if not name.startswith("audio/"):
            return
        sink_pad = convert.get_static_pad("sink")
        if sink_pad is not None and not sink_pad.is_linked():
            if pad.link(sink_pad) == Gst.PadLinkReturn.OK:
                linked.set()

    src.connect("pad-added", on_pad_added)
    bus = pipeline.get_bus()
    deadline = time.monotonic() + timeout

    def poll_timeout() -> int:
        if cancel is not None and cancel.is_set():
            raise AudioExtractionCancelled()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AudioExtractionError(_("Tempo esgotado ao preparar o trecho de áudio"))
        return min(100 * Gst.MSECOND, int(remaining * Gst.SECOND))

    try:
        ret = pipeline.set_state(Gst.State.PAUSED)
        if ret == Gst.StateChangeReturn.FAILURE:
            raise AudioExtractionError(_("Não foi possível abrir o áudio para transcrição"))

        # Wait for preroll so we can issue an accurate segment seek.
        while True:
            msg = bus.timed_pop_filtered(
                poll_timeout(),
                Gst.MessageType.ASYNC_DONE | Gst.MessageType.ERROR | Gst.MessageType.EOS,
            )
            if msg is None:
                continue
            if msg.type == Gst.MessageType.ASYNC_DONE:
                break
            if msg.type == Gst.MessageType.ERROR:
                err, _dbg = msg.parse_error()
                raise AudioExtractionError(err.message)
            if msg.type == Gst.MessageType.EOS:
                return b""

        # The first chunk also works on non-seekable streams. Bound it by
        # decoded frame count rather than relying on a successful stop seek.
        if start_sec > 0:
            ok_dur, raw_dur = pipeline.query_duration(Gst.Format.TIME)
            if ok_dur and raw_dur > 0 and start_sec >= raw_dur / Gst.SECOND:
                return b""
            if not pipeline.seek(
                1.0,
                Gst.Format.TIME,
                Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
                Gst.SeekType.SET,
                round(start_sec * Gst.SECOND),
                Gst.SeekType.SET,
                round(end_sec * Gst.SECOND),
            ):
                raise AudioExtractionError(_("Este stream não permite buscar o trecho solicitado"))

        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise AudioExtractionError(_("Não foi possível abrir o áudio para transcrição"))

        # wavenc rewrites its header at EOS. An appsink would receive that
        # rewrite as extra PCM, so write raw samples into a seekable WAV here.
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setparams((1, _SAMPLE_BYTES, _RATE, 0, "NONE", ""))
            while wav.tell() < max_frames:
                sample = sink.emit("try-pull-sample", poll_timeout())
                if sample is not None:
                    buf = sample.get_buffer()
                    if buf is not None:
                        remaining = (max_frames - wav.tell()) * _SAMPLE_BYTES
                        wav.writeframesraw(buf.extract_dup(0, min(buf.get_size(), remaining)))
                    continue

                msg = bus.pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
                if msg is not None and msg.type == Gst.MessageType.ERROR:
                    err, _dbg = msg.parse_error()
                    raise AudioExtractionError(err.message)
                if msg is not None or sink.get_property("eos"):
                    break

            if not wav.tell():
                return b""
        return output.getvalue()
    finally:
        pipeline.set_state(Gst.State.NULL)
