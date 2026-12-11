# Fetching missing descriptions

`fetch_tmdb_descriptions.py` can fill blank `description` fields in `data.json`
from TMDb. It uses the TMDb multi-search API and only accepts a single exact
title match with a non-empty overview. Existing descriptions are never changed;
ambiguous and unmatched titles are reported and skipped.

Obtain a TMDb API Read Access Token, then set it in your shell:

```sh
export TMDB_READ_ACCESS_TOKEN="your-read-access-token"
python3 fetch_tmdb_descriptions.py
```

The first run is a dry run and makes no file changes. Review the matches, then
apply them with:

```sh
python3 fetch_tmdb_descriptions.py --apply
```

The script requires only Python 3 and the standard library. To use another
catalog file, pass `--file path/to/data.json`. Do not commit or share the access
token. Check TMDb's current API terms for your intended use; the site includes
the TMDb attribution notice.

Run the local tests with:

```sh
python3 -m unittest discover -s tests
```
