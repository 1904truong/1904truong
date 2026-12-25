#!/usr/bin/env python3
"""Generate every SVG used by the profile README from live GitHub data.

Standard library only. Usage:
    GITHUB_TOKEN=... python scripts/generate.py            # fetch + render
    python scripts/generate.py --data data.json            # render saved data
"""
import argparse
import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

# ----------------------------------------------------------------- settings
USER = os.getenv("PROFILE_USER", "1904truong")
BANNER_TITLE = "1904TRUONG"
BANNER_SUBTITLE = "Full Stack Developer  |  AI Enthusiast  |  Educational Platforms"
UTC_OFFSET = 7
QUOTES = [
    ("Talk is cheap. Show me the code.", "Linus Torvalds"),
    ("Simplicity is prerequisite for reliability.", "Edsger W. Dijkstra"),
    ("Premature optimization is the root of all evil.", "Donald Knuth"),
    ("Make it work, make it right, make it fast.", "Kent Beck"),
    ("The most damaging phrase in the language is: it's always been done that way.", "Grace Hopper"),
]
# --------------------------------------------------------------------------

API = os.getenv("GITHUB_API_URL", "https://api.github.com")
OUT = Path(__file__).resolve().parent.parent / "assets"
TZ = timezone(timedelta(hours=UTC_OFFSET))

BG, LINE = "#161b27", "#252d3d"
BLUE, TEAL, PURPLE, MUTED, WHITE = "#7aa2f7", "#4fc7b5", "#bb9af7", "#8b96ad", "#e6edf3"
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif"
LANG_COLORS = {
    "JavaScript": "#f1e05a", "TypeScript": "#3178c6", "HTML": "#e34c26", "CSS": "#8a63d2",
    "PHP": "#7a86c8", "Python": "#3572A5", "Java": "#b07219", "Blade": "#f7523f",
    "Vue": "#41b883", "C#": "#178600", "C++": "#f34b7d", "C": "#8c8c8c", "Go": "#00ADD8",
    "Shell": "#89e051", "Dart": "#00B4AB", "Kotlin": "#A97BFF", "Jupyter Notebook": "#DA5B0B",
}
FALLBACK = ["#ff9e64", "#9ece6a", "#f7768e", "#7dcfff", "#c0caf5"]


# ------------------------------------------------------------------ fetching
def request(path, body=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"{USER}-profile"}
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(4):
        try:
            req = urllib.request.Request(API + path, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as res:
                return json.load(res)
        except urllib.error.HTTPError as err:
            if err.code not in (403, 429, 500, 502, 503) or attempt == 3:
                raise
        except urllib.error.URLError:
            if attempt == 3:
                raise
        time.sleep(15 * (attempt + 1))


def search_count(kind):
    q = urllib.parse.quote(f"author:{USER} type:{kind}")
    return request(f"/search/issues?q={q}&per_page=1")["total_count"]


def collect():
    user = request(f"/users/{USER}")
    repos, page = [], 1
    while True:
        batch = request(f"/users/{USER}/repos?per_page=100&page={page}")
        repos += batch
        if len(batch) < 100:
            break
        page += 1
    own = [r for r in repos if not r["fork"]]
    language = {r["full_name"]: r["language"] for r in repos}

    hours, by_commit, commits, total = [0] * 24, Counter(), 0, 0
    for page in range(1, 11):  # the search API returns at most 1000 results
        q = urllib.parse.quote(f"author:{USER}")
        res = request(f"/search/commits?q={q}&sort=author-date&per_page=100&page={page}")
        total = res["total_count"]
        for item in res["items"]:
            when = datetime.fromisoformat(item["commit"]["author"]["date"].replace("Z", "+00:00"))
            hours[when.astimezone(TZ).hour] += 1
            name = item["repository"]["full_name"]
            if name not in language:
                try:
                    language[name] = request(f"/repos/{name}")["language"]
                except urllib.error.HTTPError:
                    language[name] = None
            if language[name]:
                by_commit[language[name]] += 1
        commits += len(res["items"])
        if len(res["items"]) < 100 or commits >= total:
            break

    query = """query($login:String!){user(login:$login){contributionsCollection{
      contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"""
    res = request("/graphql", {"query": query, "variables": {"login": USER}})
    if res.get("errors"):
        raise RuntimeError(res["errors"])
    calendar = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    months = Counter()
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            months[day["date"][:7]] += day["contributionCount"]

    return {
        "created_at": user["created_at"], "followers": user["followers"],
        "public_repos": user["public_repos"],
        "stars": sum(r["stargazers_count"] for r in own),
        "commits": total, "prs": search_count("pr"), "issues": search_count("issue"),
        "contributions": calendar["totalContributions"], "months": dict(sorted(months.items())),
        "hours": hours,
        "langs_repo": dict(Counter(r["language"] for r in own if r["language"]).most_common()),
        "langs_commit": dict(by_commit.most_common()),
    }


# ----------------------------------------------------------------- rendering
def text(x, y, value, size=14, fill=TEAL, weight=400, anchor="start", extra=""):
    return (f'<text x="{x:g}" y="{y:g}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
            f'text-anchor="{anchor}" {extra}>{escape(str(value))}</text>')


def svg(w, h, body, label, style="", card=True):
    frame = f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="8" fill="{BG}" stroke="{LINE}"/>' if card else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'role="img" aria-label="{escape(label)}" font-family="{FONT}"><title>{escape(label)}</title>'
            f'<style>{style}@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>'
            f'{frame}{body}</svg>\n')


