#!/usr/bin/env python3
"""Builds the profile SVGs from live GitHub data.

Run locally with a token in GITHUB_TOKEN (or GH_TOKEN), or let the
`profile` workflow run it every day. Writes:

  assets/apple/hero-{light,dark}.svg
  assets/apple/stats-{light,dark}.svg
  assets/apple/activity-{light,dark}.svg
  assets/apple/languages-{light,dark}.svg
  assets/apple/data.json

Standard library only. No external fonts or images.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from collections import Counter
from pathlib import Path

USER = os.environ.get("PROFILE_USER", "titan717")
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "apple"
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
# Without a token in the environment, requests go through the `gh` CLI.

FONT = "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'SF Pro Text', 'Helvetica Neue', Helvetica, Arial, sans-serif"

THEMES = {
    "light": dict(bg="#ffffff", tile="#f5f5f7", ink="#1d1d1f", sub="#6e6e73", faint="#d2d2d7",
                  blue="#0071e3", empty="#e8e8ed", chip="#ffffff", scale=["#e8e8ed", "#b9d6f7", "#6fb0f0", "#2f8ae8", "#0071e3"]),
    "dark": dict(bg="#000000", tile="#1d1d1f", ink="#f5f5f7", sub="#a1a1a6", faint="#424245",
                 blue="#2997ff", empty="#2c2c2e", chip="#2c2c2e", scale=["#2c2c2e", "#0b3a66", "#0f5ea8", "#1f7fdc", "#2997ff"]),
}

LANG_COLORS = {"TypeScript": "#3178c6", "CSS": "#663399", "Go": "#00add8", "JavaScript": "#f1e05a",
               "Python": "#3572a5", "Kotlin": "#a97bff", "Shell": "#89e051", "HTML": "#e34c26"}


# ---------------------------------------------------------------- data

class _Resp:
    def __init__(self, headers, body):
        self.headers, self.body = headers, body


def _gh(args):
    return subprocess.check_output(["gh", "api", *args], text=True)


def api(path, raw=False):
    if not TOKEN:
        if raw:
            out = _gh(["-i", path.lstrip("/")])
            head, _, body = out.partition("\r\n\r\n") if "\r\n\r\n" in out else out.partition("\n\n")
            hdrs = {}
            for line in head.splitlines()[1:]:
                k, _, v = line.partition(":")
                hdrs[k.strip().title()] = v.strip()
            return _Resp(hdrs, body)
        return json.loads(_gh([path.lstrip("/")]))
    req = urllib.request.Request("https://api.github.com" + path,
                                 headers={"Authorization": f"Bearer {TOKEN}",
                                          "Accept": "application/vnd.github+json",
                                          "User-Agent": "profile-builder"})
    with urllib.request.urlopen(req) as r:
        body = r.read().decode()
        return _Resp(dict(r.headers), body) if raw else json.loads(body)


def count(path):
    """Count items of a paginated list using per_page=1 and the Link header."""
    sep = "&" if "?" in path else "?"
    r = api(f"{path}{sep}per_page=1", raw=True)
    link = r.headers.get("Link") or ""
    m = re.search(r'[?&]page=(\d+)>; rel="last"', link)
    if m:
        return int(m.group(1))
    return len(json.loads(r.body))


def graphql(q):
    if not TOKEN:
        return json.loads(_gh(["graphql", "-f", f"query={q}"]))["data"]
    req = urllib.request.Request("https://api.github.com/graphql", data=json.dumps({"query": q}).encode(),
                                 headers={"Authorization": f"Bearer {TOKEN}", "User-Agent": "profile-builder"})
    with urllib.request.urlopen(req) as r:
        return json.load(r)["data"]


EXT = {".ts": "TypeScript", ".tsx": "TypeScript", ".go": "Go", ".css": "CSS", ".js": "JavaScript",
       ".jsx": "JavaScript", ".mjs": "JavaScript", ".py": "Python", ".kt": "Kotlin", ".rs": "Rust",
       ".sh": "Shell", ".java": "Java", ".html": "HTML"}
SKIP = {"node_modules", "dist", "build", ".next", "vendor", ".git", "out", "coverage", "media"}


# Tools: (icon slug, label, group, how to spot it in a repository)
TOOLS = [
    ("typescript", "TypeScript", "Languages", ("lang", "TypeScript")),
    ("go", "Go", "Languages", ("lang", "Go")),
    ("javascript", "JavaScript", "Languages", ("lang", "JavaScript")),
    ("kotlin", "Kotlin", "Languages", ("lang", "Kotlin")),
    ("rust", "Rust", "Languages", ("lang", "Rust")),
    ("python", "Python", "Languages", ("lang", "Python")),
    ("css", "CSS", "Languages", ("lang", "CSS")),
    ("html5", "HTML", "Languages", ("lang", "HTML")),
    ("react", "React", "Interface", ("dep", "react")),
    ("vite", "Vite", "Interface", ("dep", "vite")),
    ("nextdotjs", "Next.js", "Interface", ("dep", "next")),
    ("tailwindcss", "Tailwind CSS", "Interface", ("dep", "tailwindcss")),
    ("reactrouter", "React Router", "Interface", ("dep", "react-router-dom", "wouter")),
    ("reactquery", "TanStack Query", "Interface", ("dep", "@tanstack/react-query")),
    ("lucide", "Lucide", "Interface", ("dep", "lucide-react")),
    ("pwa", "PWA", "Interface", ("dep", "vite-plugin-pwa"), ("file", "src/app/manifest.ts")),
    ("preact", "Preact", "Interface", ("dep", "preact")),
    ("threedotjs", "Three.js", "Interface", ("dep", "three")),
    ("framer", "Motion", "Interface", ("dep", "framer-motion", "motion")),
    ("swr", "SWR", "Interface", ("dep", "swr")),
    ("nodedotjs", "Node.js", "Server", ("dep", "tsx", "@types/node")),
    ("fastify", "Fastify", "Server", ("dep", "fastify")),
    ("hono", "Hono", "Server", ("dep", "hono")),
    ("zod", "Zod", "Server", ("dep", "zod")),
    ("postgresql", "PostgreSQL", "Server", ("dep", "pg", "@electric-sql/pglite")),
    ("supabase", "Supabase", "Server", ("dep", "@supabase/realtime-js", "@supabase/supabase-js")),
    ("redis", "Redis", "Server", ("dep", "ioredis", "redis")),
    ("livekit", "LiveKit", "Server", ("dep", "livekit-client", "livekit-server-sdk")),
    ("jsonwebtokens", "JWT", "Server", ("dep", "jsonwebtoken", "jose"), ("text", "go.mod", "golang-jwt")),
    ("openapiinitiative", "OpenAPI", "Server", ("file", "openapi")),
    ("cheerio", "Cheerio", "Server", ("dep", "cheerio")),
    ("android", "Android", "Ship", ("file", "android", "native/mobile/android")),
    ("capacitor", "Capacitor", "Ship", ("dep", "@capacitor/core")),
    ("tauri", "Tauri", "Ship", ("file", "native/desktop/src-tauri", "src-tauri")),
    ("vercel", "Vercel", "Ship", ("file", "vercel.json")),
    ("githubactions", "GitHub Actions", "Ship", ("file", ".github/workflows")),
    ("docker", "Docker", "Ship", ("file", "Dockerfile")),
    ("pnpm", "pnpm", "Ship", ("file", "pnpm-lock.yaml")),
    ("railway", "Railway", "Ship", ("file", "railway.json")),
    ("render", "Render", "Ship", ("file", "render.yaml")),
    ("vitest", "Vitest", "Quality", ("dep", "vitest")),
    ("testinglibrary", "Testing Library", "Quality", ("dep", "@testing-library/react")),
    ("eslint", "ESLint", "Quality", ("dep", "eslint")),
    ("prettier", "Prettier", "Quality", ("dep", "prettier")),
]
GROUPS = [("Languages", "What it is written in."), ("Interface", "What people see and touch."),
          ("Server", "What answers the requests."), ("Ship", "How it reaches devices."),
          ("Quality", "How it stays working.")]


def tools_in(dest, loc):
    deps = set()
    for root, dirs, files in os.walk(dest):
        dirs[:] = [d for d in dirs if d not in SKIP]
        if root[len(str(dest)):].count(os.sep) > 4:
            dirs[:] = []
        if "package.json" in files:
            try:
                pj = json.load(open(os.path.join(root, "package.json")))
                deps |= set(pj.get("dependencies") or {}) | set(pj.get("devDependencies") or {})
            except (OSError, ValueError):
                pass
    found = []
    for slug, _, _, *rules in TOOLS:
        for kind, *vals in rules:
            if kind == "lang" and loc.get(vals[0], 0) >= 40:
                found.append(slug); break
            if kind == "dep" and deps & set(vals):
                found.append(slug); break
            if kind == "file" and any((Path(dest) / v).exists() for v in vals):
                found.append(slug); break
            if kind == "text":
                hits = [p for p in Path(dest).rglob(vals[0]) if "node_modules" not in p.parts]
                if any(vals[1] in p.read_text(errors="ignore") for p in hits):
                    found.append(slug); break
    return found


def lines_of_code(repo, tmp):
    dest = Path(tmp) / repo
    subprocess.run(["git", "clone", "-q", "--depth", "1", (f"https://x-access-token:{TOKEN}@github.com/{USER}/{repo}.git" if TOKEN else f"https://github.com/{USER}/{repo}.git"), str(dest)],
                   check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    c = Counter()
    for root, dirs, files in os.walk(dest):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for f in files:
            ext = os.path.splitext(f)[1]
            if ext not in EXT or ".min." in f:
                continue
            p = os.path.join(root, f)
            try:
                head = open(p, "rb").read(512)
                if b"\x00" in head or (ext == ".ts" and head[:1] == b"\x47"):
                    continue  # binary or MPEG-TS video segment
                c[EXT[ext]] += sum(1 for line in open(p, errors="ignore") if line.strip())
            except OSError:
                pass
    return c, tools_in(dest, c)


def collect():
    repos = [r for r in api(f"/users/{USER}/repos?per_page=100&type=owner") if not r["fork"]]
    data = graphql('{user(login:"%s"){createdAt contributionsCollection{totalCommitContributions '
                   'totalPullRequestContributions totalRepositoriesWithContributedCommits '
                   'contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}' % USER)
    cc = data["user"]["contributionsCollection"]
    joined = data["user"]["createdAt"][:10]
    days = [d for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    releases, langs, per_repo = 0, Counter(), {}
    with tempfile.TemporaryDirectory() as tmp:
        for r in repos:
            n = r["name"]
            try:
                rel = count(f"/repos/{USER}/{n}/releases")
            except Exception:
                rel = 0
            releases += rel
            loc, tools = lines_of_code(n, tmp) if r["size"] else (Counter(), [])
            langs += loc
            try:
                commits = count(f"/repos/{USER}/{n}/commits") if r["size"] else 0
            except Exception:
                commits = 0
            shipped = []
            if rel:
                try:
                    shipped = [dict(tag=x["tag_name"], name=x.get("name") or x["tag_name"],
                                    date=(x.get("published_at") or x["created_at"])[:10])
                               for x in api(f"/repos/{USER}/{n}/releases?per_page=100") if not x.get("draft")]
                    releases += len(shipped) - rel  # drafts are not shipped
                    rel = len(shipped)
                except Exception:
                    shipped = []
            per_repo[n] = dict(releases=rel, lines=sum(loc.values()), stars=r["stargazers_count"],
                               commits=commits, tools=tools, created=r["created_at"][:10],
                               pushed=r["pushed_at"][:10], languages=dict(loc.most_common(4)),
                               shipped=shipped)
    return dict(
        generated=dt.date.today().isoformat(),
        joined=joined,
        commits=cc["totalCommitContributions"],
        pulls=cc["totalPullRequestContributions"],
        contributions=cc["contributionCalendar"]["totalContributions"],
        active_repos=cc["totalRepositoriesWithContributedCommits"],
        public_repos=len(repos),
        releases=releases,
        lines=sum(langs.values()),
        languages=dict(langs.most_common()),
        repos=per_repo,
        days=[d for d in days if d["date"] >= joined],
    )


# ---------------------------------------------------------------- drawing helpers

def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def fmt(n):
    return f"{n:,}"


def short(n):
    if n >= 1000:
        v = n / 1000
        return (f"{v:.0f}K" if v >= 100 else f"{v:.1f}K").replace(".0K", "K")
    return str(n)


def svg(w, h, body, t, label, extra_css="", bg=True):
    css = f"""
