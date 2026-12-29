#!/usr/bin/env python3
"""Static site builder for meetilyenterprise.localplayer.dev (stdlib only).

Sources live in _build/ (ignored by GitHub Pages because of the leading underscore):
  _build/pages/home.html            home page body fragment (JSON meta comment + HTML)
  _build/posts/<slug>.html          guide fragments (JSON meta comment + HTML), English
  _build/ui/<lang>.json             interface strings (menus, labels, footer)
  _build/locales/<lang>/strings.json  translated segments for one language (from translations/<lang>-final.md)

Run:  python3 _build/build.py            # build every live language: HTML, feeds, sitemap, llms.txt
      python3 _build/build.py --covers   # also render cover images (needs Chrome, cwebp, sips)
"""
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import unicodedata
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import i18n  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "_build")
SITE = "https://meetilyenterprise.localplayer.dev"
LOGO = "https://meetily.ai/icon_512x512@2x.png"
CSS_VERSION = "20261211"
TODAY = "2026-12-10"
ANALYTICS = '''<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-5VSCQZGR"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){dataLayer.push(arguments);}
  gtag('js', new Date());
</script>'''

# Order here is the order in the language switcher.
LANGS = {
    "en": {"name": "English", "html": "en", "og": "en_US", "schema": "en-US", "dir": "ltr", "latin": True},
    "es": {"name": "Español", "html": "es", "og": "es_ES", "schema": "es", "dir": "ltr", "latin": True},
    "fr": {"name": "Français", "html": "fr", "og": "fr_FR", "schema": "fr", "dir": "ltr", "latin": True},
    "tr": {"name": "Türkçe", "html": "tr", "og": "tr_TR", "schema": "tr", "dir": "ltr", "latin": True},
    "sw": {"name": "Kiswahili", "html": "sw", "og": "sw_KE", "schema": "sw", "dir": "ltr", "latin": True},
    "ru": {"name": "Русский", "html": "ru", "og": "ru_RU", "schema": "ru", "dir": "ltr", "latin": False},
    "ar": {"name": "العربية", "html": "ar", "og": "ar_AR", "schema": "ar", "dir": "rtl", "latin": False},
    "zh": {"name": "中文", "html": "zh-Hans", "og": "zh_CN", "schema": "zh-Hans", "dir": "ltr", "latin": False},
    "ja": {"name": "日本語", "html": "ja", "og": "ja_JP", "schema": "ja", "dir": "ltr", "latin": False},
    "ko": {"name": "한국어", "html": "ko", "og": "ko_KR", "schema": "ko", "dir": "ltr", "latin": False},
}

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

# English category name (as used in post meta) -> anchor
CATEGORIES = [("IT & Security", "it-security"), ("Compliance & Legal", "compliance-legal"),
              ("Comparisons", "comparisons"), ("How-to", "how-to"), ("Architecture", "architecture")]
CAT_ANCHOR = dict(CATEGORIES)
NAV = ["why", "compare", "deployment", "industries"]

errors, warnings = [], []


def esc(s):
    return html.escape(str(s), quote=True)


def tx(s):
    """Escape for element text (quotes stay readable)."""
    return html.escape(str(s), quote=False)


def fold(text):
    """Lowercase a-z only: strip accents (á->a, ç->c, ş->s, ğ->g, ı->i)."""
    text = text.replace("ı", "i").replace("İ", "I")
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


def slugify(text):
    text = re.sub(r"<[^>]+>", "", text)
    text = fold(html.unescape(text)).lower()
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


def add_heading_ids(body, fixed_ids=None):
    """Give h2/h3 stable ids. fixed_ids: the English ids in order, so anchors match across languages."""
    toc, seen, count = [], set(), [0]

    def repl(m):
        level, attrs, inner = m.group(1), m.group(2) or "", m.group(3)
        idm = re.search(r'id="([^"]+)"', attrs)
        if fixed_ids is not None and count[0] < len(fixed_ids):
            hid = fixed_ids[count[0]]
        else:
            hid = idm.group(1) if idm else (slugify(inner) or f"s{count[0] + 1}")
            base, n = hid, 2
            while hid in seen:
                hid = f"{base}-{n}"
                n += 1
        count[0] += 1
        seen.add(hid)
        if level == "2":
            toc.append((hid, html.unescape(re.sub(r"<[^>]+>", "", inner))))
        attrs = re.sub(r'\sid="[^"]*"', "", attrs)
        return f'<h{level}{attrs} id="{hid}">{inner}</h{level}>'
    body = re.sub(r"<h([23])(\s[^>]*)?>(.*?)</h\1>", repl, body, flags=re.S)
    return body, toc


def heading_ids(body):
    """The h2/h3 ids the English page uses, in order."""
    b, _ = add_heading_ids(body)
    return re.findall(r'<h[23][^>]*\sid="([^"]+)"', b)


def word_count(fragment, code="en"):
    text = re.sub(r"<svg.*?</svg>", " ", fragment, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    if code == "en":
        return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’.-]*", text))
    if code in ("zh", "ja"):
        # about 2 characters per English word for reading time
        return len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff]", text)) // 2 + len(re.findall(r"[A-Za-z0-9]+", text))
    return len(re.findall(r"[^\W_][\w'’.-]*", text))


# ---------------------------------------------------------------- language context

