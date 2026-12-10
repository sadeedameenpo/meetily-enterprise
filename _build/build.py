#!/usr/bin/env python3
"""Static site builder for meetilyenterprise.localplayer.dev (stdlib only).

Sources live in _build/ (ignored by GitHub Pages because of the leading underscore):
  _build/pages/home.html   home page body fragment (JSON meta comment + HTML)
  _build/posts/<slug>.html blog post fragments (JSON meta comment + HTML)

Run:  python3 _build/build.py            # build HTML, feeds, sitemap, llms.txt
      python3 _build/build.py --covers   # also render cover images (needs Chrome, cwebp, sips)
"""
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "_build")
SITE = "https://meetilyenterprise.localplayer.dev"
SITE_NAME = "Meetily Enterprise Guide"
LOGO = "https://meetily.ai/icon_512x512@2x.png"
CSS_VERSION = "20261210"
TODAY = "2026-12-10"

MEETILY_HOSTS = {"meetily.ai", "www.meetily.ai", "docs.meetily.ai"}
# Vendors this site compares. Links to them are allowed only as citations and never pass link equity.
COMPETITOR_HOSTS = (
    "otter.ai", "fireflies.ai", "read.ai", "granola.ai", "granola.so", "fathom.video", "fathom.ai",
    "meetjamie.ai", "jamie.ai", "tldv.io", "hyprnote.com", "anarlog", "zoom.us", "zoom.com",
    "microsoft.com", "office.com", "google.com", "workspace.google.com", "support.google.com",
    "fellow.app", "fellow.ai", "avoma.com", "sembly.ai", "notta.ai", "krisp.ai", "tactiq.io",
    "supernormal.com", "circleback.ai", "bluedothq.com", "meetgeek.ai", "gong.io", "chorus.ai",
    "notion.so", "notion.com", "anthropic.com", "claude.ai", "openai.com", "talat.app",
)

CATEGORIES = [
    ("IT & Security", "it-security", "Admin playbooks, bot controls and security reviews for IT and InfoSec teams."),
    ("Compliance & Legal", "compliance-legal", "HIPAA, GDPR, consent law, privilege and record-keeping, explained with sources."),
    ("Comparisons", "comparisons", "Side-by-side facts on AI note takers, with the date each fact was checked."),
    ("How-to", "how-to", "Step-by-step guides for removing bots and setting up meeting notes properly."),
    ("Architecture", "architecture", "How local transcription, self-hosting and integrations actually work."),
]

NAV = [("Why Meetily", "why"), ("Compare", "compare"), ("Deployment", "deployment"),
       ("Who it's for", "industries"), ("FAQ", "faq")]

errors, warnings = [], []


def esc(s):
    return html.escape(str(s), quote=True)


def slugify(text):
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).lower()
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    return re.sub(r"[\s-]+", "-", text).strip("-")[:70]


def parse_fragment(path):
    raw = open(path, encoding="utf-8").read()
    m = re.match(r"\s*<!--meta\s*(\{.*?\})\s*-->\s*(.*)$", raw, re.S)
    if not m:
        raise ValueError(f"{path}: missing <!--meta {{...}} --> header")
    try:
        meta = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        raise ValueError(f"{path}: bad meta JSON: {e}")
    return meta, m.group(2).strip()


def is_competitor(host):
    host = host.lower()
    return any(host == c or host.endswith("." + c) or c in host for c in COMPETITOR_HOSTS)


def fix_links(body, page):
    """Normalise external link attributes: meetily = followed backlink, competitors = nofollow."""
    def repl(m):
        tag = m.group(0)
        href = re.search(r'href="([^"]+)"', tag)
        if not href:
            return tag
        url = href.group(1)
        if not url.startswith("http"):
            return tag
        host = urlparse(url).netloc.lower()
        tag = re.sub(r'\s(rel|target)="[^"]*"', "", tag)
        if host in MEETILY_HOSTS:
            rel = "noopener"
        elif is_competitor(host):
            rel = "nofollow noopener"
        else:
            rel = "noopener"
        return tag[:-1] + f' target="_blank" rel="{rel}">'
    return re.sub(r"<a\s[^>]*>", repl, body)


def add_heading_ids(body):
    toc, seen = [], set()

    def repl(m):
        level, attrs, inner = m.group(1), m.group(2) or "", m.group(3)
        idm = re.search(r'id="([^"]+)"', attrs)
        hid = idm.group(1) if idm else slugify(inner)
        base, n = hid, 2
        while hid in seen:
            hid = f"{base}-{n}"
            n += 1
        seen.add(hid)
        if level == "2":
            toc.append((hid, re.sub(r"<[^>]+>", "", inner)))
        attrs = re.sub(r'\sid="[^"]*"', "", attrs)
        return f'<h{level}{attrs} id="{hid}">{inner}</h{level}>'
    body = re.sub(r"<h([23])(\s[^>]*)?>(.*?)</h\1>", repl, body, flags=re.S)
    return body, toc


def word_count(fragment):
    text = re.sub(r"<svg.*?</svg>", " ", fragment, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’.-]*", html.unescape(text)))


def fmt_date(iso):
    d = dt.date.fromisoformat(iso)
    return d.strftime("%B %-d, %Y")


# ---------------------------------------------------------------- layout pieces