text{{font-family:{FONT};fill:{t['ink']}}}
.sub{{fill:{t['sub']}}}
.blue{{fill:{t['blue']}}}
.up{{animation:up .9s cubic-bezier(.22,.61,.36,1) backwards}}
@keyframes up{{from{{opacity:0;transform:translateY(14px)}}}}
{extra_css}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
"""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{esc(label)}"><title>{esc(label)}</title><style>{css}</style>'
            + (f'<rect width="{w}" height="{h}" rx="28" fill="{t["bg"]}"/>' if bg else '') + f'{body}</svg>')


def d(i, base=0.0, step=0.08):
    return f'style="animation-delay:{base + i * step:.2f}s"'


# ---------------------------------------------------------------- hero

def hero(data, t):
    w, h = 1200, 420
    since = dt.date.fromisoformat(data["joined"]).strftime("%B %Y")
    body = f"""
<text x="600" y="130" text-anchor="middle" font-size="30" font-weight="600" class="up sub" {d(0)}>titan717</text>
<text x="600" y="218" text-anchor="middle" font-size="76" font-weight="700" letter-spacing="-2.4" class="up" {d(1)}>Ideas, shipped.</text>
<text x="600" y="276" text-anchor="middle" font-size="26" font-weight="400" class="up sub" {d(2)}>Streaming apps, media APIs and calm messaging tools,</text>
<text x="600" y="312" text-anchor="middle" font-size="26" font-weight="400" class="up sub" {d(3)}>designed and built end to end since {since}.</text>
"""
    names = {"Panda.fun": "Panda.fun", "mercury": "Mercury", "ai.secrets": "the agents bridge"}
    last = max(((x["date"], n, x["tag"]) for n, r in data["repos"].items() for x in r.get("shipped", [])), default=None)
    if last:
        when = dt.date.fromisoformat(last[0]).strftime("%-d %B")
        body += (f'<g class="up" {d(4)}><text x="600" y="383" text-anchor="middle" font-size="19" font-weight="600" class="blue">'
                 f'Latest release: {esc(names.get(last[1], last[1]))} {esc(last[2])}, {when}</text></g>')
    return svg(w, h, body, t, "titan717. Ideas, shipped.")


# ---------------------------------------------------------------- stats bento

def stats(data, t):
    w, h = 1200, 560
    g = 20
    tiles = []
    # big tile: commits
    big = f"""
