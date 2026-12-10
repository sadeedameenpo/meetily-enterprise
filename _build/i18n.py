"""Split HTML fragments into translatable text segments, and put translations back.

A segment is a run of text plus inline markup inside one block element (a paragraph,
list item, table cell, heading...). Inline markup is written with simple markers so a
translator never edits HTML:

    <strong>x</strong>, <b>x</b>   ->  **x**
    <em>x</em>, <i>x</i>           ->  *x*
    <code>x</code>                 ->  `x`
    <a ...>x</a>                   ->  {a1}x{/a1}      (attributes kept from the English page)
    <a class="ref" ...>[3]</a>     ->  [3]             (citation)
    <span ...>x</span> and others  ->  {s1}x{/s1}
    <br>                           ->  {br}

Translatable attributes (aria-label, alt, title, placeholder) become their own segments.
Injection replaces each segment's exact byte span, so everything else is untouched.
"""
import html
import re
from html.parser import HTMLParser

INLINE = {"a", "strong", "b", "em", "i", "code", "span", "small", "br", "sup", "sub", "time", "tspan", "abbr", "kbd", "mark", "u", "s"}
VOID = {"br", "img", "input", "meta", "link", "hr", "source", "wbr", "area", "col", "embed", "param", "track"}
ATTRS = ("aria-label", "alt", "title", "placeholder")
BOLD, ITAL = {"strong", "b"}, {"em", "i"}


class Node:
    __slots__ = ("tag", "attrs", "start", "inner_start", "inner_end", "end", "children", "parent", "raw_start")

    def __init__(self, tag, attrs, start, inner_start, parent, raw_start=""):
        self.tag, self.attrs, self.start, self.inner_start, self.parent = tag, attrs, start, inner_start, parent
        self.inner_end = self.end = inner_start
        self.children = []
        self.raw_start = raw_start


class Text:
    __slots__ = ("start", "end")

    def __init__(self, start, end):
        self.start, self.end = start, end


class Comment:
    __slots__ = ("start", "end")

    def __init__(self, start, end):
        self.start, self.end = start, end


class _Tree(HTMLParser):
    def __init__(self, src):
        super().__init__(convert_charrefs=False)
        self.src = src
        self.line_starts = [0]
        for m in re.finditer("\n", src):
            self.line_starts.append(m.end())
        self.root = Node("#root", [], 0, 0, None)
        self.cur = self.root

    def off(self):
        line, col = self.getpos()
        return self.line_starts[line - 1] + col

    def _text(self, raw):
        s = self.off()
        self.cur.children.append(Text(s, s + len(raw)))

    def handle_starttag(self, tag, attrs):
        s = self.off()
        raw = self.get_starttag_text()
        n = Node(tag, attrs, s, s + len(raw), self.cur, raw)
        self.cur.children.append(n)
        if tag not in VOID:
            self.cur = n
        else:
            n.inner_end = n.end = s + len(raw)

    def handle_startendtag(self, tag, attrs):
        s = self.off()
        raw = self.get_starttag_text()
        n = Node(tag, attrs, s, s + len(raw), self.cur, raw)
        n.inner_end = n.end = s + len(raw)
        self.cur.children.append(n)

    def handle_endtag(self, tag):
        s = self.off()
        node = self.cur
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is self.root:
            return
        # close any unclosed children implicitly
        c = self.cur
        while c is not node:
            c.inner_end = c.end = s
            c = c.parent
        node.inner_end = s
        node.end = self.src.index(">", s) + 1
        self.cur = node.parent

    def handle_data(self, data):
        self._text(data)

    def handle_entityref(self, name):
        self._text(f"&{name};")

    def handle_charref(self, name):
        self._text(f"&#{name};")

    def handle_comment(self, data):
        s = self.off()
        self.cur.children.append(Comment(s, s + len(data) + 7))


def parse(src):
    t = _Tree(src)
    t.feed(src)
    t.close()
    return t.root


