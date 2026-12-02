"""Time, date, size and speed formatting for the active interface language."""

from __future__ import annotations

import math
import time
from datetime import date, datetime

from ..i18n import N_, _, current_language, ngettext

MONTHS_SHORT = (N_("jan."), N_("fev."), N_("mar."), N_("abr."), N_("mai."), N_("jun."),
                N_("jul."), N_("ago."), N_("set."), N_("out."), N_("nov."), N_("dez."))
WEEKDAYS = (N_("Segunda-feira"), N_("Terça-feira"), N_("Quarta-feira"), N_("Quinta-feira"),
            N_("Sexta-feira"), N_("Sábado"), N_("Domingo"))


def format_clock(seconds: float | None) -> str:
    """0:42, 12:05 or 1:02:03."""
    if seconds is None or seconds != seconds or seconds < 0:  # None, NaN, negative
        seconds = 0
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_remaining(position: float, duration: float) -> str:
    """Remaining time with a leading minus sign, e.g. -23:41."""
    if not duration or duration <= 0:
        return "--:--"
    remaining = max(0.0, duration - max(position, 0.0))
    return "-" + format_clock(math.ceil(remaining))


def format_duration(seconds: float | None) -> str:
    """Human duration: 1h 22min, 45min, 30s."""
    if not seconds or seconds <= 0:
        return ""
    total = int(round(seconds))
    hours, rest = divmod(total, 3600)
    minutes = rest // 60
    if hours and minutes:
        return f"{hours}h {minutes}min"
    if hours:
        return f"{hours}h"
    if minutes:
        return f"{minutes}min"
    return f"{total}s"


def format_time_left(position: float, duration: float) -> str:
    """Faltam 23 min / Faltam 1h 05min / Falta menos de 1 min."""
    if not duration or duration <= 0:
        return ""
    remaining = max(0, int(duration - position))
    if remaining < 60:
        return _("Falta menos de 1 min")
    hours, rest = divmod(remaining, 3600)
    minutes = rest // 60
    if hours:
        return _("Faltam {hours}h {minutes:02d}min").format(hours=hours, minutes=minutes)
    return ngettext("Falta {minutes} min", "Faltam {minutes} min", minutes).format(minutes=minutes)


def _to_date(timestamp: float) -> date:
    return datetime.fromtimestamp(timestamp).date()


def format_date(timestamp: float | None, now: float | None = None) -> str:
    """Hoje, Ontem, Quarta-feira, 25 de set. or 25 de set. de 2024."""
    if not timestamp or timestamp <= 0:
        return ""
    today = _to_date(now if now is not None else time.time())
    day = _to_date(timestamp)
    delta = (today - day).days
    if delta == 0:
        return _("Hoje")
    if delta == 1:
        return _("Ontem")
    if 1 < delta < 7:
        return _(WEEKDAYS[day.weekday()])
    return _format_calendar_date(day, include_year=day.year != today.year)


def _format_calendar_date(day: date, *, include_year: bool) -> str:
    month = _(MONTHS_SHORT[day.month - 1])
    if include_year:
        return _("{day} de {month} de {year}").format(day=day.day, month=month, year=day.year)
    return _("{day} de {month}").format(day=day.day, month=month)


def format_relative(timestamp: float | None, now: float | None = None) -> str:
    """Agora mesmo, Há 5 min, Há 3 h, then the calendar date (Ontem, 25 de set.)."""
    if not timestamp or timestamp <= 0:
        return ""
    now = now if now is not None else time.time()
    elapsed = max(0, int(now - timestamp))
    if elapsed < 60:
        return _("Agora mesmo")
    if elapsed < 3600:
        return _("Há {minutes} min").format(minutes=elapsed // 60)
    if elapsed < 6 * 3600 or _to_date(timestamp) == _to_date(now):
        return _("Há {hours} h").format(hours=elapsed // 3600)
    return format_date(timestamp, now)


def format_long_date(timestamp: float | None) -> str:
    """25 de set. de 2026 (always with the year)."""
    if not timestamp or timestamp <= 0:
        return ""
    return _format_calendar_date(_to_date(timestamp), include_year=True)


def parse_duration(text: str | None) -> int:
    """Parse itunes:duration values: '3723', '62:03', '1:02:03', '3723.5'."""
    if not text:
        return 0
    text = text.strip()
    try:
        if ":" not in text:
            return max(0, int(float(text)))
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(float(part or 0))
        return max(0, total)
    except ValueError:
        return 0


def format_speed(rate: float) -> str:
    """1×, 1,25×, 0,75×."""
    text = f"{rate:.2f}".rstrip("0").rstrip(".")
    return localize_decimal(text) + "×"


def format_size(num_bytes: int | None) -> str:
    """45,2 MB."""
    if not num_bytes or num_bytes <= 0:
        return ""
    units = ("B", "KB", "MB", "GB")
    value = float(num_bytes)
    unit = 0
    while value >= 1000 and unit < len(units) - 1:
        value /= 1000
        unit += 1
    if unit == 0:
        return f"{int(value)} B"
    return localize_decimal(f"{value:.1f}") + f" {units[unit]}"


def localize_decimal(number: str) -> str:
    return number if current_language() == "en" else number.replace(".", ",")