<g class="up" {d(0)}>
<rect x="0" y="0" width="580" height="{h}" rx="28" fill="{t['tile']}"/>
<text x="48" y="80" font-size="24" font-weight="600">Commits</text>
<text x="48" y="112" font-size="20" class="sub">in the past year</text>
<text x="44" y="330" font-size="150" font-weight="700" letter-spacing="-6">{fmt(data['commits'])}</text>
<text x="48" y="400" font-size="22" class="sub">across {data['active_repos']} repositories, plus</text>
<text x="48" y="432" font-size="22" class="sub">{fmt(data['pulls'])} pull requests merged and opened.</text>
<text x="48" y="500" font-size="22" font-weight="600" class="blue">{fmt(data['contributions'])} contributions in total</text>
</g>"""
    tiles.append(big)
    x2 = 580 + g
    tw = w - x2
    th = (h - g) / 2
    tiles.append(f"""
<g class="up" {d(1)}>
<rect x="{x2}" y="0" width="{tw}" height="{th}" rx="28" fill="{t['tile']}"/>
<text x="{x2 + 44}" y="70" font-size="24" font-weight="600">Lines of code</text>
<text x="{x2 + 44}" y="100" font-size="20" class="sub">in my own public repositories</text>
<text x="{x2 + 40}" y="214" font-size="92" font-weight="700" letter-spacing="-3.5">{short(data['lines'])}</text>
</g>""")
    hw = (tw - g) / 2
    y3 = th + g
    tiles.append(f"""
