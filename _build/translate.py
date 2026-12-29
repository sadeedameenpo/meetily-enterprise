#!/usr/bin/env python3
"""Export the whole site as one Markdown file for translators, and import a translated file.

  python3 _build/translate.py export OUT.md
      Writes every visible string on the site, one per line: [id] text

  python3 _build/translate.py import es IN.md
      Reads a translated file and writes _build/locales/es/strings.json.
      Fails if an id is unknown or a line breaks the markers.

  python3 _build/translate.py check es IN.md
      Same checks as import, writes nothing.

  python3 _build/translate.py regional es REGIONAL.md
      Turns the "In your country" file into _build/locales/es/regional.json (HTML per guide).
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build  # noqa: E402
import i18n  # noqa: E402

LINE = re.compile(r"^\[([A-Za-z0-9_.\-]+)\] ?(.*)$")

GUIDE = """# Meetily Enterprise Guide: full site text for translation

Source language: English. Built from the site on {today}.
Lines: {count}. Words: about {words:,}.

## How to translate this file

1. Translate only the text after each `[id]`. Never change, delete or reorder the ids.
2. Keep one line per id. Do not add line breaks inside a line.
3. Keep these markers exactly as they are. Move them if the word order needs it:
   - `**bold**` and `*italic*` and `` `code` ``
   - `{{a1}}link text{{/a1}}`, `{{s1}}…{{/s1}}`: translate the words inside, keep the markers
   - `[3]`: a source citation. Keep the number.
   - `{{br}}`: a line break
   - `{{n}}`, `{{title}}`, `{{date}}`, `{{category}}`, `{{month}}`, `{{day}}`, `{{year}}`: filled in by the site
   - `{{b}}…{{/b}}` and `{{a}}…{{/a}}` in interface lines: bold and a link
4. Do not translate: product and company names (Meetily, Otter.ai, Microsoft Teams, Zoom…),
   law and case names when they are proper names (HIPAA, GDPR, BIPA, ECPA), menu paths in
   other products' admin screens unless that product shows them translated, code, file names,
   URLs and prices.
5. `slug` lines are the page address. Use plain a–z letters, digits and hyphens only.
   No accents (á → a, ñ → n, ç → c). Keep it short and keyword-led.
6. `kw` lines are the search phrase people type in your language for that page.
7. Lines starting with `ui.` are buttons, menus and labels. Keep them short.
   `ui.lang.suggest` and `ui.lang.suggest_go` must name YOUR language ("This page is available in Spanish"):
   the bar shows them to readers of your language who land on a page in another language.
8. If a line should stay in English, copy it unchanged.