def header(on_home=False, current=None):
    links = []
    for label, anchor in NAV[:4]:
        href = f"#{anchor}" if on_home else f"/#{anchor}"
        links.append(f'<a href="{href}">{label}</a>')
    cur = ' aria-current="page"' if current == "blog" else ""
    links.append(f'<a class="keep" href="/blog/"{cur}>Guides</a>')
    links.append(f'<a href="{"#faq" if on_home else "/#faq"}">FAQ</a>')
    return f'''<a class="skip" href="#main">Skip to content</a>
<header class="wrap nav">
  <a class="brand" href="/" aria-label="{SITE_NAME} home"><img class="mark" src="{LOGO}" alt="" width="34" height="34"> meetily <span class="brand-sub">enterprise guide</span></a>
  <nav class="navlinks" aria-label="Main navigation">
    {"".join(links)}
    <a class="btn small" href="https://meetily.ai/enterprise" target="_blank" rel="noopener">Talk to Meetily ↗</a>
  </nav>
</header>'''


def footer():
    cats = "".join(f'<li><a href="/blog/#{c[1]}">{c[0]}</a></li>' for c in CATEGORIES)
    return f'''<div class="footer-wrap"><footer class="wrap footer full">
 <div class="footer-cols">
  <div><h2>Guides</h2><ul><li><a href="/blog/">All guides</a></li>{cats}</ul></div>
  <div><h2>This page</h2><ul><li><a href="/#compare">Comparison</a></li><li><a href="/#pilot">30-day pilot</a></li><li><a href="/#faq">FAQ</a></li><li><a href="/feed.xml">RSS feed</a></li></ul></div>
  <div><h2>Official Meetily</h2><ul><li><a href="https://meetily.ai/" target="_blank" rel="noopener">Meetily website ↗</a></li><li><a href="https://meetily.ai/enterprise" target="_blank" rel="noopener">Meetily Enterprise ↗</a></li><li><a href="https://meetily.ai/pricing" target="_blank" rel="noopener">Pricing ↗</a></li><li><a href="https://meetily.ai/security" target="_blank" rel="noopener">Security ↗</a></li><li><a href="https://meetily.ai/privacy" target="_blank" rel="noopener">Privacy ↗</a></li></ul></div>
 </div>
 <p class="footer-note"><strong>About this site.</strong> {SITE_NAME} is an unofficial resource, not the official Meetily website. It is maintained by a member of the Meetily team, so read comparisons with that in mind. Facts about other products come from their public documentation and court records, with the date each was checked. Licensing, pricing, contracts and SLAs are handled only on <a class="link" href="https://meetily.ai/enterprise" target="_blank" rel="noopener">meetily.ai</a>. Product names belong to their owners.</p>
 <span style="font-size:.8rem;color:#7d7491">© 2026 {SITE_NAME}</span>
</footer></div>'''


def iso(d):
    return d if "T" in d else d + "T09:00:00+00:00"


def head(title, description, canonical, og_image, og_type="website", extra="", schema=None, robots="index,follow,max-image-preview:large"):
    ld = ""
    if schema:
        ld = '<script type="application/ld+json">' + json.dumps(schema, ensure_ascii=False, separators=(",", ":")) + "</script>"
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{canonical}">
<meta name="robots" content="{robots}">
<link rel="icon" type="image/png" sizes="1024x1024" href="{LOGO}">
<link rel="apple-touch-icon" href="{LOGO}">
<link rel="alternate" type="application/rss+xml" title="{SITE_NAME}" href="{SITE}/feed.xml">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{og_image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(title)}">
<meta name="twitter:image:alt" content="{esc(title)}">
<meta property="og:locale" content="en_US">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(description)}">
<meta name="twitter:image" content="{og_image}">
{extra}<link rel="stylesheet" href="/assets/css/site.css?v={CSS_VERSION}">
{ld}
</head>'''


def org_node():
    return {"@type": "Organization", "@id": f"{SITE}/#org", "name": SITE_NAME, "url": f"{SITE}/",
            "logo": {"@type": "ImageObject", "url": LOGO, "width": 1024, "height": 1024}}


def meetily_node():
    return {"@type": "SoftwareApplication", "@id": f"{SITE}/#meetily", "name": "Meetily",
            "url": "https://meetily.ai/", "applicationCategory": "BusinessApplication", "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD", "description": "Community Edition: free, MIT open source"},
            "operatingSystem": "Windows, macOS, Linux",
            "sameAs": ["https://meetily.ai/", "https://github.com/Zackriya-Solutions/meetily"],
            "publisher": {"@type": "Organization", "name": "Zackriya Solutions", "url": "https://www.zackriya.com/"}}


def post_card(p, heading="h3"):
    return f'''<a class="post-card" href="/blog/{p["slug"]}/">
 <img src="/assets/img/covers/{p["slug"]}-600.webp" alt="" width="600" height="315" loading="lazy" decoding="async">
 <div class="pc-body"><span class="pc-cat">{esc(p["category"])}</span><{heading}>{esc(p["title"])}</{heading}><p>{esc(p["dek"])}</p></div>