<g class="up" {d(2)}>
<rect x="{x2}" y="{y3}" width="{hw}" height="{th}" rx="28" fill="{t['tile']}"/>
<text x="{x2 + 36}" y="{y3 + 66}" font-size="24" font-weight="600">Releases</text>
<text x="{x2 + 36}" y="{y3 + 96}" font-size="20" class="sub">tagged and shipped</text>
<text x="{x2 + 32}" y="{y3 + 210}" font-size="92" font-weight="700" letter-spacing="-3.5">{data['releases']}</text>
</g>
<g class="up" {d(3)}>
<rect x="{x2 + hw + g}" y="{y3}" width="{hw}" height="{th}" rx="28" fill="{t['tile']}"/>
<text x="{x2 + hw + g + 36}" y="{y3 + 66}" font-size="24" font-weight="600">Projects</text>
<text x="{x2 + hw + g + 36}" y="{y3 + 96}" font-size="20" class="sub">public, built by me</text>
<text x="{x2 + hw + g + 32}" y="{y3 + 210}" font-size="92" font-weight="700" letter-spacing="-3.5">{data['public_repos']}</text>
</g>""")
    return svg(w, h, "".join(tiles), t,
               f"{fmt(data['commits'])} commits in the past year, {short(data['lines'])} lines of code, "
               f"{data['releases']} releases, {data['public_repos']} public projects", bg=False)


# ---------------------------------------------------------------- activity heatmap

def activity(data, t):
    days = data["days"]
    first = dt.date.fromisoformat(days[0]["date"])
    start = first - dt.timedelta(days=(first.weekday() + 1) % 7)  # Sunday
    weeks = ((dt.date.fromisoformat(days[-1]["date"]) - start).days // 7) + 1
    cell, gap = 34, 8
    gx, gy = 48, 150
    gridw = weeks * (cell + gap) - gap
    w = 1200
    h = gy + 7 * (cell + gap) - gap + 70
    counts = [x["contributionCount"] for x in days]
    nz = sorted(c for c in counts if c)
    q = [nz[int(len(nz) * f)] for f in (0.25, 0.5, 0.75)] if nz else [1, 2, 3]
    best = max(days, key=lambda x: x["contributionCount"])
    active = sum(1 for c in counts if c)

    def level(c):
        if not c:
            return 0
        return 1 + sum(c > v for v in q)

    cells, months = [], []
    seen = set()
    for i, day in enumerate(days):
        dd = dt.date.fromisoformat(day["date"])
        wk = (dd - start).days // 7
        wd = (dd.weekday() + 1) % 7
        x = gx + wk * (cell + gap) + (1080 - gridw) / 2 if False else gx + wk * (cell + gap)
        y = gy + wd * (cell + gap)
        lv = level(day["contributionCount"])
        cells.append(f'<rect class="c" x="{x}" y="{y}" width="{cell}" height="{cell}" rx="9" fill="{t["scale"][lv]}" '
                     f'style="animation-delay:{0.3 + wk * 0.045:.2f}s"><title>{day["date"]}: {day["contributionCount"]}</title></rect>')
        if dd.month not in seen and dd.day <= 7:
            seen.add(dd.month)
            months.append(f'<text x="{x}" y="{gy - 16}" font-size="18" class="sub">{dd.strftime("%b")}</text>')
    rx = gx + gridw + 64
    side = f"""
