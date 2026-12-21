import importlib.util
import pathlib
import sys
from datetime import date, datetime

_dir = pathlib.Path(__file__).parents[1] / "custom_components" / "clackboard"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"cb_{name}", _dir / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


fmt = _load("formatting")
QUOTES = _load("quotes").QUOTES


def fits(text):
    lines = text.split("\n")
    return len(lines) <= 6 and all(len(ln) <= 22 for ln in lines)


def test_clean_and_wrap():
    assert fmt.clean("Beyoncé – Halo 20°") == "BEYONCE  HALO 20°"
    assert fmt.wrap("the quick brown fox jumps over the lazy dog") == ["THE QUICK BROWN FOX", "JUMPS OVER THE LAZY", "DOG"]
    assert all(len(ln) <= 22 for ln in fmt.wrap("a" * 50))


def test_weather_matches_pauls_script():
    text = fmt.weather("Collingwood", "rainy", 2.4, 5.1, 1.6, 3.2, "km/h")
    assert text == "COLLINGWOOD\nRAINY\nNOW 2°\nHIGH 5° LOW 2°\nWIND 3 KM/H"
    assert fmt.weather("Collingwood", "partlycloudy", 20, None, None, None, "") == "COLLINGWOOD\nPARTLY CLOUDY\nNOW 20°"


def test_now_playing_matches_pauls_automation():
    assert fmt.now_playing("Babydoll (Remastered 2011)", "Jamie Miller") == "NOW PLAYING\nBABYDOLL\nJAMIE MILLER"
    assert fmt.now_playing("Shoop - Radio Edit", "Salt-N-Pepa") == "NOW PLAYING\nSHOOP\nSALT-N-PEPA"
    long = fmt.now_playing("A very long song title that keeps going and going forever", "Some Artist With A Long Name")
    assert fits(long) and long.count("\n") == 4
    assert fmt.now_playing("Circle", "Edie Brickell & New Bohemians") == "NOW PLAYING\nCIRCLE\nEDIE BRICKELL & NEW\nBOHEMIANS"


def test_calendar():
    today = date(2026, 12, 1)
    assert fmt.next_event("Dentist", datetime(2026, 12, 1, 15, 30), today) == "NEXT UP\nDENTIST\nTODAY 3:30 PM"
    assert fmt.next_event("Flight to Toronto", date(2026, 12, 2), today).endswith("TOMORROW")
    assert fmt.next_event("Party", datetime(2026, 12, 25, 18, 0), today).endswith("FRI DEC 25 6 PM")
    agenda = fmt.agenda([(f"Meeting {i}", datetime(2026, 12, 1, 9 + i, 0)) for i in range(8)])
    assert fits(agenda) and agenda.endswith("+4 MORE")
    assert fmt.agenda([]) == "TODAY\nNOTHING SCHEDULED"


def test_countdown():
    today = date(2026, 12, 1)
    assert fmt.countdown("Christmas", date(2026, 12, 25), today) == "CHRISTMAS\n24 DAYS"
    assert fmt.countdown("Christmas", date(2026, 12, 2), today) == "CHRISTMAS\nTOMORROW"
    assert fmt.countdown("Christmas", today, today) == "CHRISTMAS\nTODAY"
    assert fmt.countdown("Christmas", date(2026, 11, 30), today) is None


def test_sports():
    live = {"team_abbr": "TOR", "opponent_abbr": "BOS", "team_score": 3, "opponent_score": 2, "clock": "3rd 12:45"}
    assert fmt.sports(live, "IN") == "TOR 3\nBOS 2\n3RD 12:45"
    assert fmt.sports(live, "POST").endswith("FINAL")
    assert fmt.sports({"team_abbr": "TOR", "opponent_abbr": "BOS", "kickoff_in": "in 2 hours"}, "PRE") == "TOR VS BOS\nIN 2 HOURS"
    assert fmt.sports(live, "NOT_FOUND") is None


def test_every_quote_fits_with_its_author():
    for i, (text, author) in enumerate(QUOTES):
        rendered = fmt.quote(QUOTES, date.fromordinal(i or len(QUOTES)))
        lines = fmt.wrap(text) + fmt.wrap(f"- {author}")
        assert len(lines) <= 6, (text, author)
        assert fits(rendered)


def test_quote_changes_daily():
    assert fmt.quote(QUOTES, date(2026, 12, 1)) != fmt.quote(QUOTES, date(2026, 12, 2))


def test_with_emoji_needs_room():
    assert fmt.with_emoji("NEXT UP\nDENTIST", "📅") == "📅 NEXT UP\nDENTIST"
    assert fmt.with_emoji("NEXT UP\nDENTIST", "📅", line=1) == "NEXT UP\n📅 DENTIST"
    full = "X" * 21
    assert fmt.with_emoji(full, "📅") == full
    assert fmt.with_emoji("A", None) == "A"
