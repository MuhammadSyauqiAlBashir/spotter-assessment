"""Place-name normalisation shared by the offline station locator (tools/) and the API's location parser.

Kept free of Django imports so tools/build_station_coords.py can use it as a plain script.
"""
import re

SUFFIX = re.compile(
    r"\s+(city and borough|city|town|village|borough|cdp|municipality|plantation|charter township|township|ccd|"
    r"precinct|district|gore|grant|location|purchase|unorganized territory|census subarea|comunidad|zona urbana)$"
)
DIRECTIONS = {"n": "north", "s": "south", "e": "east", "w": "west"}

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky",
    "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire",
    "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
STATE_BY_NAME = {name.lower(): code for code, name in STATES.items()}


def norm(name: str) -> str:
    """Comparable form of a place name: 'St. Louis city' and 'Saint Louis' both become 'stlouis'."""
    s = re.sub(r"\s*\(.*?\)", "", name.lower())
    s = re.sub(r"\b(consolidated|unified|metropolitan) government.*$", "", s).strip()
    for _ in range(2):
        s = SUFFIX.sub("", s).strip()
    words = s.replace(".", " ").split()
    if words and words[0] in DIRECTIONS:
        words[0] = DIRECTIONS[words[0]]
    s = " ".join(words)
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"\bft\b", "fort", s)
    s = re.sub(r"\bmt\b", "mount", s)
    return re.sub(r"[^a-z0-9]", "", s)


def display_name(census_name: str) -> str:
    """'Indianapolis city (balance)' -> 'Indianapolis'."""
    return SUFFIX.sub("", re.sub(r"\s*\(.*?\)", "", census_name)).strip()


def state_code(text: str) -> str | None:
    t = text.strip()
    if t.upper() in STATES:
        return t.upper()
    return STATE_BY_NAME.get(t.lower())