class Lang:
    def __init__(self, code, strings, live_codes):
        self.code = code
        self.m = LANGS[code]
        self.prefix = "" if code == "en" else f"/{code}"
        en_ui = json.load(open(os.path.join(SRC, "ui", "en.json"), encoding="utf-8"))
        self.ui = dict(en_ui)
        if code != "en":
            for k in en_ui:
                if f"ui.{k}" in strings:
                    self.ui[k] = strings[f"ui.{k}"]
        self.s = dict(strings)
        rp = os.path.join(SRC, "locales", code, "regional.json")
        if code != "en" and os.path.exists(rp):
            self.s.update(json.load(open(rp, encoding="utf-8")))
        self.live = live_codes
        mp = os.path.join(SRC, "locales", code, "meetily_paths.json")
        self.meetily_paths = json.load(open(mp)) if os.path.exists(mp) else {}

    def t(self, key, **kw):
        v = self.ui.get(key, key)
        for k, val in kw.items():
            v = v.replace("{" + k + "}", str(val))
        return v

    def rich(self, key, href=None, **kw):
        """UI string with {b}..{/b} and {a}..{/a} markers -> HTML."""
        v = tx(self.t(key, **kw))
        v = v.replace("{b}", "<strong>").replace("{/b}", "</strong>")
        if href:
            v = v.replace("{a}", f'<a class="link" href="{href}" target="_blank" rel="noopener">').replace("{/a}", "</a>")
        return v

    def date(self, iso):
        d = dt.date.fromisoformat(iso)
        day = "1er" if self.code == "fr" and d.day == 1 else d.day
        return self.t("date_format", month=self.ui["months"][d.month - 1], day=day, year=d.year)

    def cat(self, en_name):
        return self.t("cat." + CAT_ANCHOR[en_name])

    def home(self):
        return f"{self.prefix}/"

    def blog(self):
        return f"{self.prefix}/blog/"

    def slug(self, p):
        if self.code == "en" or not self.m["latin"]:
            return p["slug"]
        return self.s.get(f"p{p['post_no']}.slug") or p["slug"]

    def post_url(self, p):
        return f"{self.prefix}/blog/{self.slug(p)}/"

    def meetily(self, url):
        u = urlparse(url)
        if u.netloc not in ("meetily.ai", "www.meetily.ai"):
            return url
        path = u.path.rstrip("/") or "/"
        loc = self.meetily_paths.get(path)
        return f"https://meetily.ai{loc}" + (f"#{u.fragment}" if u.fragment else "") if loc else url


def localize_links(body, L, by_slug):
    """Point internal links at this language's pages, and meetily.ai links at its localized page if one exists."""
    if L.code == "en":
        return body

    def repl(m):
        url = m.group(1)
        if url.startswith("http"):
            return f'href="{esc(L.meetily(html.unescape(url)))}"'
        if not url.startswith("/") or url.startswith("/assets/") or url.endswith(".xml") or url.endswith(".txt"):
            return m.group(0)
        path, _, frag = url.partition("#")
        frag = f"#{frag}" if frag else ""
        if path == "/":
            return f'href="{L.home()}{frag}"'
        if path == "/blog/":
            return f'href="{L.blog()}{frag}"'
        mm = re.match(r"^/blog/([^/]+)/$", path)
        if mm and mm.group(1) in by_slug:
            return f'href="{L.post_url(by_slug[mm.group(1)])}{frag}"'
        return m.group(0)
    return re.sub(r'href="([^"]+)"', repl, body)


def tr_field(L, p, key, en_value):
    if L.code == "en":
        return en_value
    return L.s.get(f"p{p['post_no']}.{key}", en_value)


def tr_inline(L, sid, en_html):
    """Translate a short HTML string (FAQ answer) that was exported as one segment."""
    if L.code == "en" or sid not in L.s:
        return en_html
    wrapped = f"<p>{en_html}</p>"
    segs = i18n.segments(wrapped, "x")
    segs = [s for s in segs if not s[3].get("attr")]
    if not segs:
        return en_html
    sid0 = segs[0][0]
    out = i18n.inject(wrapped, segs[:1], {sid0: L.s[sid]}, errors)
    return out[3:-4]


def tr_body(L, prefix, body):
    if L.code == "en":
        return body
    segs = i18n.segments(body, prefix)
    return i18n.inject(body, segs, L.s, errors)


def localized_post(L, p):
    """Return a dict with the post's fields in language L."""
    n = p["post_no"]
    q = dict(p)
    for k in ("title", "seo_title", "description", "dek", "cover_title", "cover_sub"):
        q[k] = tr_field(L, p, k, p[k])
    q["takeaways"] = [tr_field(L, p, f"tk.{i + 1}", t) for i, t in enumerate(p["takeaways"])]
    q["faq"] = [{"q": tr_field(L, p, f"faq.{i + 1}.q", f["q"]),
                 "a": tr_inline(L, f"p{n}.faq.{i + 1}.a", f["a"])} for i, f in enumerate(p["faq"])]
    q["body"] = tr_body(L, f"p{n}", p["body"])
    q["region"] = L.s.get(f"p{n}.region.html", "") if L.code != "en" else ""
    q["url"] = L.post_url(p)
    return q


# ---------------------------------------------------------------- layout pieces

def alternates(kind, p=None, langs=None):
    """{code: absolute url} for every live language version of a page."""
    out = {}
    for L in langs:
        if kind == "home":
            out[L.code] = SITE + L.home()
        elif kind == "blog":
            out[L.code] = SITE + L.blog()
        elif kind == "post":
            out[L.code] = SITE + L.post_url(p)
    return out


def lang_switch(L, alts):
    if len(alts) < 2:
        return ""
    items = "".join(f'<li><a href="{alts[c][len(SITE):]}" hreflang="{LANGS[c]["html"]}" lang="{LANGS[c]["html"]}" data-lang="{c}"{" aria-current=\"true\"" if c == L.code else ""}>{LANGS[c]["name"]}</a></li>'
                    for c in LANGS if c in alts)
    return (f'<details class="lang-switch"><summary aria-label="{esc(L.t("lang.label"))}: {esc(L.m["name"])}">'
            f'<span aria-hidden="true">🌐</span> <span class="ls-name">{esc(L.m["name"])}</span><span class="ls-code" aria-hidden="true">{L.code.upper()}</span></summary><ul>{items}</ul></details>')