</a>'''


# ---------------------------------------------------------------- posts

REQUIRED = ["slug", "title", "seo_title", "description", "dek", "cover_title", "cover_sub", "cover_motif",
            "category", "primary_keyword", "takeaways", "faq", "sources", "related", "published", "updated"]


def load_posts():
    posts = []
    pdir = os.path.join(SRC, "posts")
    for fn in sorted(os.listdir(pdir)):
        if not fn.endswith(".html"):
            continue
        meta, body = parse_fragment(os.path.join(pdir, fn))
        for k in REQUIRED:
            if k not in meta:
                errors.append(f"{fn}: missing meta field {k}")
        if meta.get("slug") + ".html" != fn:
            errors.append(f"{fn}: slug {meta.get('slug')} does not match filename")
        if meta.get("category") not in [c[0] for c in CATEGORIES]:
            errors.append(f"{fn}: unknown category {meta.get('category')}")
        meta["body"] = body
        posts.append(meta)
    posts.sort(key=lambda p: (p.get("post_no", 99)))
    return posts


def validate_post(p, slugs):
    fn = p["slug"]
    body = p["body"]
    ids = {s["id"] for s in p["sources"]}
    used = {int(x) for x in re.findall(r'href="#src-(\d+)"', body)}
    for s in p.get("faq", []):
        used |= {int(x) for x in re.findall(r'href="#src-(\d+)"', s["a"])}
    if used - ids:
        errors.append(f"{fn}: citations without source entries: {sorted(used - ids)}")
    if ids - used:
        warnings.append(f"{fn}: sources never cited in body: {sorted(ids - used)}")
    for r in p["related"]:
        if r not in slugs:
            errors.append(f"{fn}: related slug not found: {r}")
    for href in re.findall(r'href="(/blog/[^"#]*)', body):
        s = href.strip("/").split("/")[-1]
        if href != "/blog/" and s not in slugs:
            errors.append(f"{fn}: internal link to unknown post {href}")
    for bad in ["<h1", "<script", "style=", "<html", "<head"]:
        if bad in body:
            errors.append(f"{fn}: forbidden markup {bad!r}")
    dashes = body.count("—") + sum(f["a"].count("—") for f in p["faq"])
    if dashes > 3:
        warnings.append(f"{fn}: {dashes} em dashes")
    if len(p["seo_title"]) > 65:
        warnings.append(f"{fn}: seo_title {len(p['seo_title'])} chars")
    if not 70 <= len(p["description"]) <= 160:
        warnings.append(f"{fn}: description {len(p['description'])} chars")
    banned = r"\b(seamless(ly)?|robust|game-chang\w+|cutting-edge|revolutionar\w+|unlock(s|ing)?|empower\w*|elevat\w+|leverag(e|es|ing)|delve)\b"
    for m in set(re.findall(banned, re.sub(r"<[^>]+>", " ", body), re.I)):
        warnings.append(f"{fn}: banned word '{m[0] if isinstance(m, tuple) else m}'")
    for m in re.findall(r"\b(SSO|SAML|single sign-on)\b", body):
        warnings.append(f"{fn}: mentions {m}; confirm it is not claimed for Meetily")
    for m in re.findall(r"HIPAA certified|GDPR certified|SOC 2 certified|100% private", body, re.I):
        errors.append(f"{fn}: forbidden claim '{m}'")
    for m in re.findall(r"(?<![-\w])Hosted AI\b", body):
        errors.append(f"{fn}: forbidden claim '{m}' (deprecated Meetily option)")


def render_post(p, by_slug):
    slug = p["slug"]
    url = f"{SITE}/blog/{slug}/"
    body, toc = add_heading_ids(p["body"])
    body = fix_links(body, slug)
    words = word_count(body)
    minutes = max(3, round(words / 230))
    p["words"], p["minutes"] = words, minutes
    cover_jpg = f"{SITE}/assets/img/covers/{slug}.jpg"

    takeaways = "".join(f"<li>{esc(t)}</li>" for t in p["takeaways"])
    toc_items = "".join(f'<li><a href="#{i}">{esc(t)}</a></li>' for i, t in toc)
    toc_items += '<li><a href="#faq">FAQ</a></li><li><a href="#sources">Sources</a></li>'
    faq_html = "".join(f"<details><summary>{esc(f['q'])}</summary><p>{fix_links(f['a'], slug)}</p></details>" for f in p["faq"])
    src_items = []
    for s in sorted(p["sources"], key=lambda s: s["id"]):
        host = urlparse(s["url"]).netloc.lower()
        rel = "nofollow noopener" if (s.get("competitor") or is_competitor(host)) and host not in MEETILY_HOSTS else "noopener"
        date = f", {esc(s['date'])}" if s.get("date") else ""
        src_items.append(f'<li id="src-{s["id"]}">{esc(s["publisher"])}, <a href="{esc(s["url"])}" target="_blank" rel="{rel}">{esc(s["title"])}</a>{date}. Accessed {fmt_date(s.get("accessed", TODAY))}.</li>')
    related = "".join(post_card(by_slug[r]) for r in p["related"] if r in by_slug)

    faq_ld = {"@type": "FAQPage", "@id": f"{url}#faq", "mainEntity": [
        {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"<[^>]+>", "", f["a"])}}
        for f in p["faq"]]}
    schema = {"@context": "https://schema.org", "@graph": [
        {"@type": "BlogPosting", "@id": f"{url}#article", "headline": p["title"], "description": p["description"],
         "image": {"@type": "ImageObject", "url": cover_jpg, "width": 1200, "height": 630},
         "datePublished": iso(p["published"]), "dateModified": iso(p["updated"]), "inLanguage": "en-US",
         "author": {"@id": f"{SITE}/#org"}, "publisher": {"@id": f"{SITE}/#org"},
         "mainEntityOfPage": url, "url": url, "articleSection": p["category"], "wordCount": words,
         "keywords": ", ".join([p["primary_keyword"]] + p.get("secondary_keywords", [])),
         "isPartOf": {"@type": "WebSite", "@id": f"{SITE}/#website", "name": SITE_NAME, "url": f"{SITE}/"},
         "citation": [s["url"] for s in p["sources"]]},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE}/"},
            {"@type": "ListItem", "position": 2, "name": "Guides", "item": f"{SITE}/blog/"},
            {"@type": "ListItem", "position": 3, "name": p["title"], "item": url}]},
        faq_ld, org_node()]}
    extra = (f'<meta property="article:published_time" content="{iso(p["published"])}">\n'
             f'<meta property="article:modified_time" content="{iso(p["updated"])}">\n'
             f'<meta property="article:section" content="{esc(p["category"])}">\n'
             f'<link rel="preload" as="image" href="/assets/img/covers/{slug}.webp" imagesrcset="/assets/img/covers/{slug}-600.webp 600w, /assets/img/covers/{slug}.webp 1200w" imagesizes="(max-width: 860px) 100vw, 860px" fetchpriority="high">\n')
    updated = ""
    if p["updated"] != p["published"]:
        updated = f'<span>Updated <time datetime="{p["updated"]}">{fmt_date(p["updated"])}</time></span>'
    page = head(p["seo_title"], p["description"], url, cover_jpg, "article", extra, schema) + f'''
