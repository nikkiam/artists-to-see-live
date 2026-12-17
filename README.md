# Artists to See Live

A Python tool to scrape weekly event emails and extract structured information about music events, including artist names, venues, set times, and ticket URLs.

## Features

- Parse HTML email content to extract event information
- Extract artist names and set times
- Identify venues and event times
- Capture ticket purchase URLs
- Output structured JSON data

## Installation

This project uses [uv](https://github.com/astral-sh/uv) for dependency management.

```bash
# Install dependencies
uv sync

# Install with dev dependencies (for testing)
uv sync --dev
```

## Usage

### Email Scraper

Parse an HTML file and output JSON to stdout:

```bash
uv run python -m src.event_email_scraper path/to/newsletter.html
```

Save the results to a JSON file:

```bash
uv run python -m src.event_email_scraper path/to/newsletter.html --output output/events.json
```

### Music Map Scraper

Scrape similar artist data from music-map.com:

```bash
uv run python -m src.music_map_scraper
```

### Spotify Playlist Extractor

Extract artist names from Spotify playlists:

```bash
uv run python -m src.extract_artists_from_spotify_playlists
```

## Output Format

The tool outputs JSON with the following structure:

```json
{
  "events": [
    {
      "name": "Body Hack",
      "ticket_url": "https://...",
      "venue": "Nowadays",
      "event_time": "8p-4a",
      "day_marker": "Fri",
      "artists": [
        {
          "name": "Armana Khan",
          "set_time": null
        },
        {
          "name": "Archangel",
          "set_time": null
        }
      ],
      "tags": ["fundraiser"]
    }
  ],
  "count": 45
}
```

## Testing

Run the test suite:

```bash
uv run pytest tests/

# With verbose output
uv run pytest tests/ -v
```

**Note:** Test coverage is currently minimal. Future work should expand test coverage to include:
- Bracket pattern extraction edge cases
- Artist parsing with various formats (timed sets, b2b, ellipsis)
- Boundary detection (stopping at advice sections)
- Error handling for malformed HTML

## Known Issues & TODOs

### Artist Name Filtering

The parser currently includes some incorrect entries in the artist list that should be filtered out:

**Issue 1: Venue names appearing as artists**
- Example: "Nowadays" appears as an artist name (line 235 in output) when it's actually the venue
- **TODO:** Add filtering to exclude artist names that match the venue name for that event

**Issue 2: Time patterns appearing as artists**
- Example: "9:30p-3a" appears as an artist name (line 505 in output) when it's actually a time pattern
- **TODO:** Add validation to exclude artist names that match time patterns (using `_is_time_pattern()`)

**Proposed fix:**
```python
# In _parse_metadata() after parsing artists:
# Filter out artists whose names match the venue or look like time patterns
filtered_artists = [
    artist for artist in artists
    if artist.name != venue and not _is_time_pattern(artist.name)
]
```

## Project Structure

```
artists-to-see-live/
├── src/
│   ├── __init__.py
│   ├── event_email_scraper.py  # Email HTML parsing & event extraction
│   ├── music_map_scraper.py            # Music-Map.com similar artist scraper
│   ├── extract_artists_from_spotify_playlists.py  # Spotify playlist extractor
│   └── models.py                       # Event and Artist dataclasses
├── tests/
│   ├── __init__.py
│   └── test_scraper.py                 # Unit tests
├── example_emails/                     # Local-only sample HTML emails (gitignored)
├── output/                             # JSON output directory (gitignored)
└── pyproject.toml                      # Project config & dependencies
```

## Future Roadmap

### Email Fetching (Planned)

Currently, the tool requires HTML files as input. A future enhancement will add automatic email fetching via IMAP:

**Planned features:**
- Connect to email account via IMAP
- Search for weekly event emails by sender/subject
- Fetch emails by date range
- Extract HTML body automatically
- Configuration via environment variables

**Implementation outline:**
```python
# Future email_fetcher.py module
- IMAP connection using imaplib
- Email search and retrieval
- HTML body extraction using email library
- Configuration: .env file with credentials
```

**Configuration (future):**
```bash
# .env file
EMAIL_ADDRESS=your_email@example.com
EMAIL_PASSWORD=your_app_password
IMAP_SERVER=imap.gmail.com
EMAIL_SENDER=sender@example.com
EMAIL_SUBJECT_KEYWORD=weekly events
```

### Other Future Enhancements

- Support for multiple email formats/senders
- Database storage (SQLite/PostgreSQL)
- CSV export option
- Web interface for browsing events
- Calendar export (iCal format)
- Notification system for specific artists/venues

## Contributing

This project was built with Claude Code. See `CLAUDE.md` for development notes.

## License

MIT