def nice_ceiling(value):
    if value <= 4:
        return 4
    base = 10 ** math.floor(math.log10(value))
    return next(int(math.ceil(m * base)) for m in (1, 1.2, 1.6, 2, 3, 4, 6, 8, 10) if m * base >= value)


ICONS = {  # 16px line icons
    "graph": '<path d="M2 14V9M6 14V5M10 14V8M14 14V2"/>',
    "repo": '<path d="M3 13.5V3.5A1.5 1.5 0 0 1 4.5 2H13v9H4.5A1.5 1.5 0 0 0 3 12.5 1.5 1.5 0 0 0 4.500 14H13v-3"/>',
    "clock": '<circle cx="8" cy="8" r="6"/><path d="M8 4.500V8l2.500 1.500"/>',
    "people": '<circle cx="6" cy="5" r="2.500"/><path d="M1.500 14c0-3 2-4.500 4.500-4.500s4.500 1.500 4.500 4.500M11 3a2.300 2.300 0 0 1 0 4.500M12 10c1.600.6 2.500 2 2.500 4"/>',
    "star": '<path d="M8 1.800l1.900 3.900 4.300.6-3.100 3 .7 4.300L8 11.600l-3.800 2 .7-4.300-3.100-3 4.300-.6z"/>',
    "commit": '<circle cx="8" cy="8" r="3"/><path d="M1 8h4M11 8h4"/>',
    "pr": '<circle cx="4" cy="3.500" r="1.700"/><circle cx="4" cy="12.500" r="1.700"/><circle cx="12" cy="12.500" r="1.700"/><path d="M4 5.200v5.600M12 10.800V6a2 2 0 0 0-2-2H8M9.700 2L7.700 4l2 2"/>',
    "issue": '<circle cx="8" cy="8" r="6"/><path d="M8 4.500v4M8 11v.3"/>',
}


def icon(name, x, y):
    return (f'<g transform="translate({x} {y})" fill="none" stroke="{PURPLE}" stroke-width="1.5" '
            f'stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>')


def details(d):
    W, H = 840, 230
    joined = datetime.fromisoformat(d["created_at"].replace("Z", "+00:00"))
    years = (datetime.now(timezone.utc) - joined).days // 365
    age = f"{years} year{'s' if years != 1 else ''} ago" if years else "this year"
    rows = [("graph", f"{d['contributions']:,} contributions in the last year"),
            ("repo", f"{d['public_repos']} public repositories"),
            ("clock", f"Joined GitHub {age}"),
            ("people", f"{d['followers']} followers")]
    out = [text(30, 44, USER, 22, BLUE, 500)]
    for i, (name, label) in enumerate(rows):
        out += [icon(name, 30, 70 + i * 34), text(56, 83 + i * 34, label, 15)]

    x0, x1, y0, y1 = 370, 780, 186, 62
    items = list(d["months"].items())
    top = nice_ceiling(max(d["months"].values(), default=0))
    step = (x1 - x0) / max(1, len(items) - 1)
    pts = [(x0 + i * step, y0 - (y0 - y1) * v / top) for i, (_, v) in enumerate(items)]
    path = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}" + "".join(
        f"C{(a[0]+b[0])/2:.1f} {a[1]:.1f} {(a[0]+b[0])/2:.1f} {b[1]:.1f} {b[0]:.1f} {b[1]:.1f}"
        for a, b in zip(pts, pts[1:]))
    out.append(text(x1, 38, "contributions per month", 12, MUTED, anchor="end"))
    for i in range(5):
        y = y0 - (y0 - y1) * i / 4
        out += [f'<path d="M{x0} {y:g}H{x1}" stroke="{LINE}"/>', text(x1 + 8, y + 4, f"{top*i/4:g}", 11, MUTED)]
    out += [f'<path d="{path}L{x1} {y0}L{x0} {y0}Z" fill="{PURPLE}" fill-opacity=".45"/>',
            f'<path d="{path}" fill="none" stroke="{PURPLE}" stroke-width="2.5"/>']
    for i, (month, _) in enumerate(items):
        if i % 2 == 0:
            out.append(text(x0 + i * step, y0 + 20, f"{month[2:4]}/{month[5:]}", 11, MUTED, anchor="middle"))
    return svg(W, H, "".join(out), f"{USER}: {d['contributions']} contributions in the last year")