<body>
{header(current="blog")}
<main id="main">
<div class="wrap">
 <nav class="crumbs" aria-label="Breadcrumb"><ol><li><a href="/">Home</a></li><li><a href="/blog/">Guides</a></li><li><a href="/blog/#{dict((c[0], c[1]) for c in CATEGORIES)[p["category"]]}">{esc(p["category"])}</a></li></ol></nav>
 <header class="post-head">
  <div class="kicker">{esc(p["category"])}</div>
  <h1>{esc(p["title"])}</h1>
  <p class="dek">{esc(p["dek"])}</p>
  <div class="post-meta"><span>By the {SITE_NAME} editors</span><span>Published <time datetime="{p["published"]}">{fmt_date(p["published"])}</time></span>{updated}<span>{minutes} min read</span><span>{len(p["sources"])} sources</span></div>
 </header>
 <figure class="cover"><img src="/assets/img/covers/{slug}.webp" srcset="/assets/img/covers/{slug}-600.webp 600w, /assets/img/covers/{slug}.webp 1200w" sizes="(max-width: 860px) 100vw, 860px" alt="Cover: {esc(p["cover_title"])}" width="1200" height="630" fetchpriority="high" decoding="async"></figure>
 <div class="post-layout">
  <article class="prose">
   <section class="takeaways" aria-labelledby="kt"><h2 id="kt">Key takeaways</h2><ul>{takeaways}</ul></section>
   <details class="toc-mobile"><summary>On this page</summary><ol>{toc_items}</ol></details>
   {body}
   <section class="post-section" aria-labelledby="faq"><h2 id="faq">Frequently asked questions</h2><div class="faq">{faq_html}</div></section>
   <section class="post-section sources" aria-labelledby="sources"><h2 id="sources">Sources</h2><ol>{"".join(src_items)}</ol></section>
   <section class="post-section"><p class="disclosure"><strong>Disclosure.</strong> This guide is published on an unofficial site maintained by a member of the Meetily team. Facts about other products come from their own public pages, checked on the dates shown in the sources. If something has changed, the vendor's current documentation wins.</p></section>
  </article>
  <aside class="toc" aria-label="On this page"><h2>On this page</h2><ol>{toc_items}</ol></aside>
 </div>
</div>
<section class="wrap related" aria-labelledby="rel"><h2 id="rel">Related guides</h2><div class="post-grid">{related}</div></section>
<section class="section"><div class="wrap"><div class="cta"><div class="eyebrow" style="background:#ffffff12;border-color:#66558d;color:#e2d9ff">MEETILY ENTERPRISE</div><h2>Meeting notes without a bot, on infrastructure you control.</h2><p>Meetily records on each user's computer and can run fully inside your network. Talk to the Meetily team about a self-hosted pilot, or try the free Community Edition first.</p><div class="cta-links"><a class="btn" href="https://meetily.ai/enterprise" target="_blank" rel="noopener">Scope an Enterprise pilot ↗</a><a class="btn secondary" href="https://meetily.ai/downloads" target="_blank" rel="noopener">Download Community (free) ↗</a></div></div></div></section>
</main>
{footer()}
</body>
</html>
'''
    write(f"blog/{slug}/index.html", page)


# ---------------------------------------------------------------- other pages

def render_home(posts):
    meta, body = parse_fragment(os.path.join(SRC, "pages", "home.html"))
    featured = [p for p in posts if p["slug"] in meta["featured"]]
    featured.sort(key=lambda p: meta["featured"].index(p["slug"]))
    body = body.replace("<!--FEATURED-->", "".join(post_card(p) for p in featured))
    body = fix_links(body, "home")
    url = f"{SITE}/"
    faq = []
    for q, a in re.findall(r"<details><summary>(.*?)</summary><p>(.*?)</p></details>", body, re.S):
        faq.append({"@type": "Question", "name": html.unescape(re.sub(r"<[^>]+>", "", q)),
                    "acceptedAnswer": {"@type": "Answer", "text": html.unescape(re.sub(r"<[^>]+>", "", a)).strip()}})
    schema = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "@id": f"{SITE}/#website", "name": SITE_NAME, "url": url, "inLanguage": "en-US",
         "publisher": {"@id": f"{SITE}/#org"}, "about": {"@id": f"{SITE}/#meetily"}},
        {"@type": "WebPage", "@id": f"{url}#webpage", "url": url, "name": meta["title"], "description": meta["description"],
         "isPartOf": {"@id": f"{SITE}/#website"}, "about": {"@id": f"{SITE}/#meetily"}, "dateModified": TODAY},
        {"@type": "FAQPage", "@id": f"{url}#faq", "mainEntity": faq},
        org_node(), meetily_node()]}
    page = head(meta["title"], meta["description"], url, f"{SITE}/assets/img/og-home.jpg", schema=schema) + f'''
