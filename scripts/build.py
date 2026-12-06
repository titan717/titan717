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
                  blue="#0071e3", empty="#e8e8ed", scale=["#e8e8ed", "#b9d6f7", "#6fb0f0", "#2f8ae8", "#0071e3"]),
    "dark": dict(bg="#000000", tile="#1d1d1f", ink="#f5f5f7", sub="#a1a1a6", faint="#424245",
                 blue="#2997ff", empty="#2c2c2e", scale=["#2c2c2e", "#0b3a66", "#0f5ea8", "#1f7fdc", "#2997ff"]),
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
    return c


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
            loc = lines_of_code(n, tmp) if r["size"] else Counter()
            langs += loc
            per_repo[n] = dict(releases=rel, lines=sum(loc.values()), stars=r["stargazers_count"])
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
<text x="600" y="150" text-anchor="middle" font-size="30" font-weight="600" class="up sub" {d(0)}>titan717</text>
<text x="600" y="238" text-anchor="middle" font-size="76" font-weight="700" letter-spacing="-2.4" class="up" {d(1)}>Ideas, shipped.</text>
<text x="600" y="296" text-anchor="middle" font-size="26" font-weight="400" class="up sub" {d(2)}>Streaming apps, media APIs and calm messaging tools,</text>
<text x="600" y="332" text-anchor="middle" font-size="26" font-weight="400" class="up sub" {d(3)}>designed and built end to end since {since}.</text>
"""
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


PROJECTS = [
    ("Panda.fun", "Panda.fun", "Your next favourite thing to watch.", "Android TV, phone, tablet and web.", "releases"),
    ("mercury", "Mercury", "Messages, docks and coding agents.", "Keyboard-first. Windows, Linux, Android.", "lines"),
    ("dawghwa", "Dawghwa", "Your next favourite story.", "Manga, manhwa and webtoons. PWA and Android.", "lines"),
    ("movieapi", "MovieAPI", "The backend behind Panda.fun.", "Movie and TV metadata, search and playback.", "lines"),
    ("titanembed", "Titan Embed", "Two players, one URL.", "An ad-free embed for TV remotes and touch.", "lines"),
    ("invstock", "InvStock", "Learn the market, risk-free.", "A mobile-first stock market simulator.", "lines"),
]


def project(data, t, repo, name, line1, line2, metric):
    w, h = 580, 300
    r = data["repos"].get(repo, {})
    if metric == "releases":
        big, unit = str(r.get("releases", 0)), "releases"
    else:
        big, unit = short(r.get("lines", 0)), "lines of code"
    body = f"""
<rect width="{w}" height="{h}" rx="28" fill="{t['tile']}"/>
<g class="up" {d(0)}><text x="40" y="74" font-size="36" font-weight="700" letter-spacing="-1">{esc(name)}</text>
<text x="40" y="110" font-size="21" font-weight="600">{esc(line1)}</text>
<text x="40" y="138" font-size="19" class="sub">{esc(line2)}</text></g>
<g class="up" {d(1)}><text x="38" y="240" font-size="64" font-weight="700" letter-spacing="-2.4">{big}</text>
<text x="40" y="268" font-size="18" class="sub">{unit}</text></g>
<g class="up" {d(2)}><text x="{w - 40}" y="268" text-anchor="end" font-size="19" class="blue">View project ›</text></g>"""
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
    for p in PROJECTS:
        for theme, t in THEMES.items():
            (OUT / f"project-{p[0].lower().replace('.', '-')}-{theme}.svg").write_text(project(data, t, *p))
    print(json.dumps({k: v for k, v in data.items() if k not in ("days", "repos", "languages")}))


if __name__ == "__main__":
    main()