def suggest_script(L, alts, all_langs):
    """Thin bar suggesting the reader's browser language. Written synchronously before the page renders (no layout shift)."""
    if len(alts) < 2:
        return ""
    data = {c: [alts[c][len(SITE):], by.t("lang.suggest"), by.t("lang.suggest_go"), by.t("lang.dismiss"), LANGS[c]["dir"]]
            for c, by in ((x.code, x) for x in all_langs) if c in alts and c != L.code}
    js = ("(function(){try{var ls=localStorage;if(ls.getItem('langPick')||ls.getItem('langSeen'))return;"
          f"var cur='{L.code}',alts={json.dumps(data, ensure_ascii=False)};"
          "var bl=(navigator.languages||[navigator.language||'']).map(function(x){return (x||'').slice(0,2).toLowerCase()});"
          "for(var i=0;i<bl.length;i++){if(bl[i]===cur)return;var a=alts[bl[i]];if(a){ls.setItem('langSeen','1');"
          "var s=document.currentScript,e=function(t){return t.replace(/[&<>\"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'}[c]})};"
          "s.insertAdjacentHTML('afterend','<div class=\"lang-bar\" role=\"region\" aria-label=\"'+e(a[1])+'\" lang=\"'+bl[i]+'\" dir=\"'+a[4]+'\"><span>'+e(a[1])+'</span> "
          "<a href=\"'+e(a[0])+'\" data-lang=\"'+bl[i]+'\">'+e(a[2])+'</a><button type=\"button\" aria-label=\"'+e(a[3])+'\" onclick=\"localStorage.setItem(\\'langPick\\',\\'1\\');this.parentNode.remove()\">✕</button></div>');return}}}catch(x){}})();"
          "document.addEventListener('click',function(ev){var t=ev.target.closest&&ev.target.closest('[data-lang]');if(t)try{localStorage.setItem('langPick','1')}catch(x){}"
          "document.querySelectorAll('details.lang-switch[open]').forEach(function(d){if(!d.contains(ev.target))d.removeAttribute('open')})});"
          "document.addEventListener('keydown',function(ev){if(ev.key==='Escape')document.querySelectorAll('details.lang-switch[open]').forEach(function(d){d.removeAttribute('open');d.querySelector('summary').focus()})});")
    return f"<script>{js}</script>"


def header(L, alts, on_home=False, current=None):
    links = []
    for anchor in NAV:
        href = f"#{anchor}" if on_home else f"{L.home()}#{anchor}"
        links.append(f'<a href="{href}">{tx(L.t("nav." + anchor))}</a>')
    cur = ' aria-current="page"' if current == "blog" else ""
    links.append(f'<a class="keep" href="{L.blog()}"{cur}>{tx(L.t("nav.guides"))}</a>')
    links.append(f'<a href="{"#faq" if on_home else L.home() + "#faq"}">{tx(L.t("nav.faq"))}</a>')
    return f'''<a class="skip" href="#main">{tx(L.t("skip"))}</a>
<header class="wrap nav">
  <a class="brand" href="{L.home()}" aria-label="{esc(L.t("home_aria"))}"><img class="mark" src="{LOGO}" alt="" width="34" height="34"> meetily <span class="brand-sub">{tx(L.t("brand_sub"))}</span></a>
  <nav class="navlinks" aria-label="{esc(L.t("main_nav"))}">
    {"".join(links)}{lang_switch(L, alts)}
    <a class="btn small" href="{esc(L.meetily("https://meetily.ai/enterprise"))}" target="_blank" rel="noopener">{tx(L.t("cta.talk"))}</a>
  </nav>
</header>'''


def footer(L, alts):
    cats = "".join(f'<li><a href="{L.blog()}#{a}">{tx(L.t("cat." + a))}</a></li>' for _, a in CATEGORIES)
    langs = ""
    if len(alts) > 1:
        langs = (f'<div><h2>{tx(L.t("footer.languages"))}</h2><ul>' +
                 "".join(f'<li><a href="{alts[c][len(SITE):]}" hreflang="{LANGS[c]["html"]}" lang="{LANGS[c]["html"]}" data-lang="{c}">{LANGS[c]["name"]}</a></li>' for c in LANGS if c in alts) +
                 "</ul></div>")
    mu = L.meetily
    return f'''<div class="footer-wrap"><footer class="wrap footer full">
 <div class="footer-cols">
  <div><h2>{tx(L.t("footer.guides"))}</h2><ul><li><a href="{L.blog()}">{tx(L.t("footer.all_guides"))}</a></li>{cats}</ul></div>
  <div><h2>{tx(L.t("footer.this_site"))}</h2><ul><li><a href="{L.home()}#compare">{tx(L.t("footer.comparison"))}</a></li><li><a href="{L.home()}#pilot">{tx(L.t("footer.pilot"))}</a></li><li><a href="{L.home()}#faq">{tx(L.t("nav.faq"))}</a></li><li><a href="{L.prefix}/feed.xml">{tx(L.t("footer.rss"))}</a></li></ul></div>
  <div><h2>{tx(L.t("footer.official"))}</h2><ul><li><a href="{esc(mu("https://meetily.ai/"))}" target="_blank" rel="noopener">{tx(L.t("footer.website"))}</a></li><li><a href="{esc(mu("https://meetily.ai/enterprise"))}" target="_blank" rel="noopener">{tx(L.t("footer.enterprise"))}</a></li><li><a href="{esc(mu("https://meetily.ai/pricing"))}" target="_blank" rel="noopener">{tx(L.t("footer.pricing"))}</a></li><li><a href="{esc(mu("https://meetily.ai/security"))}" target="_blank" rel="noopener">{tx(L.t("footer.security"))}</a></li><li><a href="{esc(mu("https://meetily.ai/privacy"))}" target="_blank" rel="noopener">{tx(L.t("footer.privacy"))}</a></li></ul></div>
  {langs}
 </div>
 <p class="footer-note">{L.rich("footer.about", href=esc(mu("https://meetily.ai/enterprise")))}</p>
 <span style="font-size:.8rem;color:#6e6585">{tx(L.t("footer.copyright"))}</span>
</footer></div>'''


def iso(d):
    return d if "T" in d else d + "T09:00:00+00:00"