<body>
{header(on_home=True)}
<main id="main">
{body}
</main>
{footer()}
</body>
</html>
'''
    write("index.html", page)


def render_blog_index(posts):
    url = f"{SITE}/blog/"
    blocks = []
    for name, anchor, desc in CATEGORIES:
        items = [p for p in posts if p["category"] == name]
        if not items:
            continue
        blocks.append(f'<section class="cat-block" id="{anchor}" aria-labelledby="h-{anchor}"><h2 id="h-{anchor}">{esc(name)}</h2><p>{esc(desc)}</p><div class="post-grid">{"".join(post_card(p) for p in items)}</div></section>')
    cats = "".join(f'<a href="#{c[1]}">{c[0]}</a>' for c in CATEGORIES if any(p["category"] == c[0] for p in posts))
    title = "Guides for evaluating AI meeting note takers | Meetily Enterprise Guide"
    desc = "Sourced guides for IT, security and compliance teams: removing meeting bots, HIPAA and GDPR checks, lawsuits, on-premise options and fair comparisons."
    schema = {"@context": "https://schema.org", "@graph": [
        {"@type": "CollectionPage", "@id": f"{url}#page", "url": url, "name": "Guides", "description": desc,
         "isPartOf": {"@type": "WebSite", "@id": f"{SITE}/#website", "name": SITE_NAME, "url": f"{SITE}/"},
         "mainEntity": {"@type": "ItemList", "itemListElement": [
             {"@type": "ListItem", "position": i + 1, "url": f"{SITE}/blog/{p['slug']}/", "name": p["title"]} for i, p in enumerate(posts)]}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE}/"},
            {"@type": "ListItem", "position": 2, "name": "Guides", "item": url}]},
        org_node()]}
    page = head(title, desc, url, f"{SITE}/assets/img/og-home.jpg", schema=schema) + f'''
<body>
{header(current="blog")}
<main id="main">
<div class="wrap">
 <nav class="crumbs" aria-label="Breadcrumb"><ol><li><a href="/">Home</a></li><li>Guides</li></ol></nav>
 <header class="page-head">
  <div class="kicker">Guides</div>
  <h1>Evaluate AI meeting note takers with facts, not badges.</h1>
  <p>{len(posts)} guides for IT, security, legal and compliance teams. Every vendor fact links to its source and the date we checked it. Competitors are named plainly, including where they are the better fit.</p>
  <nav class="cat-nav" aria-label="Guide categories">{cats}</nav>
 </header>
 {"".join(blocks)}
</div>
<section class="section"><div class="wrap"><div class="cta"><h2>Ready to test it on your own network?</h2><p>Meetily Enterprise runs inside your perimeter. Start with the free Community Edition on a few laptops, then scope a pilot.</p><div class="cta-links"><a class="btn" href="https://meetily.ai/enterprise" target="_blank" rel="noopener">Talk to Meetily ↗</a><a class="btn secondary" href="https://meetily.ai/downloads" target="_blank" rel="noopener">Download Community (free) ↗</a></div></div></div></section>
</main>
{footer()}
</body>
</html>
'''
    write("blog/index.html", page)


def render_404():
    page = head("Page not found | " + SITE_NAME, "This page does not exist. Browse the guides or go back to the home page.",
                f"{SITE}/404.html", f"{SITE}/assets/img/og-home.jpg", robots="noindex,follow") + f'''
<body>
{header()}
<main id="main"><div class="wrap notfound"><div class="kicker">404</div><h1>That page isn't here.</h1><p class="dek" style="margin:0 auto 24px">It may have moved. The guides are a good place to start.</p><a class="btn" href="/blog/">Browse all guides</a></div></main>
{footer()}
</body>
</html>
'''
    write("404.html", page)


def render_feeds(posts):
    def rfc822(iso):
        return dt.datetime.fromisoformat(iso).strftime("%a, %d %b %Y 09:00:00 +0000")
    items = "".join(f'''<item><title>{esc(p["title"])}</title><link>{SITE}/blog/{p["slug"]}/</link><guid isPermaLink="true">{SITE}/blog/{p["slug"]}/</guid><pubDate>{rfc822(p["published"])}</pubDate><category>{esc(p["category"])}</category><description>{esc(p["description"])}</description></item>''' for p in posts)
    write("feed.xml", f'''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>{SITE_NAME}</title><link>{SITE}/</link><atom:link href="{SITE}/feed.xml" rel="self" type="application/rss+xml"/><description>Sourced guides for evaluating AI meeting note takers in regulated and security-conscious organizations.</description><language>en-us</language><lastBuildDate>{rfc822(TODAY)}</lastBuildDate>{items}</channel></rss>
