"""Tests for weekend favorite-artist matching."""

from datetime import date
from pathlib import Path

from src.models import Artist, ArtistSimilarityData, Event, SimilarArtist
from src.weekend_matches import (
    build_favorite_index,
    build_neighbor_index,
    coverage_warning,
    filter_events_by_window,
    find_direct_matches,
    find_graph_hits,
    is_stale,
    match_events,
    newest_events_file,
    normalize_name,
    render_report,
)

FT_STRENGTH = 8.0


def make_event(name: str, event_date: str, artists: list[str]) -> Event:
    return Event(
        name=name,
        ticket_url=f"https://example.com/{name}",
        venue="Elsewhere",
        artists=[Artist(name=a) for a in artists],
        day_marker="Sat",
        event_date=event_date,
    )


def make_similar_map() -> dict[str, ArtistSimilarityData]:
    return {
        "Four Tet": ArtistSimilarityData(
            artist_name="Four Tet",
            similar_artists=(
                SimilarArtist(
                    name="Floating Points", rank=1, relationship_strength=FT_STRENGTH
                ),
            ),
        ),
        "Caribou": ArtistSimilarityData(
            artist_name="Caribou",
            similar_artists=(
                SimilarArtist(name="Four Tet", rank=1, relationship_strength=6.0),
            ),
        ),
    }


class TestNormalizeName:
    def test_case_and_accents(self):
        assert normalize_name("Röyksopp") == normalize_name("royksopp")
        assert normalize_name("BEYONCÉ") == "beyonce"

    def test_ampersand_and_and(self):
        assert normalize_name("Above & Beyond") == normalize_name("Above and Beyond")

    def test_punctuation_and_spacing(self):
        assert normalize_name("  Four  Tet. ") == "four tet"
        assert normalize_name("A.B.C-D") == "abcd"


class TestWindowFilter:
    def test_inclusive_bounds(self):
        events = [
            make_event("thu", "2026-12-03", ["A"]),
            make_event("fri", "2026-12-04", ["A"]),
            make_event("sun", "2026-12-06", ["A"]),
            make_event("mon", "2026-12-07", ["A"]),
        ]
        kept = filter_events_by_window(events, date(2026, 12, 4), date(2026, 12, 6))
        assert [e.name for e in kept] == ["fri", "sun"]

    def test_missing_date_dropped(self):
        event = make_event("x", "2026-12-04", ["A"])
        event.event_date = None
        assert (
            filter_events_by_window([event], date(2026, 12, 4), date(2026, 12, 6)) == []
        )


class TestDirectMatches:
    def test_direct_match_normalized(self):
        index = build_favorite_index(["Above & Beyond", "Four Tet"])
        event = make_event("e", "2026-12-04", ["above and beyond", "Nobody"])
        assert find_direct_matches(event, index) == ("above and beyond",)

    def test_no_match(self):
        index = build_favorite_index(["Four Tet"])
        event = make_event("e", "2026-12-04", ["Nobody"])
        assert find_direct_matches(event, index) == ()


class TestGraphMatches:
    def test_one_hop_names_favorite(self):
        index = build_favorite_index(["Four Tet"])
        neighbors = build_neighbor_index(make_similar_map())
        event = make_event("e", "2026-12-04", ["Floating Points", "Nobody"])
        hits = find_graph_hits(event, index, neighbors)
        assert [(h.artist, h.favorite) for h in hits] == [
            ("Floating Points", "Four Tet")
        ]
        assert hits[0].strength == FT_STRENGTH

    def test_reverse_direction_edge(self):
        index = build_favorite_index(["Caribou"])
        neighbors = build_neighbor_index(make_similar_map())
        event = make_event("e", "2026-12-04", ["Four Tet"])
        hits = find_graph_hits(event, index, neighbors)
        assert [h.favorite for h in hits] == ["Caribou"]

    def test_direct_artist_excluded_from_graph(self):
        index = build_favorite_index(["Four Tet", "Floating Points"])
        neighbors = build_neighbor_index(make_similar_map())
        event = make_event("e", "2026-12-04", ["Floating Points"])
        [match] = match_events([event], index, neighbors)
        assert match.direct == ("Floating Points",)
        assert all(h.artist != "Floating Points" for h in match.graph)


class TestReport:
    def test_report_sections_and_unmatched_count(self):
        index = build_favorite_index(["Four Tet"])
        neighbors = build_neighbor_index(make_similar_map())
        events = [
            make_event("direct", "2026-12-04", ["Four Tet"]),
            make_event("graph", "2026-12-05", ["Floating Points"]),
            make_event("none", "2026-12-06", ["Nobody"]),
        ]
        report = render_report(
            match_events(events, index, neighbors),
            date(2026, 12, 4),
            date(2026, 12, 6),
            "test.json",
        )
        assert report.index("Direct matches (1") < report.index("Graph matches")
        assert "Floating Points ~ Four Tet" in report
        assert "Unmatched events: 1" in report


class TestFiles:
    def test_newest_events_file_by_name_date(self, tmp_path: Path):
        (tmp_path / "edmtrain_events_2026-10-11.json").write_text("{}")
        (tmp_path / "edmtrain_events_2026-12-05.json").write_text("{}")
        (tmp_path / "newsletter_events_2027-01-01.json").write_text("{}")
        assert (
            newest_events_file(tmp_path) == tmp_path / "edmtrain_events_2026-12-05.json"
        )

    def test_newest_events_file_none(self, tmp_path: Path):
        assert newest_events_file(tmp_path) is None

    def test_is_stale(self, tmp_path: Path):
        path = tmp_path / "f.json"
        path.write_text("{}")
        mtime = path.stat().st_mtime
        assert not is_stale(path, now=mtime + 3600)
        assert is_stale(path, now=mtime + 25 * 3600)


class TestCoverageWarning:
    def test_start_before_coverage_warns(self):
        path = Path("edmtrain_events_2026-12-05.json")
        warning = coverage_warning(path, date(2026, 12, 4), date(2026, 12, 6))
        assert warning is not None
        assert "2026-12-04" in warning
        assert "may be missing" in warning

    def test_window_inside_coverage_no_warning(self):
        path = Path("edmtrain_events_2026-12-04.json")
        assert coverage_warning(path, date(2026, 12, 4), date(2026, 12, 6)) is None

    def test_end_beyond_coverage_warns(self):
        path = Path("edmtrain_events_2026-12-04.json")
        assert coverage_warning(path, date(2026, 12, 4), date(2026, 12, 25)) is not None

    def test_warning_rendered_in_report(self):
        report = render_report(
            [], date(2026, 12, 4), date(2026, 12, 6), "x", "WARNING: y"
        )
        assert "WARNING: y" in report