def head(L, title, description, canonical, og_image, alts, og_type="website", extra="", schema=None, robots="index,follow,max-image-preview:large"):
    ld = ""
    if schema:
        ld = '<script type="application/ld+json">' + json.dumps(schema, ensure_ascii=False, separators=(",", ":")) + "</script>"
    hreflang = ""
    if len(alts) > 1:
        hreflang = "".join(f'<link rel="alternate" hreflang="{LANGS[c]["html"]}" href="{u}">\n' for c, u in alts.items())
        hreflang += f'<link rel="alternate" hreflang="x-default" href="{alts["en"]}">\n'
        hreflang += "".join(f'<meta property="og:locale:alternate" content="{LANGS[c]["og"]}">\n' for c in alts if c != L.code)
    site_name = L.t("site_name")
    return f'''<!DOCTYPE html>
<html lang="{L.m["html"]}"{' dir="rtl"' if L.m["dir"] == "rtl" else ""}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="msvalidate.01" content="7FED7220EB9FE6A7B2532850C0921B28">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{canonical}">
{hreflang}<meta name="robots" content="{robots}">
<link rel="icon" type="image/png" sizes="1024x1024" href="{LOGO}">
<link rel="apple-touch-icon" href="{LOGO}">
<link rel="alternate" type="application/rss+xml" title="{esc(site_name)}" href="{SITE}{L.prefix}/feed.xml">
<meta property="og:site_name" content="{esc(site_name)}">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{og_image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(title)}">
<meta name="twitter:image:alt" content="{esc(title)}">
<meta property="og:locale" content="{L.m["og"]}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(description)}">
<meta name="twitter:image" content="{og_image}">
{extra}<link rel="stylesheet" href="/assets/css/site.css?v={CSS_VERSION}">
{f"{ld}\n" if ld else ""}{ANALYTICS}
</head>'''


def body_open(L, alts, all_langs):
    js = suggest_script(L, alts, all_langs)
    return "<body>" + (f"\n{js}" if js else "")


def org_node(L):
    return {"@type": "Organization", "@id": f"{SITE}/#org", "name": "Meetily Enterprise Guide", "url": f"{SITE}/",
            "logo": {"@type": "ImageObject", "url": LOGO, "width": 1024, "height": 1024}}


def meetily_node():
    return {"@type": "SoftwareApplication", "@id": f"{SITE}/#meetily", "name": "Meetily",
            "url": "https://meetily.ai/", "applicationCategory": "BusinessApplication", "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD", "description": "Community Edition: free, MIT open source"},
            "operatingSystem": "Windows, macOS, Linux",
            "sameAs": ["https://meetily.ai/", "https://github.com/Zackriya-Solutions/meetily"],
            "publisher": {"@type": "Organization", "name": "Zackriya Solutions", "url": "https://www.zackriya.com/"}}


def cover_path(L, slug, variant=""):
    sub = "" if L.code == "en" else f"{L.code}/"
    return f"/assets/img/covers/{sub}{slug}{variant}"