''')
    urls = [(f"{SITE}/", TODAY), (f"{SITE}/blog/", TODAY)] + [(f"{SITE}/blog/{p['slug']}/", p["updated"]) for p in posts]
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
          "".join(f"<url><loc>{u}</loc><lastmod>{d}</lastmod></url>\n" for u, d in urls) + "</urlset>\n")
    write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n")
    lines = [f"# {SITE_NAME}", "",
             "> Unofficial, source-linked guides for IT, security, legal and compliance teams evaluating AI meeting note takers, "
             "with a focus on Meetily Enterprise (self-hosted, bot-free meeting transcription by Zackriya Solutions). "
             "Maintained by a member of the Meetily team. Official product information: https://meetily.ai/enterprise", "",
             "Key facts about Meetily (checked 10 Dec 2026):",
             "- No bot joins the call: Meetily records system audio and microphone on the user's computer.",
             "- Community Edition: free, MIT open source, Windows, macOS, Linux (x64). Local transcription (Whisper, Parakeet).",
             "- Pro: $10/user/month billed annually (early-bird price; regular $25/month), Windows and macOS; adds speaker identification, custom templates, PDF/DOCX export, MCP server, CLI, local API, signed webhooks.",
             "- Enterprise: custom pricing; self-hosted on-premise, in your cloud or EU data centers; air-gapped option; admin dashboard, RBAC, retention policies, audit log viewer, LDAP/Active Directory; HIPAA BAA on request; controls mapped to ISO 27001 and SOC 2 with no certification held.",
             "- Audio stays on the device when transcription runs locally (the default). If a cloud summary provider is chosen with the user's own key, transcript text (not audio) goes to that provider.",
             "", "## Pages", f"- [Home: Meetily Enterprise evaluation guide]({SITE}/): comparison matrix, deployment, consent, pilot plan, FAQ",
             f"- [All guides]({SITE}/blog/)", ""]
    for name, _, _ in CATEGORIES:
        items = [p for p in posts if p["category"] == name]
        if items:
            lines.append(f"## {name}")
            lines += [f"- [{p['title']}]({SITE}/blog/{p['slug']}/): {p['description']}" for p in items]
            lines.append("")
    write("llms.txt", "\n".join(lines))


# ---------------------------------------------------------------- covers

MOTIFS = {
 "bot-off": '<rect x="70" y="80" width="220" height="180" rx="34" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="6"/><rect x="164" y="40" width="32" height="44" rx="10" fill="#6d4ae0"/><circle cx="135" cy="160" r="20" fill="#6d4ae0"/><circle cx="225" cy="160" r="20" fill="#6d4ae0"/><rect x="130" y="208" width="100" height="14" rx="7" fill="#b9a8ff"/><circle cx="180" cy="170" r="150" fill="none" stroke="#b45309" stroke-width="14"/><line x1="74" y1="64" x2="286" y2="276" stroke="#b45309" stroke-width="14" stroke-linecap="round"/>',
 "shield": '<path d="M180 30 L300 78 V170 C300 250 248 300 180 330 C112 300 60 250 60 170 V78 Z" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="7"/><path d="M128 178 L166 216 L236 140" fill="none" stroke="#168b70" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/>',
 "scale": '<rect x="172" y="60" width="16" height="230" rx="8" fill="#6d4ae0"/><rect x="100" y="290" width="160" height="22" rx="11" fill="#6d4ae0"/><rect x="50" y="84" width="260" height="14" rx="7" fill="#6d4ae0"/><path d="M70 98 L30 200 H110 Z" fill="none" stroke="#b9a8ff" stroke-width="6"/><path d="M290 98 L250 200 H330 Z" fill="none" stroke="#b9a8ff" stroke-width="6"/><path d="M26 200 A44 22 0 0 0 114 200 Z" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="6"/><path d="M246 200 A44 22 0 0 0 334 200 Z" fill="#e5faf3" stroke="#168b70" stroke-width="6"/><circle cx="180" cy="52" r="16" fill="#6d4ae0"/>',
 "chip": '<rect x="40" y="70" width="280" height="180" rx="18" fill="#fff" stroke="#6d4ae0" stroke-width="7"/><rect x="18" y="250" width="324" height="26" rx="13" fill="#6d4ae0"/><rect x="130" y="110" width="100" height="100" rx="16" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="6"/><g stroke="#b9a8ff" stroke-width="6" stroke-linecap="round"><line x1="150" y1="96" x2="150" y2="108"/><line x1="180" y1="96" x2="180" y2="108"/><line x1="210" y1="96" x2="210" y2="108"/><line x1="150" y1="212" x2="150" y2="224"/><line x1="180" y1="212" x2="180" y2="224"/><line x1="210" y1="212" x2="210" y2="224"/></g><g fill="#168b70"><rect x="152" y="150" width="8" height="20" rx="4"/><rect x="166" y="138" width="8" height="44" rx="4"/><rect x="180" y="130" width="8" height="60" rx="4"/><rect x="194" y="144" width="8" height="32" rx="4"/></g>',
 "checklist": '<rect x="60" y="40" width="240" height="290" rx="22" fill="#fff" stroke="#6d4ae0" stroke-width="7"/><rect x="130" y="24" width="100" height="36" rx="12" fill="#6d4ae0"/><g stroke-linecap="round" stroke-linejoin="round"><path d="M92 112 l14 14 l26 -28" stroke="#168b70" stroke-width="10" fill="none"/><path d="M92 182 l14 14 l26 -28" stroke="#168b70" stroke-width="10" fill="none"/><rect x="92" y="236" width="38" height="38" rx="9" fill="none" stroke="#b9a8ff" stroke-width="6"/></g><g fill="#e8e1f0"><rect x="150" y="108" width="120" height="14" rx="7"/><rect x="150" y="178" width="100" height="14" rx="7"/><rect x="150" y="248" width="116" height="14" rx="7"/></g>',
 "network": '<rect x="24" y="24" width="312" height="312" rx="30" fill="none" stroke="#6d4ae0" stroke-width="6" stroke-dasharray="16 12"/><g stroke="#b9a8ff" stroke-width="6"><line x1="180" y1="180" x2="90" y2="96"/><line x1="180" y1="180" x2="270" y2="96"/><line x1="180" y1="180" x2="90" y2="264"/><line x1="180" y1="180" x2="270" y2="264"/></g><rect x="140" y="140" width="80" height="80" rx="18" fill="#6d4ae0"/><g fill="#f0ecf8" stroke="#6d4ae0" stroke-width="6"><circle cx="90" cy="96" r="28"/><circle cx="270" cy="96" r="28"/><circle cx="90" cy="264" r="28"/><circle cx="270" cy="264" r="28"/></g><rect x="160" y="166" width="40" height="28" rx="6" fill="#fff"/>',
 "compare": '<g><rect x="20" y="70" width="96" height="240" rx="16" fill="#fff" stroke="#e8e1f0" stroke-width="6"/><rect x="132" y="40" width="96" height="270" rx="16" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="7"/><rect x="244" y="90" width="96" height="220" rx="16" fill="#fff" stroke="#e8e1f0" stroke-width="6"/></g><g fill="#b9a8ff"><rect x="38" y="100" width="60" height="12" rx="6"/><rect x="38" y="130" width="44" height="12" rx="6"/><rect x="262" y="120" width="60" height="12" rx="6"/><rect x="262" y="150" width="44" height="12" rx="6"/></g><g fill="#6d4ae0"><rect x="150" y="70" width="60" height="12" rx="6"/><rect x="150" y="100" width="44" height="12" rx="6"/></g><path d="M156 250 l14 14 l30 -32" stroke="#168b70" stroke-width="10" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
 "doc": '<path d="M70 30 H230 L300 100 V330 H70 Z" fill="#fff" stroke="#6d4ae0" stroke-width="7" stroke-linejoin="round"/><path d="M230 30 V100 H300" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="7" stroke-linejoin="round"/><g fill="#e8e1f0"><rect x="100" y="130" width="150" height="12" rx="6"/><rect x="100" y="160" width="170" height="12" rx="6"/><rect x="100" y="190" width="120" height="12" rx="6"/></g><rect x="196" y="236" width="90" height="74" rx="14" fill="#6d4ae0"/><path d="M216 236 v-18 a25 25 0 0 1 50 0 v18" fill="none" stroke="#6d4ae0" stroke-width="10"/><circle cx="241" cy="270" r="9" fill="#fff"/>',
 "mic": '<rect x="140" y="40" width="80" height="150" rx="40" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="7"/><path d="M110 150 a70 70 0 0 0 140 0" fill="none" stroke="#6d4ae0" stroke-width="7" stroke-linecap="round"/><line x1="180" y1="220" x2="180" y2="262" stroke="#6d4ae0" stroke-width="7"/><rect x="130" y="262" width="100" height="14" rx="7" fill="#6d4ae0"/><g fill="#168b70"><rect x="40" y="110" width="10" height="60" rx="5"/><rect x="62" y="90" width="10" height="100" rx="5"/><rect x="84" y="120" width="10" height="40" rx="5"/><rect x="266" y="120" width="10" height="40" rx="5"/><rect x="288" y="90" width="10" height="100" rx="5"/><rect x="310" y="110" width="10" height="60" rx="5"/></g>',
 "plug": '<rect x="30" y="120" width="110" height="120" rx="20" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="7"/><rect x="220" y="120" width="110" height="120" rx="20" fill="#fff" stroke="#6d4ae0" stroke-width="7"/><g stroke="#6d4ae0" stroke-width="10" stroke-linecap="round"><line x1="140" y1="158" x2="220" y2="158"/><line x1="140" y1="202" x2="220" y2="202"/></g><circle cx="180" cy="158" r="12" fill="#168b70"/><circle cx="180" cy="202" r="12" fill="#b9a8ff"/><g fill="#6d4ae0"><rect x="56" y="160" width="58" height="10" rx="5"/><rect x="56" y="186" width="40" height="10" rx="5"/></g><path d="M252 166 h46 M252 190 h30" stroke="#b9a8ff" stroke-width="10" stroke-linecap="round"/>',
 "eu": '<path d="M180 92 L248 120 V176 C248 222 218 252 180 268 C142 252 112 222 112 176 V120 Z" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="7"/><path d="M152 182 l20 20 l38 -42" stroke="#168b70" stroke-width="12" fill="none" stroke-linecap="round" stroke-linejoin="round"/>' + "".join(f'<circle cx="{180 + 140 * __import__("math").cos(i * 3.14159 / 6):.1f}" cy="{180 + 140 * __import__("math").sin(i * 3.14159 / 6):.1f}" r="11" fill="#6d4ae0"/>' for i in range(12)),
 "money": '<line x1="40" y1="300" x2="330" y2="300" stroke="#e8e1f0" stroke-width="6"/><rect x="62" y="130" width="56" height="170" rx="10" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="6"/><rect x="152" y="70" width="56" height="230" rx="10" fill="#f0ecf8" stroke="#6d4ae0" stroke-width="6"/><rect x="242" y="210" width="56" height="90" rx="10" fill="#e5faf3" stroke="#168b70" stroke-width="6"/><circle cx="270" cy="150" r="34" fill="#fff" stroke="#168b70" stroke-width="7"/><text x="270" y="164" text-anchor="middle" font-family="Inter" font-weight="600" font-size="40" fill="#168b70">$</text>',
}


def cover_html(title, sub, label, motif, font):
    return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
@font-face{{font-family:InterC;src:url("file://{font}") format("truetype");font-weight:100 900}}
*{{margin:0;box-sizing:border-box}}
html,body{{width:1200px;height:630px}}
body{{font-family:InterC,sans-serif;background:radial-gradient(circle at 86% 8%,#e5d9ff 0,transparent 34%),linear-gradient(145deg,#eae2f8 0%,#f8f4fc 55%,#d9f6ed 100%);position:relative;overflow:hidden;color:#1f1b3a}}
.pill{{position:absolute;left:72px;top:64px;display:inline-flex;align-items:center;gap:10px;border:1px solid #ddd2f3;background:#ffffffb3;padding:9px 16px;border-radius:999px;font-size:17px;font-weight:500;letter-spacing:.06em;color:#57418f;text-transform:uppercase}}
.pill i{{width:9px;height:9px;border-radius:50%;background:#26b995;display:block}}
.text{{position:absolute;left:72px;top:150px;width:650px}}
h1{{font-weight:500;font-size:60px;line-height:1.08;letter-spacing:-0.032em;color:#1f1b3a;text-wrap:balance}}
p{{margin-top:24px;font-weight:400;font-size:26px;line-height:1.4;letter-spacing:-0.01em;color:#5e5674;max-width:600px;text-wrap:pretty}}
.brand{{position:absolute;left:72px;bottom:56px;font-size:19px;font-weight:500;letter-spacing:-.01em;color:#6b6280}}
.brand b{{font-weight:600;color:#1f1b3a}}
.card{{position:absolute;right:70px;top:120px;width:380px;height:390px;background:#ffffffd9;border:1px solid #e6ddf1;border-radius:34px;box-shadow:0 30px 80px #44336c1f;transform:rotate(-2deg);display:flex;align-items:center;justify-content:center}}
</style></head><body>
<div class="pill"><i></i>{esc(label)}</div>
<div class="text"><h1>{esc(title).replace("-", "&#8209;")}</h1><p>{esc(sub)}</p></div>
<div class="brand"><b>meetily</b> enterprise guide</div>
<div class="card"><svg width="300" height="300" viewBox="0 0 360 360" xmlns="http://www.w3.org/2000/svg">{MOTIFS[motif]}</svg></div>
</body></html>'''


