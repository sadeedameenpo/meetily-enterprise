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

5. If the guide has translations, re-export the English text and update each language file (see below). Until you do, the translated page keeps the old text.

## Languages

English stays at the root. Each other language lives under `/<code>/`, for example `/es/` and `/es/blog/<translated-slug>/`.
A language goes live when `locales/<code>/strings.json` exists. The build then adds:

- the language switcher in the header and footer;
- the suggestion bar;
- hreflang links;
- the per-language `feed.xml`;
- sitemap alternates.

Files:

- `i18n.py`: splits each page into text segments with stable ids, and puts translations back in.
- `ui/en.json`: interface text (menus, buttons, labels).
- `locales/<code>/strings.json`: one language's text, keyed by segment id.
- `locales/<code>/regional.json`: optional "In your country" boxes added at the end of some guides.
- `locales/<code>/meetily_paths.json`: which meetily.ai pages exist in that language. Links fall back to English.

Workflow:

```sh
python3 _build/translate.py export source-en.md        # whole site, one "[id] text" line each
python3 _build/translate.py check es es-final.md       # markers, citations, slugs; writes nothing
python3 _build/translate.py import es es-final.md      # writes locales/es/strings.json
python3 _build/translate.py regional es es-regional.md # writes locales/es/regional.json
python3 _build/build.py
COVER_LANGS=es COVER_FONT=... COVER_TMP=... python3 _build/build.py --covers
```

Covers for a language go to `assets/img/covers/<code>/`, and the home card is saved as `assets/img/og-home-<code>.jpg`.
For a script Inter doesn't cover, add `COVER_FONT_EXTRA=<font.ttf>` (e.g. Noto Sans Arabic): Inter draws the Latin text and the extra font the rest. Right-to-left languages get a mirrored layout.
Slugs for Latin-script languages are plain a–z. Other scripts keep the English slug.

## Search engine verification files

`google5f5b45fc7fc54ba4.html` (Google Search Console) and `yandex_21e99df9c4b3cd9b.html` (Yandex Webmaster) at the repo root prove site ownership. The build doesn't touch them and they stay out of the sitemap. Don't delete or rename them, or the console loses verification.

Bing Webmaster Tools is verified by the `msvalidate.01` meta tag in the page head template in `build.py`. It goes out on every page. Don't remove it, or Bing loses verification.

## IndexNow

`310bfe81e8bde8b438b54fdade8104f8.txt` at the repo root is the IndexNow key. Bing and the other IndexNow engines check it to confirm a URL submission came from this site. Don't delete or rename it. Google doesn't use IndexNow.

`.github/workflows/indexnow.yml` does this automatically. When GitHub Pages finishes deploying a commit on `main`, it submits every page whose `index.html` that commit added or changed. To submit the whole sitemap, run the workflow by hand from the Actions tab with **all** ticked.

To submit by hand instead, send only the changed URLs:

```sh
curl -s -H "Content-Type: application/json" https://api.indexnow.org/indexnow -d '{
  "host": "meetilyenterprise.localplayer.dev",
  "key": "310bfe81e8bde8b438b54fdade8104f8",
  "keyLocation": "https://meetilyenterprise.localplayer.dev/310bfe81e8bde8b438b54fdade8104f8.txt",
  "urlList": ["https://meetilyenterprise.localplayer.dev/blog/<slug>/"]
}'
```
