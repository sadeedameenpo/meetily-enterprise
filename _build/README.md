# Site build

The live site is plain static files at the repo root, served by GitHub Pages.
Everything in `_build/` is the source. GitHub Pages does not serve folders that start with `_`, so this folder never goes live.

## Layout

- `build.py`: the generator. Python 3 standard library only.
- `pages/home.html`: home page body, with a JSON meta block at the top.
- `posts/<slug>.html`: one guide each. A JSON meta block (title, description, FAQ, sources and so on), then the HTML body.

## Rebuild

```sh
python3 _build/build.py
```

This writes `index.html`, `blog/`, `404.html`, `sitemap.xml`, `feed.xml`, `robots.txt` and `llms.txt`.
It stops with ERRORS when a rule fails:

- a citation `[n]` with no matching source;
- a related slug that doesn't exist;
- a forbidden claim;
- too many em dashes.

WARNINGS are for a person to read and decide.

## Cover images

Covers are made with headless Google Chrome and the Inter font:

```sh
COVER_FONT=/path/to/InterVariable.ttf COVER_TMP=/tmp/covers python3 _build/build.py --covers
```

Each cover produces three files in `assets/img/covers/`:

- `<slug>.jpg`, the 1200×630 social card;
- `<slug>.webp`;
- `<slug>-600.webp`, for phones.

The covers need macOS `sips` and `cwebp`.

## Editing a guide

1. Edit `posts/<slug>.html`.
2. Change `updated` in its meta to today's date.
3. Rebuild, and re-run with `--covers` if `cover_title` or `cover_sub` changed.
4. Commit both the source and the generated files.

## IndexNow

`310bfe81e8bde8b438b54fdade8104f8.txt` at the repo root is the IndexNow key. Bing and the other IndexNow engines check it to confirm a URL submission came from this site. Don't delete or rename it. Google doesn't use IndexNow.

After publishing or changing pages, submit only those URLs:

```sh
curl -s -H "Content-Type: application/json" https://api.indexnow.org/indexnow -d '{
  "host": "meetilyenterprise.localplayer.dev",
  "key": "310bfe81e8bde8b438b54fdade8104f8",
  "keyLocation": "https://meetilyenterprise.localplayer.dev/310bfe81e8bde8b438b54fdade8104f8.txt",
  "urlList": ["https://meetilyenterprise.localplayer.dev/blog/<slug>/"]
}'
```
