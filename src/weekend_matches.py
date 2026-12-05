"""Report which artists playing NYC in a date window match the favorites list.

Usage:
    python -m src.weekend_matches --start 2026-12-04 --end 2026-12-06 [--events FILE]
        [--fetch] [--out report.md]

Direct matches compare normalized names against output/my_artists.json. Graph
matches are one-hop neighbors of a favorite in output/similar_artists_map.json
(either direction). Nothing here commits, pushes, or writes large summaries.
"""

import argparse
import logging
import os
import re
import subprocess
import sys
import time
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from src.artist_connection_search import build_strength_lookup, classify_tier
from src.data_loader import load_artist_list, load_events, load_similar_artists_map
from src.edmtrain_api_fetcher import LOOKAHEAD_DAYS
from src.find_event_connections import extract_unique_artists, parse_events_filename
from src.models import (
    TIER_MODERATELY_RELATED_THRESHOLD,
    ArtistSimilarityData,
    Event,
)

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path("output")
FAVORITES_FILE = OUTPUT_DIR / "my_artists.json"
SIMILAR_FILE = OUTPUT_DIR / "similar_artists_map.json"
LOG_FILE = OUTPUT_DIR / "weekend_matches.log"
STALE_SECONDS = 24 * 60 * 60
MAX_VIA_PER_ARTIST = 2
MIN_GRAPH_STRENGTH = TIER_MODERATELY_RELATED_THRESHOLD  # drop distant noise
FETCH_TIMEOUT_SECONDS = 120


@dataclass(frozen=True)
class GraphHit:
    """An event artist that is a one-hop neighbor of a favorite."""

    artist: str
    favorite: str
    strength: float
    tier: str


@dataclass(frozen=True)
class EventMatch:
    """Matching result for one event."""

    event: Event
    direct: tuple[str, ...]  # event-lineup names that equal a favorite
    graph: tuple[GraphHit, ...]