def render_cover(name, title, sub, label, motif):
    font = os.environ.get("COVER_FONT")
    chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    tmp = os.environ.get("COVER_TMP", "/tmp")
    if motif not in MOTIFS:
        errors.append(f"cover {name}: unknown motif {motif}")
        return
    src = os.path.join(tmp, f"cover-{name}.html")
    png = os.path.join(tmp, f"cover-{name}.png")
    open(src, "w").write(cover_html(title, sub, label, motif, font))
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    "--window-size=1200,630", f"--screenshot={png}", f"file://{src}"], check=True, capture_output=True)
    out = os.path.join(ROOT, "assets", "img")
    dest = os.path.join(out, "covers") if name != "og-home" else out
    os.makedirs(dest, exist_ok=True)
    subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "82", png, "--out", os.path.join(dest, f"{name}.jpg")], check=True, capture_output=True)
    if name != "og-home":
        subprocess.run(["cwebp", "-quiet", "-q", "82", png, "-o", os.path.join(dest, f"{name}.webp")], check=True)
        subprocess.run(["cwebp", "-quiet", "-q", "80", "-resize", "600", "0", png, "-o", os.path.join(dest, f"{name}-600.webp")], check=True)


# ---------------------------------------------------------------- main

def write(rel, content):
    path = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def main():
    posts = load_posts()
    by_slug = {p["slug"]: p for p in posts}
    for p in posts:
        validate_post(p, set(by_slug))
    if errors:
        print("ERRORS:\n  " + "\n  ".join(errors))
        sys.exit(1)
    for p in posts:
        render_post(p, by_slug)
    render_home(posts)
    render_blog_index(posts)
    render_404()
    render_feeds(posts)
    if "--covers" in sys.argv:
        for p in posts:
            render_cover(p["slug"], p["cover_title"], p["cover_sub"], f"Guide · {p['category']}", p["cover_motif"])
        render_cover("og-home", "Meetily Enterprise, evaluated with facts", "Bot-free, self-hosted meeting notes for regulated teams",
                     "Unofficial evaluation guide", "network")
    # stale output check: blog folders with no source
    bdir = os.path.join(ROOT, "blog")
    for d in os.listdir(bdir):
        if os.path.isdir(os.path.join(bdir, d)) and d not in by_slug:
            warnings.append(f"blog/{d}/ has no source post (stale output)")
    if errors:
        print("ERRORS:\n  " + "\n  ".join(errors))
        sys.exit(1)
    print(f"Built {len(posts)} posts.")
    for p in posts:
        print(f"  {p.get('post_no', '?'):>2} {p['slug']}: {p['words']} words, {len(p['sources'])} sources, {len(p['faq'])} FAQs")
    if warnings:
        print("WARNINGS:\n  " + "\n  ".join(warnings))


if __name__ == "__main__":
    main()
