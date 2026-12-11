#!/usr/bin/env python3
"""Fill blank DVD descriptions from unambiguous TMDb title matches.

Set TMDB_READ_ACCESS_TOKEN, then run:
    python3 fetch_tmdb_descriptions.py

The default is a dry run. Add --apply to write exact, unique matches.
"""

import argparse
import json
import os
import sys
import tempfile
import unicodedata
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API_URL = "https://api.themoviedb.org/3/search/multi"
DEFAULT_DATA_PATH = Path(__file__).resolve().with_name("data.json")


def normalize_title(value):
    normalized = unicodedata.normalize("NFKD", value).casefold()
    return tuple(
        "".join(char for char in normalized if char.isalnum() or char.isspace()).split()
    )


def iter_items(value):
    if isinstance(value, dict):
        if isinstance(value.get("image"), str) and value.get("title"):
            yield value
        for nested in value.values():
            yield from iter_items(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from iter_items(nested)


def search_tmdb(title, token):
    query = urlencode({"query": title, "include_adult": "false", "language": "en-US"})
    request = Request(
        f"{API_URL}?{query}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=20) as response:
            payload = json.load(response)
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"TMDb returned HTTP {error.code}: {detail}") from error
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"Could not reach TMDb: {error}") from error
    except json.JSONDecodeError as error:
        raise RuntimeError("TMDb returned invalid JSON") from error

    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise RuntimeError("TMDb response did not contain a results list")

    matches = {}
    normalized_query = normalize_title(title)
    for result in payload.get("results", []):
        media_type = result.get("media_type")
        if media_type not in {"movie", "tv"}:
            continue

        overview = result.get("overview")
        if not isinstance(overview, str) or not overview.strip():
            continue

        result_titles = (
            result.get("title"),
            result.get("name"),
            result.get("original_title"),
            result.get("original_name"),
        )
        if not any(
            isinstance(candidate, str)
            and candidate
            and normalize_title(candidate) == normalized_query
            for candidate in result_titles
        ):
            continue

        result_id = result.get("id")
        if result_id is not None:
            matches[(media_type, result_id)] = {
                "media_type": media_type,
                "id": result_id,
                "title": next(
                    (candidate for candidate in result_titles if candidate),
                    title,
                ),
                "overview": overview.strip(),
            }

    return list(matches.values())


def save_json(path, data):
    mode = path.stat().st_mode & 0o777
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(data, temporary_file, ensure_ascii=False, indent=2)
            temporary_file.write("\n")
        os.chmod(temporary_path, mode)
        os.replace(temporary_path, path)
    except OSError:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_DATA_PATH,
        help="Path to data.json (defaults to the file beside this script)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write exact, unique TMDb matches to blank description fields",
    )
    args = parser.parse_args()

    token = os.environ.get("TMDB_READ_ACCESS_TOKEN")
    if not token:
        parser.error("set the TMDB_READ_ACCESS_TOKEN environment variable")
    if not args.file.is_file():
        parser.error(f"data file not found: {args.file}")

    try:
        data = json.loads(args.file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        parser.error(f"could not read JSON from {args.file}: {error}")

    pending = [
        item
        for item in iter_items(data)
        if not isinstance(item.get("description"), str)
        or not item["description"].strip()
    ]
    if not pending:
        print("No blank descriptions found.")
        return 0

    token_cache = {}
    updates = []
    ambiguous = []
    unmatched = []

    try:
        for item in pending:
            title = str(item["title"]).strip()
            normalized = normalize_title(title)
            if normalized not in token_cache:
                token_cache[normalized] = search_tmdb(title, token)
            matches = token_cache[normalized]

            if len(matches) == 1:
                updates.append((item, matches[0]))
                print(
                    f"MATCH: {title} -> {matches[0]['title']} "
                    f"({matches[0]['media_type']}, TMDb {matches[0]['id']})"
                )
            elif matches:
                ambiguous.append((title, matches))
                choices = "; ".join(
                    f"{match['title']} ({match['media_type']}, {match['id']})"
                    for match in matches
                )
                print(f"REVIEW: {title} -> {choices}")
            else:
                unmatched.append(title)
                print(f"NO EXACT MATCH: {title}")
    except RuntimeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(
        f"\nSummary: {len(updates)} exact matches, "
        f"{len(ambiguous)} need review, {len(unmatched)} unmatched."
    )
    if not args.apply:
        print("Dry run only; rerun with --apply to save exact matches.")
        return 0

    if not updates:
        print("No descriptions written.")
        return 0

    for item, match in updates:
        item["description"] = match["overview"]
    try:
        save_json(args.file, data)
    except OSError as error:
        print(f"Error writing {args.file}: {error}", file=sys.stderr)
        return 1

    print(f"Saved {len(updates)} descriptions to {args.file}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