def normalize_name(name: str) -> str:
    """Normalize an artist name: accents, case, '&'/'and', punctuation."""
    stripped = "".join(
        ch
        for ch in unicodedata.normalize("NFKD", name)
        if not unicodedata.combining(ch)
    )
    text = stripped.casefold().replace("&", " and ")
    text = re.sub(r"[^\w\s]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def build_favorite_index(favorites: list[str]) -> dict[str, str]:
    """Map normalized name -> original favorite name (first one wins)."""
    index: dict[str, str] = {}
    for favorite in favorites:
        index.setdefault(normalize_name(favorite), favorite)
    return {key: value for key, value in index.items() if key}


def build_neighbor_index(
    similar_map: dict[str, ArtistSimilarityData],
) -> dict[str, dict[str, float]]:
    """Map normalized name -> {normalized neighbor: best strength}, both directions."""
    lookup = build_strength_lookup(similar_map)
    neighbors: dict[str, dict[str, float]] = {}
    for (source, target), strength in lookup.items():
        src_key, tgt_key = normalize_name(source), normalize_name(target)
        if not src_key or not tgt_key or src_key == tgt_key:
            continue
        for a, b in ((src_key, tgt_key), (tgt_key, src_key)):
            row = neighbors.setdefault(a, {})
            row[b] = max(row.get(b, 0.0), strength)
    return neighbors


def filter_events_by_window(events: list[Event], start: date, end: date) -> list[Event]:
    """Keep events whose event_date falls within [start, end] inclusive."""
    return [
        event
        for event in events
        if event.event_date and start <= date.fromisoformat(event.event_date) <= end
    ]


def find_direct_matches(
    event: Event, favorite_index: dict[str, str]
) -> tuple[str, ...]:
    """Lineup artists whose normalized name equals a favorite's."""
    return tuple(
        artist.name
        for artist in event.artists
        if normalize_name(artist.name) in favorite_index
    )


def find_graph_hits(
    event: Event,
    favorite_index: dict[str, str],
    neighbors: dict[str, dict[str, float]],
    exclude: tuple[str, ...] = (),
) -> tuple[GraphHit, ...]:
    """One-hop favorite neighbors for lineup artists (excluding direct matches)."""
    hits: list[GraphHit] = []
    for artist in event.artists:
        if artist.name in exclude:
            continue
        row = neighbors.get(normalize_name(artist.name), {})
        linked = sorted(
            (
                (fav_key, strength)
                for fav_key, strength in row.items()
                if fav_key in favorite_index and strength >= MIN_GRAPH_STRENGTH
            ),
            key=lambda pair: pair[1],
            reverse=True,
        )[:MAX_VIA_PER_ARTIST]
        hits.extend(
            GraphHit(
                artist=artist.name,
                favorite=favorite_index[fav_key],
                strength=strength,
                tier=classify_tier(strength),
            )
            for fav_key, strength in linked
        )
    return tuple(hits)


def match_events(
    events: list[Event],
    favorite_index: dict[str, str],
    neighbors: dict[str, dict[str, float]],
) -> list[EventMatch]:
    """Compute direct and graph matches for each event."""
    results = []
    for event in events:
        direct = find_direct_matches(event, favorite_index)
        graph = find_graph_hits(event, favorite_index, neighbors, exclude=direct)
        results.append(EventMatch(event=event, direct=direct, graph=graph))
    return results


def _event_when(event: Event) -> str:
    """Date plus day marker and event start/end time when known."""
    parts = [f"{event.event_date} {event.day_marker or ''}".strip()]
    if event.start_time:
        window = event.start_time.strftime("%H:%M")
        if event.end_time:
            window += f"-{event.end_time.strftime('%H:%M')}"
        parts.append(f"event time {window}")
    return ", ".join(parts)


def _event_line(match: EventMatch) -> str:
    event = match.event
    return (
        f"**{event.name}** at {event.venue or 'venue unknown'} "
        f"({_event_when(event)}) [tickets]({event.ticket_url})"
    )


def coverage_warning(path: Path, start: date, end: date) -> str | None:
    """Warn when the window is not fully inside the file's coverage.

    The filename date is the fetch window start (NYC date); coverage runs
    LOOKAHEAD_DAYS beyond it. Unparseable names yield no warning.
    """
    try:
        covered_from = date.fromisoformat(parse_events_filename(path)[1])
    except ValueError:
        return None
    covered_to = covered_from + timedelta(days=LOOKAHEAD_DAYS)
    if start < covered_from:
        return (
            f"WARNING: window starts {start}, but {path.name} only covers "
            f"{covered_from} to {covered_to}; events from {start} to "
            f"{min(end, covered_from - timedelta(days=1))} may be missing "
            "(re-run with --fetch or pass an older --events file)."
        )
    if end > covered_to:
        return (
            f"WARNING: window ends {end}, but {path.name} only covers "
            f"{covered_from} to {covered_to}; later days may be missing."
        )
    return None


def render_report(
    matches: list[EventMatch],
    start: date,
    end: date,
    source: str,
    warning: str | None = None,
) -> str:
    """Compact markdown: direct matches, then graph hits, then unmatched count."""
    direct = sorted(
        (m for m in matches if m.direct), key=lambda m: m.event.event_date or ""
    )
    graph_only = sorted(
        (m for m in matches if not m.direct and m.graph),
        key=lambda m: -max(h.strength for h in m.graph),
    )
    unmatched = len(matches) - len(direct) - len(graph_only)

    lines = [
        f"# Weekend matches {start} to {end}",
        f"Source: {source} | events in window: {len(matches)}",
        *([warning] if warning else []),
        "",
        f"## Direct matches ({len(direct)} events)",
    ]
    lines += [
        f"- {_event_line(m)}\n  - favorites playing: {', '.join(m.direct)}"
        for m in direct
    ] or ["- none"]
    lines += [
        "",
        f"## Graph matches, one hop from a favorite ({len(graph_only)} events)",
    ]
    lines += [
        f"- {_event_line(m)}\n"
        + "\n".join(
            f"  - {h.artist} ~ {h.favorite} ({h.tier}, {h.strength:.1f})"
            for h in m.graph
        )
        for m in graph_only
    ] or ["- none"]
    lines += ["", f"Unmatched events: {unmatched}", ""]
    return "\n".join(lines)


def newest_events_file(output_dir: Path) -> Path | None:
    """Newest edmtrain_events_<date>.json by the date in its name."""
    candidates = [
        (parse_events_filename(path)[1], path)
        for path in output_dir.glob("edmtrain_events_*.json")
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda pair: pair[0])[1]


def is_stale(path: Path, now: float | None = None) -> bool:
    """True when the file was last modified more than 24h ago."""
    current = time.time() if now is None else now
    return current - path.stat().st_mtime > STALE_SECONDS


def _read_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines from a .env file (values never logged)."""
    if not path.exists():
        return {}
    pairs = (
        line.split("=", 1)
        for line in path.read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    return {key.strip(): value.strip().strip("\"'") for key, value in pairs}


def fetch_events() -> None:
    """Run the existing EDMTrain fetcher once, loading the key from .env."""
    env = {**_read_env_file(Path(".env")), **os.environ}
    logger.info("Fetching fresh EDMTrain events")
    subprocess.run(
        [sys.executable, "-m", "src.edmtrain_api_fetcher"],
        check=True,
        env=env,
        capture_output=True,
        timeout=FETCH_TIMEOUT_SECONDS,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Weekend favorite-artist matches")
    parser.add_argument("--start", required=True, type=date.fromisoformat)
    parser.add_argument("--end", required=True, type=date.fromisoformat)
    parser.add_argument("--events", type=Path, default=None)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)
    OUTPUT_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8")],
    )
    if args.end < args.start:
        logger.error("--end is before --start")
        return 1

    if args.fetch:
        fetch_events()

    events_file = args.events or newest_events_file(OUTPUT_DIR)
    if events_file is None:
        logger.error("No edmtrain events file found; use --fetch")
        return 1

    events = filter_events_by_window(load_events(events_file), args.start, args.end)
    favorite_index = build_favorite_index(load_artist_list(FAVORITES_FILE))
    neighbors = build_neighbor_index(load_similar_artists_map(SIMILAR_FILE))
    logger.info(
        "%d events in window, %d unique artists",
        len(events),
        len(extract_unique_artists(events)),
    )

    report = render_report(
        match_events(events, favorite_index, neighbors),
        args.start,
        args.end,
        events_file.name,
        coverage_warning(events_file, args.start, args.end),
    )
    out_path = args.out or OUTPUT_DIR / f"weekend_matches_{args.start}_{args.end}.md"
    out_path.write_text(report, encoding="utf-8")
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