def donut(langs, title):
    W, H = 412, 230
    top = list(langs.items())[:5]
    total = sum(n for _, n in top) or 1
    out, angle, R, cx, cy = [text(28, 42, title, 20, BLUE, 500)], 0, 54, 312, 132
    circ = 2 * math.pi * R
    for i, (name, n) in enumerate(top):
        color = LANG_COLORS.get(name, FALLBACK[i])
        y, part = 68 + i * 30, n / total
        out += [f'<rect x="28" y="{y}" width="14" height="14" rx="3" fill="{color}"/>',
                text(52, y + 12, name, 14), text(218, y + 12, f"{part:.0%}", 13, MUTED, anchor="end"),
                f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="none" stroke="{color}" stroke-width="28" '
                f'stroke-dasharray="{max(part*circ-(2 if len(top)>1 else 0),.5):.2f} {circ:.2f}" '
                f'transform="rotate({angle*360-90:.2f} {cx} {cy})"/>']
        angle += part
    if not top:
        out.append(text(28, 80, "No data yet", 14, MUTED))
    return svg(W, H, "".join(out), title + ": " + ", ".join(f"{k} {v}" for k, v in top))


def hours(d):
    W, H = 412, 230
    x0, y0, y1, bw = 48, 186, 66, 14
    top = nice_ceiling(max(d["hours"]))
    out = [text(28, 42, f"Commits by hour (UTC+{UTC_OFFSET})", 20, BLUE, 500)]
    for i in range(5):
        y = y0 - (y0 - y1) * i / 4
        out += [f'<path d="M{x0} {y:g}H384" stroke="{LINE}"/>', text(x0 - 8, y + 4, f"{top*i/4:g}", 11, MUTED, anchor="end")]
    for h, n in enumerate(d["hours"]):
        height = (y0 - y1) * n / top
        if n:
            out.append(f'<rect x="{x0+h*bw+1}" y="{y0-height:.1f}" width="{bw-2}" height="{height:.1f}" rx="2" fill="{PURPLE}"><title>{h}:00 - {n}</title></rect>')
        if h % 6 == 0 or h == 23:
            out.append(text(x0 + h * bw + bw / 2, y0 + 18, h, 11, MUTED, anchor="middle"))
    out.append(text(384, 219, "public commits, hour of day", 11, MUTED, anchor="end"))
    return svg(W, H, "".join(out), "Commits by hour of day")


def stats(d):
    W, H = 412, 230
    rows = [("star", "Total stars", d["stars"]), ("commit", "Public commits", d["commits"]),
            ("pr", "Pull requests", d["prs"]), ("issue", "Issues", d["issues"]),
            ("repo", "Public repos", d["public_repos"])]
    out = [text(28, 42, "Stats", 20, BLUE, 500)]
    for i, (name, label, value) in enumerate(rows):
        y = 66 + i * 30
        out += [icon(name, 28, y), text(54, y + 13, label, 14), text(218, y + 13, f"{value:,}", 14, WHITE, 600, "end")]
    active = sum(v > 0 for v in d["months"].values())
    share, r = active / max(1, len(d["months"])), 54
    c = 2 * math.pi * r
    out += [f'<circle cx="312" cy="128" r="{r}" fill="none" stroke="{LINE}" stroke-width="10"/>',
            f'<circle cx="312" cy="128" r="{r}" fill="none" stroke="{PURPLE}" stroke-width="10" stroke-linecap="round" '
            f'stroke-dasharray="{share*c:.1f} {c:.1f}" transform="rotate(-90 312 128)"/>',
            text(312, 134, f"{active}/{len(d['months'])}", 24, WHITE, 700, "middle"),
            text(312, 152, "active months", 11, MUTED, anchor="middle")]
    return svg(W, H, "".join(out), "GitHub stats")