def post_card(L, q, heading="h3"):
    return f'''<a class="post-card" href="{q["url"]}">
 <img src="{cover_path(L, q["slug"], "-600.webp")}" alt="" width="600" height="315" loading="lazy" decoding="async">
 <div class="pc-body"><span class="pc-cat">{tx(L.cat(q["category"]))}</span><{heading}>{esc(q["title"])}</{heading}><p>{esc(q["dek"])}</p></div>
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
        if meta.get("category") not in CAT_ANCHOR:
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


def render_post(L, p, by_slug, langs, all_langs):
    slug = p["slug"]
    q = localized_post(L, p)
    url = SITE + q["url"]
    en_ids = None if L.code == "en" else heading_ids(p["body"])
    body, toc = add_heading_ids(q["body"], en_ids)
    body = localize_links(fix_links(body, slug), L, by_slug)
    words = word_count(body, L.code)
    minutes = max(3, round(words / 230))
    p.setdefault("words_by_lang", {})[L.code] = words
    if L.code == "en":
        p["words"], p["minutes"] = words, minutes
    cover_jpg = SITE + cover_path(L, slug, ".jpg")
    alts = alternates("post", p, langs)

    takeaways = "".join(f"<li>{esc(t)}</li>" for t in q["takeaways"])
    toc_items = "".join(f'<li><a href="#{i}">{esc(t)}</a></li>' for i, t in toc)
    toc_items += f'<li><a href="#faq">{tx(L.t("post.faq_short"))}</a></li><li><a href="#sources">{tx(L.t("post.sources"))}</a></li>'
    faq_html = "".join(f"<details><summary>{esc(f['q'])}</summary><p>{localize_links(fix_links(f['a'], slug), L, by_slug)}</p></details>" for f in q["faq"])
    src_items = []
    for s in sorted(p["sources"], key=lambda s: s["id"]):
        host = urlparse(s["url"]).netloc.lower()
        rel = "nofollow noopener" if (s.get("competitor") or is_competitor(host)) and host not in MEETILY_HOSTS else "noopener"
        date = f", {esc(s['date'])}" if s.get("date") else ""
        src_items.append(f'<li id="src-{s["id"]}">{esc(s["publisher"])}, <a href="{esc(s["url"])}" target="_blank" rel="{rel}">{esc(s["title"])}</a>{date}. {tx(L.t("post.accessed", date=L.date(s.get("accessed", TODAY))))}</li>')
    related = "".join(post_card(L, localized_post(L, by_slug[r])) for r in p["related"] if r in by_slug)

    faq_ld = {"@type": "FAQPage", "@id": f"{url}#faq", "mainEntity": [
        {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": html.unescape(re.sub(r"<[^>]+>", "", f["a"]))}}
        for f in q["faq"]]}
    schema = {"@context": "https://schema.org", "@graph": [
        {"@type": "BlogPosting", "@id": f"{url}#article", "headline": q["title"], "description": q["description"],
         "image": {"@type": "ImageObject", "url": cover_jpg, "width": 1200, "height": 630},
         "datePublished": iso(p["published"]), "dateModified": iso(p["updated"]), "inLanguage": L.m["schema"],
         "author": {"@id": f"{SITE}/#org"}, "publisher": {"@id": f"{SITE}/#org"},
         "mainEntityOfPage": url, "url": url, "articleSection": L.cat(p["category"]), "wordCount": words,
         "keywords": ", ".join([tr_field(L, p, "kw", p["primary_keyword"])] + (p.get("secondary_keywords", []) if L.code == "en" else [])),
         "isPartOf": {"@type": "WebSite", "@id": f"{SITE}/#website", "name": "Meetily Enterprise Guide", "url": f"{SITE}/"},
         "citation": [s["url"] for s in p["sources"]]},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": L.t("crumb.home"), "item": SITE + L.home()},
            {"@type": "ListItem", "position": 2, "name": L.t("crumb.guides"), "item": SITE + L.blog()},
            {"@type": "ListItem", "position": 3, "name": q["title"], "item": url}]},
        faq_ld, org_node(L)]}
    if L.code != "en":
        schema["@graph"][0]["translationOfWork"] = {"@id": f"{SITE}/blog/{slug}/#article"}
    extra = (f'<meta property="article:published_time" content="{iso(p["published"])}">\n'
             f'<meta property="article:modified_time" content="{iso(p["updated"])}">\n'
             f'<meta property="article:section" content="{esc(L.cat(p["category"]))}">\n'
             f'<link rel="preload" as="image" href="{cover_path(L, slug, ".webp")}" imagesrcset="{cover_path(L, slug, "-600.webp")} 600w, {cover_path(L, slug, ".webp")} 1200w" imagesizes="(max-width: 860px) 100vw, 860px" fetchpriority="high">\n')
    updated = ""
    if p["updated"] != p["published"]:
        updated = f'<span>{tx(L.t("post.updated"))} <time datetime="{p["updated"]}">{L.date(p["updated"])}</time></span>'
    notes = ""
    if L.code != "en":
        tn = L.t("post.translated_note")
        us = L.t("post.us_note") if p.get("us_focus") else ""
        bits = [x for x in (us, tn) if x]
        if bits:
            sep = "" if L.code in ("ja", "zh") else " "
            notes = '<div class="callout lang-note"><p>' + sep.join(esc(b) for b in bits) + "</p></div>"
    region = f'<aside class="region-box" aria-labelledby="region-h">{q["region"]}</aside>' if q["region"] else ""
    page = head(L, q["seo_title"], q["description"], url, cover_jpg, alts, "article", extra, schema) + f'''
{body_open(L, alts, all_langs)}
{header(L, alts, current="blog")}
<main id="main">
<div class="wrap">
 <nav class="crumbs" aria-label="{esc(L.t("crumb.aria"))}"><ol><li><a href="{L.home()}">{tx(L.t("crumb.home"))}</a></li><li><a href="{L.blog()}">{tx(L.t("crumb.guides"))}</a></li><li><a href="{L.blog()}#{CAT_ANCHOR[p["category"]]}">{tx(L.cat(p["category"]))}</a></li></ol></nav>
 <header class="post-head">
  <div class="kicker">{tx(L.cat(p["category"]))}</div>
  <h1>{esc(q["title"])}</h1>
  <p class="dek">{esc(q["dek"])}</p>
  <div class="post-meta"><span>{tx(L.t("post.by"))}</span><span>{tx(L.t("post.published"))} <time datetime="{p["published"]}">{L.date(p["published"])}</time></span>{updated}<span>{tx(L.t("post.min_read", n=minutes))}</span><span>{tx(L.t("post.sources_count", n=len(p["sources"])))}</span></div>
 </header>
 <figure class="cover"><img src="{cover_path(L, slug, ".webp")}" srcset="{cover_path(L, slug, "-600.webp")} 600w, {cover_path(L, slug, ".webp")} 1200w" sizes="(max-width: 860px) 100vw, 860px" alt="{esc(L.t("post.cover_alt", title=q["cover_title"]))}" width="1200" height="630" fetchpriority="high" decoding="async"></figure>
 <div class="post-layout">
  <article class="prose">
   <section class="takeaways" aria-labelledby="kt"><h2 id="kt">{tx(L.t("post.takeaways"))}</h2><ul>{takeaways}</ul></section>
   <details class="toc-mobile"><summary>{tx(L.t("post.on_this_page"))}</summary><ol>{toc_items}</ol></details>
   {notes}
   {body}
   {region}
   <section class="post-section" aria-labelledby="faq"><h2 id="faq">{tx(L.t("post.faq"))}</h2><div class="faq">{faq_html}</div></section>
   <section class="post-section sources" aria-labelledby="sources"><h2 id="sources">{tx(L.t("post.sources"))}</h2><ol>{"".join(src_items)}</ol></section>
   <section class="post-section"><p class="disclosure">{L.rich("post.disclosure")}</p></section>
  </article>
  <aside class="toc" aria-label="{esc(L.t("post.on_this_page"))}"><h2>{tx(L.t("post.on_this_page"))}</h2><ol>{toc_items}</ol></aside>
 </div>