def _has_text(src, items):
    for it in items:
        if isinstance(it, Text) and src[it.start:it.end].strip():
            return True
        if isinstance(it, Node) and _has_text(src, it.children):
            return True
    return False


def _encode(src, items, ctx):
    """Render a run of inline items as marker text. ctx collects the tag table for injection."""
    out = []
    for it in items:
        if isinstance(it, Text):
            out.append(html.unescape(src[it.start:it.end]))
        elif isinstance(it, Comment):
            continue
        elif it.tag == "br":
            out.append("{br}")
            ctx["tags"].append(("br", it.raw_start, ""))
        elif it.tag == "a" and dict(it.attrs).get("class") == "ref":
            out.append(html.unescape(src[it.inner_start:it.inner_end]).strip())
            ctx["refs"].append(src[it.start:it.end])
        else:
            inner = _encode(src, it.children, ctx)
            end_raw = src[it.inner_end:it.end]
            if it.tag in BOLD:
                out.append(f"**{inner}**")
                ctx["tags"].append(("b", it.raw_start, end_raw))
            elif it.tag in ITAL:
                out.append(f"*{inner}*")
                ctx["tags"].append(("i", it.raw_start, end_raw))
            elif it.tag == "code":
                out.append(f"`{inner}`")
                ctx["tags"].append(("c", it.raw_start, end_raw))
            else:
                k = "a" if it.tag == "a" else "s"
                ctx["n"][k] += 1
                n = ctx["n"][k]
                ctx["named"][f"{k}{n}"] = (it.raw_start, end_raw)
                out.append(f"{{{k}{n}}}{inner}{{/{k}{n}}}")
    return "".join(out)


def _tagname(node):
    if node.tag in ("text", "title", "desc"):
        return "svg"
    return node.tag


def segments(src, prefix):
    """Return [(id, text, (start, end), ctx)] for a fragment, in document order."""
    root = parse(src)
    out = []
    counters = {}

    def nid(tag):
        counters[tag] = counters.get(tag, 0) + 1
        return f"{prefix}.{tag}.{counters[tag]}"

    def attrs_of(node):
        if node.tag == "#root":
            return
        for name in ATTRS:
            for k, v in node.attrs:
                if k == name and v and v.strip() and not (name == "title" and node.tag == "svg"):
                    m = re.search(r'\s' + re.escape(name) + r'="([^"]*)"', node.raw_start)
                    if not m:
                        continue
                    s = node.start + m.start(1)
                    out.append((nid("attr"), html.unescape(m.group(1)), (s, s + len(m.group(1))), {"attr": True}))

    def walk(node):
        attrs_of(node)
        run = []

        def flush():
            if run and _has_text(src, run):
                items = list(run)
                # trim whitespace-only text at the edges
                while items and isinstance(items[0], (Text, Comment)) and not (isinstance(items[0], Text) and src[items[0].start:items[0].end].strip()):
                    items.pop(0)
                while items and isinstance(items[-1], (Text, Comment)) and not (isinstance(items[-1], Text) and src[items[-1].start:items[-1].end].strip()):
                    items.pop()
                start, end = items[0].start, items[-1].end
                # trim leading/trailing whitespace inside edge text nodes
                while src[start].isspace():
                    start += 1
                while src[end - 1].isspace():
                    end -= 1
                ctx = {"tags": [], "refs": [], "named": {}, "n": {"a": 0, "s": 0}}
                text = _encode(src, items, ctx)
                text = re.sub(r"\s+", " ", text).strip()
                out.append((nid(_tagname(node)), text, (start, end), ctx))
            run.clear()

        for ch in node.children:
            if isinstance(ch, Node) and ch.tag not in INLINE:
                flush()
                if ch.tag in ("script", "style"):
                    continue
                walk(ch)
            else:
                if isinstance(ch, Node):
                    for sub in _iter_nodes(ch):
                        attrs_of_inline_warn(sub)
                run.append(ch)
        flush()

    def attrs_of_inline_warn(node):
        for name in ATTRS:
            if any(k == name and v for k, v in node.attrs):
                out.append((nid("attr"), html.unescape(dict(node.attrs)[name]), None, {"attr": True, "inline": True}))

    walk(root)
    return out