def trophies(d):
    years = (datetime.now(timezone.utc) - datetime.fromisoformat(d["created_at"].replace("Z", "+00:00"))).days / 365.25
    # title, value, unit, thresholds for B, A, S
    rules = [("Contributions", d["contributions"], "this year", (100, 500, 1000)),
             ("Commits", d["commits"], "public", (50, 200, 1000)),
             ("Languages", len(d["langs_repo"]), "used", (3, 5, 8)),
             ("Repositories", d["public_repos"], "public", (10, 20, 50)),
             ("Pull requests", d["prs"], "opened", (10, 50, 200)),
             ("Stars", d["stars"], "earned", (10, 50, 200)),
             ("Issues", d["issues"], "opened", (10, 50, 200)),
             ("Experience", math.floor(years), "years", (1, 3, 5)),
             ("Followers", d["followers"], "people", (10, 50, 200))]
    colors = {"S": "#ffd166", "A": "#7dcfff", "B": "#bb9af7", "C": "#c98f63"}
    shown = [r for r in rules if r[1] > 0][:8]
    CW, CH, W = 204, 170, 840
    out = []
    for i, (title, value, unit, limits) in enumerate(shown):
        x, y = 4 + i % 4 * 210, i // 4 * (CH + 10)
        level = sum(value >= t for t in limits)
        rank = "CBAS"[level]
        color, cx = colors[rank], x + CW / 2
        low, high = (0, *limits)[level], limits[min(level, 2)]
        progress = 1 if level == 3 else (value - low) / (high - low)
        out += [f'<rect x="{x}" y="{y+.5}" width="{CW-1}" height="{CH-1}" rx="8" fill="{BG}" stroke="{LINE}"/>',
                text(cx, y + 28, title, 14, BLUE, 600, "middle"),
                f'<g transform="translate({cx-32} {y+38})"><path d="M14 8H4c0 14 5 20 14 21M50 8h10c0 14-5 20-14 21" fill="none" stroke="{color}" stroke-width="4"/>'
                f'<path d="M12 2h40v14c0 16-8 25-20 27C20 41 12 32 12 16z" fill="{color}"/><path d="M29 42h6v9h-6zM20 51h24v6H20z" fill="{color}"/></g>',
                text(cx, y + 66, rank, 22, "#11151f", 800, "middle"),
                text(cx, y + 122, f"{value:,} {unit}", 13, WHITE, 600, "middle"),
                f'<rect x="{cx-60}" y="{y+138}" width="120" height="6" rx="3" fill="{LINE}"/>',
                f'<rect x="{cx-60}" y="{y+138}" width="{max(6,120*progress):.1f}" height="6" rx="3" fill="{color}"/>']
    rows = math.ceil(len(shown) / 4) or 1
    return svg(W, rows * (CH + 10) - 9, "".join(out), "GitHub trophies: " + ", ".join(f"{r[0]} {r[1]}" for r in shown), card=False)


def quote():
    body, author = QUOTES[datetime.now(TZ).toordinal() % len(QUOTES)]
    lines, line = [], ""
    for word in f"\u201c{body}\u201d".split():
        if len(line) + len(word) > 42:
            lines.append(line.strip())
            line = ""
        line += word + " "
    lines.append(line.strip())
    H = 74 + 28 * len(lines)
    out = [text(24, 40 + i * 28, l, 19, TEAL, extra='font-style="italic"') for i, l in enumerate(lines)]
    out.append(text(436, H - 20, f"- {author}", 14, BLUE, anchor="end", extra='font-style="italic"'))
    return svg(460, H, "".join(out), f"{body} - {author}")