</div>
<section class="wrap related" aria-labelledby="rel"><h2 id="rel">{tx(L.t("post.related"))}</h2><div class="post-grid">{related}</div></section>
<section class="section"><div class="wrap"><div class="cta"><div class="eyebrow" style="background:#ffffff12;border-color:#66558d;color:#e2d9ff">{tx(L.t("cta.post.eyebrow"))}</div><h2>{tx(L.t("cta.post.h"))}</h2><p>{tx(L.t("cta.post.p"))}</p><div class="cta-links"><a class="btn" href="{esc(L.meetily("https://meetily.ai/enterprise"))}" target="_blank" rel="noopener">{tx(L.t("cta.post.pilot"))}</a><a class="btn secondary" href="{esc(L.meetily("https://meetily.ai/downloads"))}" target="_blank" rel="noopener">{tx(L.t("cta.download"))}</a></div></div></div></section>
</main>
{footer(L, alts)}
</body>
</html>
'''
    write(q["url"].lstrip("/") + "index.html", page)
    return q


# ---------------------------------------------------------------- other pages

def render_home(L, posts, by_slug, langs, all_langs):
    meta, body = parse_fragment(os.path.join(SRC, "pages", "home.html"))
    title = meta["title"] if L.code == "en" else L.s.get("home.title", meta["title"])
    desc = meta["description"] if L.code == "en" else L.s.get("home.description", meta["description"])
    body = tr_body(L, "home", body)
    featured = [by_slug[s] for s in meta["featured"] if s in by_slug]
    body = body.replace("<!--FEATURED-->", "".join(post_card(L, localized_post(L, p)) for p in featured))
    body = localize_links(fix_links(body, "home"), L, by_slug)
    url = SITE + L.home()
    alts = alternates("home", None, langs)
    faq = []
    for q, a in re.findall(r"<details><summary>(.*?)</summary><p>(.*?)</p></details>", body, re.S):
        faq.append({"@type": "Question", "name": html.unescape(re.sub(r"<[^>]+>", "", q)),
                    "acceptedAnswer": {"@type": "Answer", "text": html.unescape(re.sub(r"<[^>]+>", "", a)).strip()}})
    schema = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "@id": f"{SITE}/#website", "name": "Meetily Enterprise Guide", "url": f"{SITE}/", "inLanguage": [LANGS[x.code]["schema"] for x in langs] if len(langs) > 1 else "en-US",
         "publisher": {"@id": f"{SITE}/#org"}, "about": {"@id": f"{SITE}/#meetily"}},
        {"@type": "WebPage", "@id": f"{url}#webpage", "url": url, "name": title, "description": desc, "inLanguage": L.m["schema"],
         "isPartOf": {"@id": f"{SITE}/#website"}, "about": {"@id": f"{SITE}/#meetily"}, "dateModified": TODAY},
        {"@type": "FAQPage", "@id": f"{url}#faq", "mainEntity": faq},
        org_node(L), meetily_node()]}
    if L.code == "en" and len(langs) == 1:
        del schema["@graph"][1]["inLanguage"]
    og = f"{SITE}/assets/img/og-home.jpg" if L.code == "en" else f"{SITE}/assets/img/og-home-{L.code}.jpg"
    page = head(L, title, desc, url, og, alts, schema=schema) + f'''
{body_open(L, alts, all_langs)}
{header(L, alts, on_home=True)}
<main id="main">
{body}
</main>
{footer(L, alts)}
</body>
</html>
'''
    write(L.home().lstrip("/") + "index.html", page)


def render_blog_index(L, posts, by_slug, langs, all_langs):
    url = SITE + L.blog()
    alts = alternates("blog", None, langs)
    loc = [localized_post(L, p) for p in posts]
    blocks = []
    for name, anchor in CATEGORIES:
        items = [q for q in loc if q["category"] == name]
        if not items:
            continue
        blocks.append(f'<section class="cat-block" id="{anchor}" aria-labelledby="h-{anchor}"><h2 id="h-{anchor}">{tx(L.t("cat." + anchor))}</h2><p>{tx(L.t("catdesc." + anchor))}</p><div class="post-grid">{"".join(post_card(L, q) for q in items)}</div></section>')
    cats = "".join(f'<a href="#{a}">{tx(L.t("cat." + a))}</a>' for n, a in CATEGORIES if any(p["category"] == n for p in posts))
    title, desc = L.t("blog.title"), L.t("blog.desc")
    schema = {"@context": "https://schema.org", "@graph": [
        {"@type": "CollectionPage", "@id": f"{url}#page", "url": url, "name": L.t("crumb.guides"), "description": desc,
         "isPartOf": {"@type": "WebSite", "@id": f"{SITE}/#website", "name": "Meetily Enterprise Guide", "url": f"{SITE}/"},
         "mainEntity": {"@type": "ItemList", "itemListElement": [
             {"@type": "ListItem", "position": i + 1, "url": SITE + q["url"], "name": q["title"]} for i, q in enumerate(loc)]}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": L.t("crumb.home"), "item": SITE + L.home()},
            {"@type": "ListItem", "position": 2, "name": L.t("crumb.guides"), "item": url}]},
        org_node(L)]}
    if L.code != "en":
        schema["@graph"][0]["inLanguage"] = L.m["schema"]
    og = f"{SITE}/assets/img/og-home.jpg" if L.code == "en" else f"{SITE}/assets/img/og-home-{L.code}.jpg"
    page = head(L, title, desc, url, og, alts, schema=schema) + f'''
{body_open(L, alts, all_langs)}
{header(L, alts, current="blog")}
<main id="main">
<div class="wrap">
 <nav class="crumbs" aria-label="{esc(L.t("crumb.aria"))}"><ol><li><a href="{L.home()}">{tx(L.t("crumb.home"))}</a></li><li>{tx(L.t("crumb.guides"))}</li></ol></nav>
 <header class="page-head">
  <div class="kicker">{tx(L.t("blog.kicker"))}</div>
  <h1>{tx(L.t("blog.h1"))}</h1>
  <p>{tx(L.t("blog.intro", n=len(posts)))}</p>
  <nav class="cat-nav" aria-label="{esc(L.t("blog.cat_nav"))}">{cats}</nav>
 </header>
 {"".join(blocks)}
</div>
<section class="section"><div class="wrap"><div class="cta"><h2>{tx(L.t("cta.blog.h"))}</h2><p>{tx(L.t("cta.blog.p"))}</p><div class="cta-links"><a class="btn" href="{esc(L.meetily("https://meetily.ai/enterprise"))}" target="_blank" rel="noopener">{tx(L.t("cta.talk"))}</a><a class="btn secondary" href="{esc(L.meetily("https://meetily.ai/downloads"))}" target="_blank" rel="noopener">{tx(L.t("cta.download"))}</a></div></div></div></section>
</main>
{footer(L, alts)}
</body>
</html>
'''
    write(L.blog().lstrip("/") + "index.html", page)


def render_404(L, langs):
    alts = {x.code: SITE + x.home() for x in langs}
    page = head(L, L.t("404.title"), L.t("404.desc"), f"{SITE}/404.html", f"{SITE}/assets/img/og-home.jpg", {}, robots="noindex,follow") + f'''