def _iter_nodes(node):
    yield node
    for c in node.children:
        if isinstance(c, Node):
            yield from _iter_nodes(c)


def _esc(t):
    t = t.replace("&", "&amp;")
    return t.replace("<", "&lt;").replace(">", "&gt;")


_TOKEN = re.compile(r"\{br\}|\{(/?)([as]\d+)\}|\*\*|\*|`|\[(\d+)\]")


def decode(text, ctx, errors, sid):
    """Turn marker text back into HTML using the English segment's tag table."""
    if ctx.get("attr"):
        return html.escape(text, quote=True)
    tags = {"b": [], "i": [], "c": [], "br": []}
    for kind, start, end in ctx["tags"]:
        tags[kind].append((start, end))
    refs = {}
    for r in ctx["refs"]:
        m = re.search(r">\s*\[(\d+)\]\s*<", r)
        if m:
            refs[m.group(1)] = r
    pos = {"b": 0, "i": 0, "c": 0, "br": 0}
    open_ = {"b": False, "i": False, "c": False}
    out, last = [], 0
    for m in _TOKEN.finditer(text):
        out.append(_esc(text[last:m.start()]))
        last = m.end()
        tok = m.group(0)
        if tok == "{br}":
            lst = tags["br"]
            out.append(lst[min(pos["br"], len(lst) - 1)][0] if lst else "<br>")
            pos["br"] += 1
        elif m.group(2):
            key = m.group(2)
            if key not in ctx["named"]:
                errors.append(f"{sid}: unknown marker {{{key}}}")
                continue
            s, e = ctx["named"][key]
            out.append(e if m.group(1) else s)
        elif m.group(3):
            n = m.group(3)
            out.append(refs.get(n) or html.escape(tok))
            if n not in refs:
                errors.append(f"{sid}: citation [{n}] not in English segment")
        else:
            kind = {"**": "b", "*": "i", "`": "c"}[tok]
            lst = tags[kind]
            if not lst:
                out.append(html.escape(tok))
                continue
            i = min(pos[kind], len(lst) - 1)
            if open_[kind]:
                out.append(lst[i][1])
                pos[kind] += 1
                open_[kind] = False
            else:
                out.append(lst[i][0])
                open_[kind] = True
    out.append(_esc(text[last:]))
    return "".join(out)


def check_markers(en, tr, sid):
    """Same markers and citations in both versions (order may differ)."""
    probs = []
    if sorted(re.findall(r"\{/?[as]\d+\}", en)) != sorted(re.findall(r"\{/?[as]\d+\}", tr)):
        probs.append(f"{sid}: link/span markers differ")
    if sorted(re.findall(r"\[\d+\]", en)) != sorted(re.findall(r"\[\d+\]", tr)):
        probs.append(f"{sid}: citations differ")
    if tr.count("**") != en.count("**"):
        probs.append(f"{sid}: bold markers differ")
    if len(re.findall(r"(?<!\*)\*(?!\*)", tr)) != len(re.findall(r"(?<!\*)\*(?!\*)", en)):
        probs.append(f"{sid}: italic markers differ (don't add or drop *…*)")
    if tr.count("`") != en.count("`"):
        probs.append(f"{sid}: code markers differ")
    return probs


def inject(src, segs, translations, errors):
    """Replace each segment's span with its translation. segs from segments(src, ...)."""
    edits = []
    for sid, en_text, span, ctx in segs:
        if span is None or sid not in translations:
            continue
        tr = translations[sid]
        if not ctx.get("attr"):
            errors.extend(check_markers(en_text, tr, sid))
        edits.append((span, decode(tr, ctx, errors, sid)))
    edits.sort(key=lambda e: e[0][0], reverse=True)
    out = src
    for (s, e), rep in edits:
        out = out[:s] + rep + out[e:]
    return out