def banner():
    W, H = 1200, 280
    panels = "".join(f'<path d="M{x} -20h{w}l-190 320h-{w}z" fill="{c}" opacity="{o}"/>' for x, w, c, o in
                     [(120, 90, "#33507f", .55), (330, 26, "#e0af68", .75), (400, 200, "#1d3157", .8),
                      (700, 120, "#446aa5", .35), (930, 34, "#e0af68", .5), (1010, 230, "#2b4674", .6)])
    code = "".join(f'<rect class="t" style="animation-delay:{i*.35}s" x="{70+a}" y="{84+i*20}" width="{b}" height="7" rx="3" fill="{c}"/>'
                   for i, (a, b, c) in enumerate([(0, 70, PURPLE), (16, 104, BLUE), (32, 76, TEAL), (32, 96, "#e0af68"), (16, 54, BLUE), (0, 26, PURPLE)]))
    body = (f'<defs><linearGradient id="g" x2="1" y2="1"><stop stop-color="#101a30"/><stop offset="1" stop-color="#2c4775"/></linearGradient>'
            f'<clipPath id="c"><rect width="{W}" height="{H}" rx="10"/></clipPath></defs><g clip-path="url(#c)">'
            f'<rect width="{W}" height="{H}" fill="url(#g)"/>{panels}'
            f'<rect x="46" y="42" width="190" height="180" rx="10" fill="#0d1322" stroke="#40598a" stroke-width="2"/>'
            f'<circle cx="64" cy="59" r="4" fill="#f7768e"/><circle cx="78" cy="59" r="4" fill="#e0af68"/><circle cx="92" cy="59" r="4" fill="#9ece6a"/>{code}'
            f'<path d="M110 222h62l10 26h-82z" fill="#0d1322"/>'
            + text(715, 154, BANNER_TITLE, 88, "#ffffff", 900, "middle", 'letter-spacing="4"')
            + text(715, 198, BANNER_SUBTITLE, 21, "#dbe6ff", 500, "middle", 'xml:space="preserve"') + '</g>')
    return svg(W, H, body, f"{USER} - {BANNER_SUBTITLE}", "@keyframes t{0%,8%{opacity:.15}20%,100%{opacity:1}}.t{animation:t 6s infinite both}", False)