<body>
{header(L, alts)}
<main id="main"><div class="wrap notfound"><div class="kicker">404</div><h1>{tx(L.t("404.h1"))}</h1><p class="dek" style="margin:0 auto 24px">{tx(L.t("404.p"))}</p><a class="btn" href="{L.blog()}">{tx(L.t("404.btn"))}</a></div></main>
{footer(L, alts)}
</body>
</html>
'''
    write("404.html", page)


def rfc822(iso_date):
    return dt.datetime.fromisoformat(iso_date).strftime("%a, %d %b %Y 09:00:00 +0000")


def render_feed(L, posts):
    loc = [localized_post(L, p) for p in posts]
    items = "".join(f'''<item><title>{esc(q["title"])}</title><link>{SITE}{q["url"]}</link><guid isPermaLink="true">{SITE}{q["url"]}</guid><pubDate>{rfc822(q["published"])}</pubDate><category>{tx(L.cat(q["category"]))}</category><description>{esc(q["description"])}</description></item>''' for q in loc)
    write(f"{L.prefix.lstrip('/')}/feed.xml".lstrip("/"), f'''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>{tx(L.t("site_name"))}</title><link>{SITE}{L.home()}</link><atom:link href="{SITE}{L.prefix}/feed.xml" rel="self" type="application/rss+xml"/><description>{tx(L.t("feed.desc"))}</description><language>{"en-us" if L.code == "en" else L.m["html"].lower()}</language><lastBuildDate>{rfc822(TODAY)}</lastBuildDate>{items}</channel></rss>
''')


def render_site_files(posts, langs):
    multi = len(langs) > 1
    ns = ' xmlns:xhtml="http://www.w3.org/1999/xhtml"' if multi else ""
    entries = []
    groups = [alternates("home", None, langs), alternates("blog", None, langs)] + [alternates("post", p, langs) for p in posts]
    dates = [TODAY, TODAY] + [p["updated"] for p in posts]
    for alts, d in zip(groups, dates):
        for c, u in alts.items():
            links = ""
            if multi:
                links = "".join(f'<xhtml:link rel="alternate" hreflang="{LANGS[x]["html"]}" href="{v}"/>' for x, v in alts.items())
                links += f'<xhtml:link rel="alternate" hreflang="x-default" href="{alts["en"]}"/>'
            entries.append(f"<url><loc>{u}</loc><lastmod>{d}</lastmod>{links}</url>\n")
    write("sitemap.xml", f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"{ns}>\n' + "".join(entries) + "</urlset>\n")
    write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n")
    lines = ["# Meetily Enterprise Guide", "",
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
    if multi:
        lines += ["## Other languages"] + [f"- [{LANGS[x.code]['name']}]({SITE}{x.home()}): all guides in {LANGS[x.code]['name']}" for x in langs if x.code != "en"] + [""]
    en = langs[0]
    for name, anchor in CATEGORIES:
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


def cover_html(title, sub, label, motif, font, brand, lang="en", direction="ltr"):
    cjk = "h1,p,.pill{letter-spacing:0;word-break:auto-phrase;line-break:strict}h1{line-height:1.25;font-size:54px}" if lang == "ja" else ""
    seg = ""
    if lang == "zh-Hans":
        # auto-phrase only segments Japanese; mark Chinese word boundaries so lines break between words
        cjk = "h1,p,.pill{letter-spacing:0;word-break:keep-all;line-break:strict}h1{line-height:1.25;font-size:54px}p{text-wrap:balance}"
        seg = ("<script>const s=new Intl.Segmenter('zh',{granularity:'word'});"
               "document.querySelectorAll('h1,p').forEach(e=>{e.innerHTML=[...s.segment(e.textContent)]"
               ".map(x=>x.segment.replace(/&/g,'&amp;').replace(/</g,'&lt;')).join('<wbr>')})</script>")
    if lang == "ko":
        cjk = "h1,p,.pill{letter-spacing:0;word-break:keep-all}h1{line-height:1.3;font-size:56px}"
    if direction == "rtl":
        cjk += ("*{letter-spacing:0!important}h1{line-height:1.35;font-size:56px}p{line-height:1.6}"
                ".pill,.text,.brand{left:auto;right:72px}.card{right:auto;left:70px;transform:rotate(2deg)}"
                "body{background:radial-gradient(circle at 14% 8%,#e5d9ff 0,transparent 34%),linear-gradient(215deg,#eae2f8 0%,#f8f4fc 55%,#d9f6ed 100%)}")
    extra = os.environ.get("COVER_FONT_EXTRA")
    face2 = f'@font-face{{font-family:CoverX;src:url("file://{extra}") format("truetype");font-weight:100 900}}' if extra else ""
    return f'''<!DOCTYPE html><html lang="{lang}" dir="{direction}"><head><meta charset="utf-8"><style>