<g class="up" {d(2)}>
<text x="{rx}" y="{gy + 30}" font-size="20" class="sub">Busiest day</text>
<text x="{rx}" y="{gy + 82}" font-size="52" font-weight="700" letter-spacing="-1.5">{best['contributionCount']}</text>
<text x="{rx}" y="{gy + 112}" font-size="20" class="sub">contributions, {dt.date.fromisoformat(best['date']).strftime('%-d %b')}</text>
<text x="{rx}" y="{gy + 180}" font-size="20" class="sub">Active days</text>
<text x="{rx}" y="{gy + 232}" font-size="52" font-weight="700" letter-spacing="-1.5">{active}</text>
<text x="{rx}" y="{gy + 262}" font-size="20" class="sub">of {len(days)} since joining</text>
</g>"""
    legend_x = gx
    legend = "".join(f'<rect x="{legend_x + 56 + i * 26}" y="{h - 44}" width="18" height="18" rx="5" fill="{c}"/>'
                     for i, c in enumerate(t["scale"]))
    legend = (f'<text x="{legend_x}" y="{h - 29}" font-size="16" class="sub">Less</text>{legend}'
              f'<text x="{legend_x + 56 + 5 * 26 + 6}" y="{h - 29}" font-size="16" class="sub">More</text>')
    body = f"""
<rect width="{w}" height="{h}" rx="28" fill="{t['tile']}"/>
<g class="up" {d(0)}><text x="48" y="70" font-size="24" font-weight="600">Every day, something ships.</text>
<text x="48" y="100" font-size="20" class="sub">Daily contributions since {first.strftime('%-d %B %Y')}.</text></g>
{''.join(months)}{''.join(cells)}{side}{legend}"""
    css = ".c{animation:pop .5s cubic-bezier(.22,.61,.36,1) backwards;transform-box:fill-box;transform-origin:center}" \
          "@keyframes pop{from{opacity:0;transform:scale(.6)}}"
    return svg(w, h, body, t, f"Contribution calendar: {active} active days, busiest day {best['contributionCount']}", css)


# ---------------------------------------------------------------- languages

def languages(data, t):
    w, h = 1200, 300
    langs = list(data["languages"].items())
    total = sum(v for _, v in langs)
    top = langs[:5]
    other = total - sum(v for _, v in top)
    if other:
        top.append(("Other", other))
    bx, by, bw, bh = 48, 140, w - 96, 22
    x = bx
    segs, keys = [], []
    for i, (name, v) in enumerate(top):
        sw = bw * v / total
        col = LANG_COLORS.get(name, t["faint"])
        segs.append(f'<rect class="seg" x="{x:.1f}" y="{by}" width="{max(sw - 3, 2):.1f}" height="{bh}" fill="{col}" '
                    f'style="animation-delay:{0.25 + i * 0.08:.2f}s"/>')
        x += sw
    kx = bx
    for i, (name, v) in enumerate(top):
        col = LANG_COLORS.get(name, t["faint"])
        pct = 100 * v / total
        label = f"{pct:.0f}%" if pct >= 1 else "<1%"
        keys.append(f'<g class="up" {d(i, 0.5, 0.06)}><circle cx="{kx + 7}" cy="{by + 78}" r="7" fill="{col}"/>'
                    f'<text x="{kx + 24}" y="{by + 85}" font-size="20" font-weight="600">{name}</text>'
                    f'<text x="{kx + 24}" y="{by + 112}" font-size="18" class="sub">{esc(label)}</text></g>')
        kx += 184
    body = f"""