---
"""


def page_segments():
    """Yield (section_title, [(id, text)]) for the whole site, in reading order."""
    ui = json.load(open(os.path.join(build.SRC, "ui", "en.json"), encoding="utf-8"))
    rows = []
    for k, v in ui.items():
        if k == "months":
            rows += [(f"ui.months.{i + 1}", m) for i, m in enumerate(v)]
        elif k in ("lang_name",):
            continue
        else:
            rows.append((f"ui.{k}", v))
    yield "Interface (menus, buttons, labels, footer)", rows

    meta, body = build.parse_fragment(os.path.join(build.SRC, "pages", "home.html"))
    rows = [("home.title", meta["title"]), ("home.description", meta["description"])]
    rows += [(sid, t) for sid, t, _, _ in i18n.segments(body, "home")]
    yield "Home page", rows

    for p in build.load_posts():
        n = p["post_no"]
        rows = [(f"p{n}.slug", p["slug"])]
        for k in ("title", "seo_title", "description", "dek", "cover_title", "cover_sub"):
            rows.append((f"p{n}.{k}", p[k]))
        rows.append((f"p{n}.kw", p["primary_keyword"]))
        rows += [(f"p{n}.tk.{i + 1}", t) for i, t in enumerate(p["takeaways"])]
        rows += [(sid, t) for sid, t, _, _ in i18n.segments(p["body"], f"p{n}")]
        for i, f in enumerate(p["faq"]):
            rows.append((f"p{n}.faq.{i + 1}.q", f["q"]))
            rows.append((f"p{n}.faq.{i + 1}.a", faq_answer_text(f["a"])))
        yield f"Guide {n}: {p['title']}", rows


def faq_answer_text(a):
    segs = [s for s in i18n.segments(f"<p>{a}</p>", "x") if not s[3].get("attr")]
    return segs[0][1] if segs else a


def export(out):
    sections = list(page_segments())
    count = sum(len(r) for _, r in sections)
    words = sum(len(re.findall(r"\w+", t)) for _, r in sections for _, t in r)
    parts = [GUIDE.format(today=build.TODAY, count=count, words=words)]
    for title, rows in sections:
        parts.append(f"\n## {title}\n")
        parts += [f"[{sid}] {text}" for sid, text in rows]
    open(out, "w", encoding="utf-8").write("\n".join(parts) + "\n")
    print(f"Wrote {out}: {count} lines, about {words:,} words.")


def parse_md(path):
    out, dupes = {}, []
    for ln in open(path, encoding="utf-8"):
        m = LINE.match(ln.rstrip("\n"))
        if m:
            if m.group(1) in out:
                dupes.append(m.group(1))
            out[m.group(1)] = m.group(2).strip()
    return out, dupes


def check(code, path):
    en = {sid: t for _, rows in page_segments() for sid, t in rows}
    tr, dupes = parse_md(path)
    probs = [f"{d}: appears twice" for d in dupes]
    probs += [f"{sid}: not an id in the English file" for sid in tr if sid not in en]
    missing = [sid for sid in en if sid not in tr or not tr[sid]]
    for sid, text in tr.items():
        if sid not in en:
            continue
        e = en[sid]
        if sid.startswith("ui."):
            for ph in set(re.findall(r"\{/?\w+\}", e)):
                if ph not in text:
                    probs.append(f"{sid}: placeholder {ph} missing")
        elif sid.endswith(".slug"):
            if build.LANGS[code]["latin"] and not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", text):
                probs.append(f"{sid}: slug must be plain a-z, digits and hyphens")
        elif ".attr." not in sid:
            probs += i18n.check_markers(e, text, sid)
    return tr, probs, missing


NBSP = "\u00a0"


def typo(code, text):
    """French: no-break space before : ; ! ? and » and after «. Russian: no-break space in thousands
    and before a dash. Code spans are left alone."""
    if code == "ru":
        parts = re.split(r"(`[^`]*`)", text)
        for i in range(0, len(parts), 2):
            p = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", NBSP, parts[i])
            parts[i] = re.sub(r" (?=— )", NBSP, p)
        return "".join(parts)
    if code != "fr":
        return text
    parts = re.split(r"(`[^`]*`)", text)
    for i in range(0, len(parts), 2):
        p = re.sub(r" ([:;!?»])", NBSP + r"\1", parts[i])
        p = re.sub(r"(?<=[\w)])([;!?])(?=\s|$|\{|\[)", NBSP + r"\1", p)
        p = re.sub(r"« ?", "«" + NBSP, p)
        p = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", NBSP, p)
        parts[i] = re.sub(r"(?<!" + NBSP + r")»", NBSP + "»", p)
    return "".join(parts)


def do_import(code, path, write=True):
    tr, probs, missing = check(code, path)
    for p in probs:
        print("PROBLEM", p)
    print(f"{code}: {len(tr)} lines read, {len(missing)} missing, {len(probs)} problems.")
    if missing:
        print("  first missing:", ", ".join(missing[:8]))
    if probs:
        sys.exit(1)
    if not write:
        return
    tr = {k: (v if k.endswith((".slug", ".kw")) else typo(code, v)) for k, v in tr.items()}
    if not build.LANGS[code]["latin"]:
        tr = {k: v for k, v in tr.items() if not k.endswith(".slug")}
    months = [tr.pop(f"ui.months.{i}", None) for i in range(1, 13)]
    if all(months):
        tr["ui.months"] = months
    d = os.path.join(build.SRC, "locales", code)
    os.makedirs(d, exist_ok=True)
    json.dump(tr, open(os.path.join(d, "strings.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    print(f"Wrote {d}/strings.json")


COUNTRY_CODES = {"México": "mx", "España": "es", "Colombia": "co", "Argentina": "ar",
                 "France": "fr", "Maroc": "ma", "Côte d'Ivoire": "ci", "Sénégal": "sn",
                 "Россия": "ru", "Казахстан": "kz", "Беларусь": "by", "Türkiye": "tr", "Kenya": "ke", "Tanzania": "tz", "日本": "jp",
                 "المملكة العربية السعودية": "sa", "مصر": "eg", "الإمارات العربية المتحدة": "ae", "المغرب": "ma", "대한민국": "kr", "中国": "cn"}


def regional(code, path):
    """## p3 / ### Country / text with [n] / Fuentes: numbered list / Verificación: (ignored)."""
    import html as h
    out, cur, country, mode, problems = {}, None, None, None, []
    boxes = {}
    for ln in open(path, encoding="utf-8"):
        ln = ln.rstrip("\n")
        m = re.match(r"^## (p\d+)\s*$", ln)
        if m:
            cur = m.group(1)
            boxes.setdefault(cur, [])
            continue
        m = re.match(r"^### (.+)$", ln)
        if m and cur:
            country = {"name": m.group(1).strip(), "text": [], "src": []}
            boxes[cur].append(country)
            mode = "text"
            continue
        if not country:
            continue
        if re.match(r"^Fuentes:\s*$", ln):
            mode = "src"
        elif re.match(r"^Verificaci[oó]n:\s*$", ln):
            mode = "skip"
        elif mode == "text" and ln.strip():
            country["text"].append(ln.strip())
        elif mode == "src":
            mm = re.match(r"^(\d+)\.\s+(.+)$", ln.strip())
            if mm:
                country["src"].append((mm.group(1), mm.group(2)))
    label = None
    sp = os.path.join(build.SRC, "locales", code, "strings.json")
    if os.path.exists(sp):
        label = json.load(open(sp, encoding="utf-8")).get("ui.region.label")
    label = label or "En su país"
    for pid, countries in boxes.items():
        parts = [f'<h2 id="region-h">{h.escape(label)}</h2>']
        for c in countries:
            cc = COUNTRY_CODES.get(c["name"], re.sub(r"[^a-z]", "", c["name"].lower())[:3])
            text = h.escape(typo(code, " ".join(c["text"])), quote=False)
            nums = set(re.findall(r"\[(\d+)\]", text))
            srcnums = {n for n, _ in c["src"]}
            if nums - srcnums:
                problems.append(f"{pid} {c['name']}: citations without a source: {sorted(nums - srcnums)}")
            text = re.sub(r"\[(\d+)\]", lambda m: f'<a class="ref" href="#rs-{pid}-{cc}-{m.group(1)}">[{m.group(1)}]</a>', text)
            items = []
            for n, src in c["src"]:
                body = h.escape(src, quote=False)

                def link(m):
                    url = m.group(0).rstrip(".,;)")
                    return f'<a href="{url}" target="_blank" rel="noopener">{url}</a>' + m.group(0)[len(url):]

                # one pass, so an archive URL that contains another URL stays one link
                body, found = re.subn(r"https?://[^\s<]+", link, body)
                if not found:
                    problems.append(f"{pid} {c['name']} source {n}: no URL")
                items.append(f'<li id="rs-{pid}-{cc}-{n}">{body}</li>')
            parts.append(f'<h3>{h.escape(c["name"])}</h3><p>{text}</p><ol class="region-src">{"".join(items)}</ol>')
        out[f"{pid}.region.html"] = "".join(parts)
    for p in problems:
        print("PROBLEM", p)
    d = os.path.join(build.SRC, "locales", code)
    os.makedirs(d, exist_ok=True)
    json.dump(out, open(os.path.join(d, "regional.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(f"Wrote {d}/regional.json: {len(out)} boxes, {sum(len(v) for v in boxes.values())} country sections, {len(problems)} problems.")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "export":
        export(sys.argv[2])
    elif len(sys.argv) >= 4 and sys.argv[1] == "regional":
        regional(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 4 and sys.argv[1] in ("import", "check"):
        do_import(sys.argv[2], sys.argv[3], write=sys.argv[1] == "import")
    else:
        print(__doc__)
        sys.exit(2)