@font-face{{font-family:InterC;src:url("file://{font}") format("truetype");font-weight:100 900}}{face2}
*{{margin:0;box-sizing:border-box}}
html,body{{width:1200px;height:630px}}
body{{font-family:InterC,CoverX,sans-serif;background:radial-gradient(circle at 86% 8%,#e5d9ff 0,transparent 34%),linear-gradient(145deg,#eae2f8 0%,#f8f4fc 55%,#d9f6ed 100%);position:relative;overflow:hidden;color:#1f1b3a}}
.pill{{position:absolute;left:72px;top:64px;display:inline-flex;align-items:center;gap:10px;border:1px solid #ddd2f3;background:#ffffffb3;padding:9px 16px;border-radius:999px;font-size:17px;font-weight:500;letter-spacing:.06em;color:#57418f;text-transform:uppercase}}
.pill i{{width:9px;height:9px;border-radius:50%;background:#26b995;display:block}}
.text{{position:absolute;left:72px;top:150px;width:650px}}
h1{{font-weight:500;font-size:60px;line-height:1.08;letter-spacing:-0.032em;color:#1f1b3a;text-wrap:balance}}
p{{margin-top:24px;font-weight:400;font-size:26px;line-height:1.4;letter-spacing:-0.01em;color:#5e5674;max-width:600px;text-wrap:pretty}}
.brand{{position:absolute;left:72px;bottom:56px;font-size:19px;font-weight:500;letter-spacing:-.01em;color:#6b6280}}
.brand b{{font-weight:600;color:#1f1b3a}}
.card{{position:absolute;right:70px;top:120px;width:380px;height:390px;background:#ffffffd9;border:1px solid #e6ddf1;border-radius:34px;box-shadow:0 30px 80px #44336c1f;transform:rotate(-2deg);display:flex;align-items:center;justify-content:center}}
{cjk}</style></head><body>
<div class="pill"><i></i>{esc(label)}</div>
<div class="text"><h1>{esc(title).replace("-", "&#8209;")}</h1><p>{esc(sub)}</p></div>
<div class="brand">{brand}</div>
<div class="card"><svg width="300" height="300" viewBox="0 0 360 360" xmlns="http://www.w3.org/2000/svg">{MOTIFS[motif]}</svg></div>
{seg}</body></html>'''


def render_cover(L, name, title, sub, label, motif):
    font = os.environ.get("COVER_FONT")
    chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    tmp = os.environ.get("COVER_TMP", "/tmp")
    if motif not in MOTIFS:
        errors.append(f"cover {name}: unknown motif {motif}")
        return
    tag = f"{L.code}-{name}"
    src = os.path.join(tmp, f"cover-{tag}.html")
    png = os.path.join(tmp, f"cover-{tag}.png")
    open(src, "w").write(cover_html(title, sub, label, motif, font, L.rich("cover.brand").replace("<strong>", "<b>").replace("</strong>", "</b>"),
                                    L.m["html"], L.m["dir"]))
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    "--window-size=1200,630", f"--screenshot={png}", f"file://{src}"], check=True, capture_output=True)
    out = os.path.join(ROOT, "assets", "img")
    if name == "og-home":
        dest, fname = out, ("og-home" if L.code == "en" else f"og-home-{L.code}")
    else:
        dest, fname = os.path.join(out, "covers", *([] if L.code == "en" else [L.code])), name
    os.makedirs(dest, exist_ok=True)
    subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "82", png, "--out", os.path.join(dest, f"{fname}.jpg")], check=True, capture_output=True)
    if name != "og-home":
        subprocess.run(["cwebp", "-quiet", "-q", "82", png, "-o", os.path.join(dest, f"{fname}.webp")], check=True)
        subprocess.run(["cwebp", "-quiet", "-q", "80", "-resize", "600", "0", png, "-o", os.path.join(dest, f"{fname}-600.webp")], check=True)


# ---------------------------------------------------------------- main

def write(rel, content):
    path = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def load_strings(code):
    """Translated segments for a language, or None if the language is not built yet."""
    path = os.path.join(SRC, "locales", code, "strings.json")
    if not os.path.exists(path):
        return None
    return json.load(open(path, encoding="utf-8"))


def validate_lang(L, posts):
    """A translated page must cover every English segment and keep slugs a-z."""
    missing = 0
    for p in posts:
        n = p["post_no"]
        for sid, *_ in i18n.segments(p["body"], f"p{n}"):
            if sid not in L.s:
                missing += 1
        if L.m["latin"]:
            sl = L.s.get(f"p{n}.slug", "")
            if sl and not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", sl):
                errors.append(f"{L.code}: slug for p{n} is not plain a-z: {sl!r}")
    if missing:
        warnings.append(f"{L.code}: {missing} body segments still in English")
    slugs = [L.slug(p) for p in posts]
    if len(set(slugs)) != len(slugs):
        errors.append(f"{L.code}: duplicate slugs")


def main():
    posts = load_posts()
    by_slug = {p["slug"]: p for p in posts}
    for p in posts:
        validate_post(p, set(by_slug))
    if errors:
        print("ERRORS:\n  " + "\n  ".join(errors))
        sys.exit(1)
    live = ["en"] + [c for c in LANGS if c != "en" and load_strings(c) is not None]
    langs = [Lang(c, load_strings(c) or {}, live) for c in live]
    for L in langs[1:]:
        validate_lang(L, posts)
    for L in langs:
        for p in posts:
            render_post(L, p, by_slug, langs, langs)
        render_home(L, posts, by_slug, langs, langs)
        render_blog_index(L, posts, by_slug, langs, langs)
        render_feed(L, posts)
    render_404(langs[0], langs)
    render_site_files(posts, langs)
    if "--covers" in sys.argv:
        only = os.environ.get("COVER_LANGS")
        for L in langs:
            if only and L.code not in only.split(","):
                continue
            for p in posts:
                q = localized_post(L, p)
                render_cover(L, p["slug"], q["cover_title"], q["cover_sub"], L.t("cover.label", category=L.cat(p["category"])), p["cover_motif"])
            render_cover(L, "og-home", L.t("og_home.title"), L.t("og_home.sub"), L.t("og_home.label"), "network")
    # stale output check: blog folders with no source
    for L in langs:
        bdir = os.path.join(ROOT, L.blog().strip("/"))
        known = {L.slug(p) for p in posts}
        for d in os.listdir(bdir):
            if os.path.isdir(os.path.join(bdir, d)) and d not in known:
                warnings.append(f"{L.blog()}{d}/ has no source post (stale output)")
    if errors:
        print("ERRORS:\n  " + "\n  ".join(errors))
        sys.exit(1)
    print(f"Built {len(posts)} posts in {len(langs)} language(s): {', '.join(live)}.")
    for p in posts:
        print(f"  {p.get('post_no', '?'):>2} {p['slug']}: {p['words']} words, {len(p['sources'])} sources, {len(p['faq'])} FAQs")
    if warnings:
        print("WARNINGS:\n  " + "\n  ".join(warnings))


if __name__ == "__main__":
    main()