<rect width="{w}" height="{h}" rx="28" fill="{t['tile']}"/>
<g class="up" {d(0)}><text x="48" y="70" font-size="24" font-weight="600">Mostly TypeScript.</text>
<text x="48" y="100" font-size="20" class="sub">Share of {short(total)} lines, by language.</text></g>
<clipPath id="bar"><rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="11"/></clipPath>
<g clip-path="url(#bar)">{''.join(segs)}</g>{''.join(keys)}"""
    css = ".seg{animation:grow .9s cubic-bezier(.22,.61,.36,1) backwards;transform-box:fill-box;transform-origin:left}" \
          "@keyframes grow{from{opacity:0;transform:scaleX(0)}}"
    return svg(w, h, body, t, "Languages by lines of code", css)


# ---------------------------------------------------------------- icons

ICONS = json.loads((Path(__file__).resolve().parent / "icons.json").read_text())
TOOL = {slug: (label, group) for slug, label, group, *_ in TOOLS}
KEEP = {"javascript"}  # filled marks that read fine on any ground


def _lum(hexs):
    r, g, b = (int(hexs[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _mix(hexs, to, k):
    a = [int(hexs[i:i + 2], 16) for i in (0, 2, 4)]
    b = [int(to[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join(f"{round(x + (y - x) * k):02x}" for x, y in zip(a, b))


def tint(slug, t):
    hexs = ICONS[slug]["hex"].lower()
    ground = t["chip"].lstrip("#")
    if slug in KEEP:
        return "#" + hexs
    if _contrast(hexs, ground) >= 2.2:
        return "#" + hexs
    if t is THEMES["dark"]:
        return "#" + (_mix(hexs, "ffffff", 0.55) if _lum(hexs) > 0.02 else "f5f5f7")
    for k in (0.2, 0.35, 0.5, 0.65):
        if _contrast(_mix(hexs, "000000", k), ground) >= 2.2:
            return "#" + _mix(hexs, "000000", k)
    return t["ink"]


def glyph(slug, x, y, size, t):
    k = size / 24
    return (f'<path transform="translate({x:.1f} {y:.1f}) scale({k:.4f})" fill="{tint(slug, t)}" '
            f'd="{ICONS[slug]["path"]}"/>')


def tool_usage(data):
    use = Counter()
    for r in data["repos"].values():
        use.update(set(r.get("tools", [])))
    return use


# ---------------------------------------------------------------- toolbox

def toolbox(data, t):
    use = tool_usage(data)
    w, pad, icon = 1200, 48, 72
    per_row = 9
    col = (w - 2 * pad) / per_row
    blocks, y, n = [], 0, 0
    for gi, (group, blurb) in enumerate(GROUPS):
        items = [s for s, lab, g, *_ in TOOLS if g == group and use[s]]
        items.sort(key=lambda s: -use[s])
        if not items:
            continue
        rows = (len(items) + per_row - 1) // per_row
        h = 116 + rows * 150
        parts = [f'<rect x="0" y="{y}" width="{w}" height="{h}" rx="28" fill="{t["tile"]}"/>',
                 f'<g class="up" {d(gi, 0, 0.1)}><text x="{pad}" y="{y + 70}" font-size="30" font-weight="700" letter-spacing="-.8">{group}</text>'
                 f'<text x="{w - pad}" y="{y + 70}" text-anchor="end" font-size="20" class="sub">{esc(blurb)}</text></g>']
        for i, s in enumerate(items):
            r, c = divmod(i, per_row)
            cx = pad + c * col + col / 2
            cy = y + 104 + r * 150
            delay = 0.15 + gi * 0.1 + i * 0.035
            lab = TOOL[s][0]
            fs = 18 if len(lab) <= 10 else 15
            uses = use[s]
            parts.append(
                f'<g class="pop" style="animation-delay:{delay:.2f}s">'
                f'<rect x="{cx - icon / 2:.1f}" y="{cy}" width="{icon}" height="{icon}" rx="17" fill="{t["chip"]}"/>'
                + glyph(s, cx - 18, cy + 18, 36, t) +
                f'<text x="{cx:.1f}" y="{cy + icon + 30}" text-anchor="middle" font-size="{fs}" font-weight="600">{esc(lab)}</text>'
                f'<text x="{cx:.1f}" y="{cy + icon + 53}" text-anchor="middle" font-size="16" class="sub">'
                f'{uses} {"project" if uses == 1 else "projects"}</text></g>')
            n += 1
        blocks.append("".join(parts))
        y += h + 20
    hgt = y - 20
    css = (".pop{animation:pop .6s cubic-bezier(.22,.61,.36,1) backwards}"
           "@keyframes pop{from{opacity:0;transform:translateY(10px)}}")
    return svg(w, hgt, "".join(blocks), t, f"Toolbox: {n} tools used across my repositories", css, bg=False)


# ---------------------------------------------------------------- releases

def shipping(data, t):
    rows = [(n, r) for n, r in data["repos"].items() if r.get("shipped")]
    rows.sort(key=lambda x: -len(x[1]["shipped"]))
    start = dt.date.fromisoformat(data["joined"])
    end = dt.date.fromisoformat(data["generated"])
    span = max((end - start).days, 1)
    w, pad = 1200, 48
    tx0, tx1 = 290, 960
    top = 150
    rh = 104
    h = top + len(rows) * rh + 64
    X = lambda day: tx0 + (tx1 - tx0) * (day - start).days / span
    body = [f'<rect width="{w}" height="{h}" rx="28" fill="{t["tile"]}"/>',
            f'<g class="up" {d(0)}><text x="{pad}" y="78" font-size="26" font-weight="700" letter-spacing="-.6">Shipping, all the time.</text>'
            f'<text x="{pad}" y="108" font-size="18" class="sub">{data["releases"]} releases since {start.strftime("%B")}. Each bar is one week.</text></g>']
    m = dt.date(start.year, start.month, 1)
    while m <= end:
        if m >= start:
            x = X(m)
            body.append(f'<text x="{x:.1f}" y="{h - 34}" font-size="15" class="sub">{m.strftime("%b")}</text>')
        m = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    names = {"Panda.fun": "Panda.fun", "mercury": "Mercury", "ai.secrets": "Agents bridge"}
    wk0 = start - dt.timedelta(days=start.weekday())
    nweeks = (end - wk0).days // 7 + 1
    bw = (tx1 - tx0) / nweeks
    weekly = {n: Counter((dt.date.fromisoformat(x["date"]) - wk0).days // 7 for x in r["shipped"]) for n, r in rows}
    peak = max((max(c.values()) for c in weekly.values()), default=1)
    for i, (n, r) in enumerate(rows):
        y = top + i * rh + 70
        rel = sorted(r["shipped"], key=lambda x: x["date"])
        latest = rel[-1]
        body.append(f'<g class="up" {d(i + 1)}><text x="{pad}" y="{y - 26}" font-size="21" font-weight="600">{esc(names.get(n, n))}</text>'
                    f'<text x="{pad}" y="{y}" font-size="16" class="sub">{len(rel)} {"release" if len(rel) == 1 else "releases"}</text></g>')
        for k in range(nweeks):
            x = tx0 + k * bw + 3
            v = weekly[n].get(k, 0)
            hh = 4 if not v else max(10, 62 * v / peak)
            fill = t["blue"] if v else t["empty"]
            body.append(f'<rect class="bar" x="{x:.1f}" y="{y - hh:.1f}" width="{bw - 6:.1f}" height="{hh:.1f}" rx="{min(5, (bw - 6) / 2):.1f}" '
                        f'fill="{fill}" style="animation-delay:{0.3 + k * 0.05:.2f}s"><title>{v} in week of {(wk0 + dt.timedelta(weeks=k)).strftime("%-d %b")}</title></rect>')
            if v == peak and v > 1:
                body.append(f'<text x="{x + (bw - 6) / 2:.1f}" y="{y - hh - 10:.1f}" text-anchor="middle" font-size="15" font-weight="600" class="up blue">{v}</text>')
        ld = dt.date.fromisoformat(latest["date"]).strftime("%-d %b")
        tag = latest["tag"] if len(latest["tag"]) <= 14 else latest["tag"][:13] + "…"
        body.append(f'<g class="up" {d(i + 2)}><text x="{w - pad}" y="{y - 26}" text-anchor="end" font-size="19" font-weight="600">{esc(tag)}</text>'
                    f'<text x="{w - pad}" y="{y}" text-anchor="end" font-size="16" class="sub">latest, {ld}</text></g>')
    css = (".bar{animation:bar .7s cubic-bezier(.22,.61,.36,1) backwards;transform-box:fill-box;transform-origin:bottom}"
           "@keyframes bar{from{transform:scaleY(0)}}")
    return svg(w, h, "".join(body), t, f"{data['releases']} releases since joining", css, bg=False)


# ---------------------------------------------------------------- buttons

BUTTONS = [("portfolio", "Visit the portfolio", True), ("repos", "All repositories", False),
           ("download", "Download Panda.fun", False)]


def button(label, filled, t):
    fs = 17
    w = int(len(label) * fs * 0.56 + 56)
    h = 44
    if filled:
        shape = f'<rect width="{w}" height="{h}" rx="22" fill="#0071e3"/>'
        col = "#ffffff"
    else:
        shape = f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="21" fill="none" stroke="{t["blue"]}" stroke-width="1.5"/>'
        col = t["blue"]
    body = shape + f'<text x="{w / 2}" y="28.5" text-anchor="middle" font-size="{fs}" style="fill:{col}">{esc(label)}</text>'
    return svg(w, h, body, t, label, bg=False)


PROJECTS = [
    ("Panda.fun", "Panda.fun", "Your next favourite thing to watch.", "Android TV, phone, tablet and web.", "releases"),
    ("mercury", "Mercury", "Messages, docks and coding agents.", "Keyboard-first. Windows, Linux, Android.", "lines"),
    ("dawghwa", "Dawghwa", "Your next favourite story.", "Manga, manhwa and webtoons. PWA and Android.", "lines"),
    ("movieapi", "MovieAPI", "The backend behind Panda.fun.", "Movie and TV metadata, search and playback.", "lines"),
    ("titanembed", "Titan Embed", "Two players, one URL.", "An ad-free embed for TV remotes and touch.", "lines"),
    ("invstock", "InvStock", "Learn the market, risk-free.", "A mobile-first stock market simulator.", "lines"),
]


def project(data, t, repo, name, line1, line2, metric):
    w, h = 580, 360
    r = data["repos"].get(repo, {})
    if metric == "releases":
        big, unit = str(r.get("releases", 0)), "releases"
    else:
        big, unit = short(r.get("lines", 0)), "lines of code"
    tools = [s for s in r.get("tools", []) if s in ICONS]
    langs = [s for s in tools if TOOL[s][1] == "Languages"][:2]
    rest = [s for s in tools if TOOL[s][1] != "Languages" and s not in ("githubactions", "eslint", "nodedotjs", "pnpm")]
    marks = (langs + rest)[:8]
    icons = "".join(f'<g class="up" style="animation-delay:{0.15 + i * 0.04:.2f}s">'
                    f'<rect x="{40 + i * 56}" y="166" width="46" height="46" rx="12" fill="{t["chip"]}"/>'
                    + glyph(s, 40 + i * 56 + 11, 177, 24, t) + f'<title>{esc(TOOL[s][0])}</title></g>'
                    for i, s in enumerate(marks))
    commits = r.get("commits")
    side = (f'<text x="{w - 40}" y="298" text-anchor="end" font-size="34" font-weight="700" letter-spacing="-1">{fmt(commits)}</text>'
            f'<text x="{w - 40}" y="330" text-anchor="end" font-size="18" class="sub">commits</text>') if commits else ""
    body = f"""
