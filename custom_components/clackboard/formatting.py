"""Turn source data into board text that fits 22 x 6. Free of Home Assistant so it tests on its own."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

COLS, ROWS = 22, 6
_ON_BOARD = re.compile(r"[^A-Z0-9 !@#$()\-+&=;:'\"%,./?°]")


def clean(text: str) -> str:
    """Uppercase, strip accents, and drop anything the board has no flap for."""
    out = []
    for ch in str(text or "").upper().replace("’", "'"):
        out.append(ch if ch == "°" else unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode())
    return _ON_BOARD.sub("", "".join(out))


def wrap(text: str, width: int = COLS) -> list[str]:
    """Word-wrap one line the way the board does, splitting words longer than the width."""
    lines: list[str] = []
    line = ""
    for word in clean(text).split():
        while len(word) > width:
            if line:
                lines.append(line)
                line = ""
            lines.append(word[:width])
            word = word[width:]
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = ""
        line = f"{line} {word}" if line else word
    if line:
        lines.append(line)
    return lines


def fit(*parts: str, max_lines: dict[int, int] | None = None) -> str:
    """Join parts as board lines, wrapping each and dropping what does not fit in six rows.
    max_lines caps how many rows part i may use (e.g. a song title gets two)."""
    out: list[str] = []
    for i, part in enumerate(parts):
        lines = wrap(part)
        if max_lines and i in max_lines:
            lines = lines[: max_lines[i]]
        for ln in lines:
            if len(out) < ROWS:
                out.append(ln)
    return "\n".join(out)


def tidy_title(title: str) -> str:
    """Drop '(Remastered 2011)', '[Live]' and ' - Radio Edit' style suffixes."""
    title = re.sub(r"\s*[(\[].*$", "", title or "")
    return re.sub(r"\s+-\s.*$", "", title).strip()


def now_playing(title: str, artist: str) -> str:
    return fit("NOW PLAYING", tidy_title(title), artist, max_lines={1: 2, 2: 1})


CONDITIONS = {
    "clear-night": "CLEAR", "cloudy": "CLOUDY", "exceptional": "EXTREME WEATHER", "fog": "FOG",
    "hail": "HAIL", "lightning": "LIGHTNING", "lightning-rainy": "THUNDERSTORMS", "partlycloudy": "PARTLY CLOUDY",
    "pouring": "POURING", "rainy": "RAINY", "snowy": "SNOWY", "snowy-rainy": "SLEET", "sunny": "SUNNY",
    "windy": "WINDY", "windy-variant": "WINDY",
}


WEATHER_EMOJI = {
    "clear-night": "🌙", "cloudy": "☁️", "exceptional": "⚠️", "fog": "🌫️", "hail": "🌨️", "lightning": "🌩️",
    "lightning-rainy": "⛈️", "partlycloudy": "⛅", "pouring": "🌧️", "rainy": "🌧️", "snowy": "❄️",
    "snowy-rainy": "🌨️", "sunny": "☀️", "windy": "💨", "windy-variant": "💨",
}
DEFAULT_EMOJI = {"now_playing": "🎵", "calendar": "📅", "sports": "🏆", "quote": "💬", "countdown": "⏳"}


def with_emoji(text: str, emoji: str | None, line: int = 0) -> str:
    """Put an emoji (one tile) and a space before a line, if the line has room for both."""
    lines = text.split("\n")
    if emoji and line < len(lines) and len(lines[line]) + 2 <= COLS:
        lines[line] = f"{emoji} {lines[line]}"
    return "\n".join(lines)


def _n(v: float | None) -> str:
    return "-" if v is None else str(int(round(float(v))))


def weather(title: str, condition: str, temp: float | None, high: float | None, low: float | None,
            wind: float | None, wind_unit: str) -> str:
    parts = [title, CONDITIONS.get(condition, condition.replace("-", " ")), f"NOW {_n(temp)}°"]
    if high is not None or low is not None:
        parts.append(f"HIGH {_n(high)}° LOW {_n(low)}°")
    if wind is not None:
        parts.append(f"WIND {_n(wind)} {wind_unit.replace('/', '/')}")
    return fit(*parts, max_lines={0: 1})


def _clock(t: datetime) -> str:
    return t.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def _day(d: date, today: date) -> str:
    delta = (d - today).days
    if delta == 0:
        return "TODAY"
    if delta == 1:
        return "TOMORROW"
    if 1 < delta < 7:
        return d.strftime("%A")
    return d.strftime("%a %b ") + str(d.day)


def next_event(summary: str, start: datetime | date, today: date) -> str:
    """The next event: what, then when."""
    if isinstance(start, datetime):
        when = f"{_day(start.date(), today)} {_clock(start)}"
    else:
        when = _day(start, today)
    return fit("NEXT UP", summary, when, max_lines={1: 3})


def agenda(events: list[tuple[str, datetime | date]], header: str = "TODAY") -> str:
    """Today's events, one per row, time first; all-day events show without a time."""
    if not events:
        return fit(header, "NOTHING SCHEDULED")
    rows = [header]
    for summary, start in events:
        prefix = _clock(start).replace(" AM", "A").replace(" PM", "P") if isinstance(start, datetime) else ""
        rows.append(wrap(f"{prefix} {summary}" if prefix else summary)[0])
    if len(rows) > ROWS:
        rows = rows[: ROWS - 1] + [f"+{len(events) - (ROWS - 2)} MORE"]
    return "\n".join(rows)


def countdown(name: str, target: date, today: date) -> str | None:
    """Days until the date, or None once it has passed."""
    days = (target - today).days
    if days < 0:
        return None
    when = "TODAY" if days == 0 else "TOMORROW" if days == 1 else f"{days} DAYS"
    return fit(name, when, max_lines={0: 4})


def sports(attrs: dict, state: str) -> str | None:
    """A Team Tracker sensor: the matchup with a score, the clock, or the start time. None when there is no game."""
    state = (state or "").upper()
    if state not in ("PRE", "IN", "POST"):
        return None
    team = attrs.get("team_abbr") or attrs.get("team_name") or "HOME"
    opp = attrs.get("opponent_abbr") or attrs.get("opponent_name") or "AWAY"
    if state == "PRE":
        return fit(f"{team} VS {opp}", attrs.get("kickoff_in") or "UPCOMING", max_lines={1: 2})
    status = "FINAL" if state == "POST" else str(attrs.get("clock") or "LIVE")
    return fit(f"{team} {attrs.get('team_score', '')}", f"{opp} {attrs.get('opponent_score', '')}", status)


def quote(quotes: list[tuple[str, str]], day: date) -> str:
    """The same quote all day, a different one each day."""
    text, author = quotes[day.toordinal() % len(quotes)]
    return fit(text, f"- {author}")