def scene():
    """Original night-time coding illustration, animated with CSS only."""
    W, H = 400, 580
    city = "".join(f'<rect x="{x}" y="{y}" width="{w}" height="{400-y}" fill="{c}"/>' for x, y, w, c in
                   [(40, 235, 60, "#2b4468"), (92, 190, 48, "#243a5c"), (150, 250, 66, "#2f4b72"), (205, 165, 52, "#223656"), (262, 225, 60, "#2b4468"), (316, 195, 50, "#243a5c")])
    lights = "".join(f'<rect class="{"b" if (i*7)%5==0 else ""}" style="animation-delay:{i%6}s" x="{x}" y="{y}" width="7" height="9" fill="#ffcf7a" opacity=".85"/>'
                     for i, (x, y) in enumerate((bx + dx * 15, by + dy * 24) for bx, by, n in [(50, 250, 3), (101, 205, 2), (162, 268, 3), (214, 182, 3), (273, 242, 3), (325, 212, 2)]
                                                for dx in range(n) for dy in range(5) if (dx * 3 + dy * 5 + bx) % 3))
    rain = "".join(f'<path class="r" style="animation-delay:-{(i*37)%100/50:.2f}s;animation-duration:{1.1+(i%4)*.2:.1f}s" d="M{44+(i*53)%320} 40l-5 22" stroke="#b9d4ff" stroke-width="1.300" opacity=".45"/>' for i in range(26))
    blinds = "".join(f'<rect x="34" y="{44+i*13}" width="332" height="5" fill="#101a2c"/>' for i in range(11))
    code = "".join(f'<rect class="t" style="animation-delay:{i*.5}s" x="{222+a}" y="{354+i*11}" width="{b}" height="4" rx="2" fill="{c}"/>'
                   for i, (a, b, c) in enumerate([(0, 40, PURPLE), (10, 70, BLUE), (10, 52, TEAL), (20, 60, "#ffcf7a"), (20, 38, BLUE), (10, 66, TEAL), (0, 24, PURPLE)]))
    body = f'''<defs><linearGradient id="s" x2="0" y2="1"><stop stop-color="#182a4a"/><stop offset="1" stop-color="#6d7fa6"/></linearGradient>
<radialGradient id="m"><stop stop-color="#ffc98a" stop-opacity=".6"/><stop offset="1" stop-color="#ffc98a" stop-opacity="0"/></radialGradient>
<clipPath id="w"><rect x="34" y="34" width="332" height="366"/></clipPath><clipPath id="c"><rect width="{W}" height="{H}" rx="8"/></clipPath></defs>
<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="#1b2338"/>
<g clip-path="url(#w)"><rect x="34" y="34" width="332" height="366" fill="url(#s)"/><circle cx="292" cy="212" r="20" fill="#f4ecd4" opacity=".9"/>{city}{lights}{rain}{blinds}</g>
<path d="M34 34h332v366H34zM200 34v366" fill="none" stroke="#0e1524" stroke-width="8"/><rect x="24" y="24" width="352" height="16" rx="3" fill="#0e1524"/>
<circle class="g" cx="272" cy="395" r="170" fill="url(#m)"/>
<rect y="462" width="{W}" height="118" fill="#3a2a2c"/><rect y="462" width="{W}" height="7" fill="#7d5744"/>
<path d="M264 434h20v24h22v6h-64v-6h22z" fill="#0c111c"/><rect x="206" y="336" width="136" height="100" rx="6" fill="#0c111c"/><rect x="212" y="342" width="124" height="88" rx="3" fill="#15203a"/>{code}
<path d="M354 442h24v20h-24zM378 447q9 0 9 6t-9 6" fill="#c96f5a" stroke="#c96f5a" stroke-width="2"/><path class="g" d="M362 436q-5-8 0-14t0-14M371 436q-5-8 0-14t0-14" fill="none" stroke="#dfe7f5" stroke-width="1.500" opacity=".5"/>
<path d="M30 430h34l-5 32H35z" fill="#a65f4c"/><path d="M47 432q-24-18-26-48 22 10 26 44zM47 432q22-22 21-54-20 14-21 54zM47 432q-7-34 2-66 9 32-2 66z" fill="#3f7a5c"/>
<path d="M92 580q-4-94 34-114 40-16 80 0 40 20 36 114z" fill="#243b63"/><path d="M200 480l46-14 12 12-34 32z" fill="#2c4775"/>
<path d="M150 440h32v32q-16 12-32 0z" fill="#b9785c"/><path d="M132 470q34-22 68 0l-6 20q-28-14-56 0z" fill="#30507f"/>
<path d="M126 414q-4-50 42-50 44 2 40 50-4 40-40 42-36-2-42-42z" fill="#17131c"/><path d="M130 372l10-14 12 8 14-14 12 12 16-6 4 16 12 6-6 14H124z" fill="#17131c"/>
<path d="M120 412q-6-66 48-66 52 0 46 66" fill="none" stroke="#d8dee9" stroke-width="7"/><rect x="111" y="398" width="19" height="36" rx="9" fill="#e07a6a"/><rect x="204" y="398" width="19" height="36" rx="9" fill="#e07a6a"/>
<path d="M98 580v-46q0-20 20-20h98q20 0 20 20v46z" fill="#0e1524"/><path d="M118 530h98M118 546h98M118 562h98" stroke="#24304a" stroke-width="4" stroke-linecap="round"/></g>'''
    style = ("@keyframes r{to{transform:translate(-90px,390px)}}.r{animation:r 1.300s linear infinite}"
             "@keyframes b{0%,60%{opacity:.85}70%,90%{opacity:.1}}.b{animation:b 7s infinite}"
             "@keyframes t{0%,6%{opacity:.1}16%,100%{opacity:1}}.t{animation:t 7s infinite both}"
             "@keyframes g{50%{opacity:.65}}.g{animation:g 4s ease-in-out infinite}")
    return svg(W, H, body, "Animated illustration: coding at night by a rainy window", style, False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", help="render from a saved JSON file instead of the GitHub API")
    args = parser.parse_args()
    d = json.loads(Path(args.data).read_text()) if args.data else collect()
    # Render everything first, so a failure never leaves half-updated cards.
    files = {"banner": banner(), "scene": scene(), "quote": quote(), "details": details(d),
             "langs-repo": donut(d["langs_repo"], "Top Languages by Repo"), "hours": hours(d), "stats": stats(d),
             "langs-commit": donut(d["langs_commit"], "Top Languages by Commit"), "trophies": trophies(d)}
    OUT.mkdir(exist_ok=True)
    for name, content in files.items():
        (OUT / f"{name}.svg").write_text(content, encoding="utf-8")
    print(f"Wrote {len(files)} SVG files to {OUT}")


if __name__ == "__main__":
    main()