<rect width="{w}" height="{h}" rx="28" fill="{t['tile']}"/>
<g class="up" {d(0)}><text x="40" y="74" font-size="36" font-weight="700" letter-spacing="-1">{esc(name)}</text>
<text x="40" y="110" font-size="21" font-weight="600">{esc(line1)}</text>
<text x="40" y="138" font-size="19" class="sub">{esc(line2)}</text></g>
{icons}
<g class="up" {d(1)}><text x="38" y="302" font-size="64" font-weight="700" letter-spacing="-2.4">{big}</text>
<text x="40" y="330" font-size="18" class="sub">{unit}</text></g>
<g class="up" {d(2)}>{side}</g>"""
    return svg(w, h, body, t, f"{name}: {line1} {line2}", bg=False)


def main():
    cache = OUT / "data.json"
    if "--cached" in sys.argv and cache.exists():
        data = json.loads(cache.read_text())
    else:
        data = collect()
    OUT.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data, indent=1))
    for name, fn in (("hero", hero), ("stats", stats), ("activity", activity), ("languages", languages)):
        for theme, t in THEMES.items():
            (OUT / f"{name}-{theme}.svg").write_text(fn(data, t))
    for theme, t in THEMES.items():
        (OUT / f"toolbox-{theme}.svg").write_text(toolbox(data, t))
        (OUT / f"shipping-{theme}.svg").write_text(shipping(data, t))
        for key, label, filled in BUTTONS:
            (OUT / f"btn-{key}-{theme}.svg").write_text(button(label, filled, t))
    for p in PROJECTS:
        for theme, t in THEMES.items():
            (OUT / f"project-{p[0].lower().replace('.', '-')}-{theme}.svg").write_text(project(data, t, *p))
    print(json.dumps({k: v for k, v in data.items() if k not in ("days", "repos", "languages")}))


if __name__ == "__main__":
    main()
