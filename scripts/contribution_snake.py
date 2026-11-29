"""Render the profile owner's rolling GitHub contribution calendar as an animated SVG."""
from collections import deque
from datetime import date, datetime, timedelta, timezone
from html import escape
import json
import os
from pathlib import Path
import subprocess

COLORS = ['#20343b', '#365e58', '#4c8875', '#7bb197', '#b1dfb4']
LEVELS = ['NONE', 'FIRST_QUARTILE', 'SECOND_QUARTILE', 'THIRD_QUARTILE', 'FOURTH_QUARTILE']
OUTPUT = Path('assets/contribution-snake.svg')
QUERY = """
query($user:String!, $start:DateTime!, $end:DateTime!) {
  user(login:$user) {
    contributionsCollection(from:$start, to:$end) {
      contributionCalendar { weeks { contributionDays { date contributionCount contributionLevel } } }
    }
  }
}
"""


def calendar(user):
    now = datetime.now(timezone.utc)
    first = now.date() - timedelta(days=364)
    response = subprocess.check_output([
        'gh', 'api', 'graphql', '-f', 'query=' + QUERY, '-f', 'user=' + user,
        '-f', 'start=' + first.isoformat() + 'T00:00:00Z',
        '-f', 'end=' + now.isoformat(timespec='seconds'),
    ], text=True)
    weeks = json.loads(response)['data']['user']['contributionsCollection']['contributionCalendar']['weeks']
    days = {}
    for week in weeks:
        for day in week['contributionDays']:
            when = date.fromisoformat(day['date'])
            if first <= when <= now.date():
                days[when] = (day['contributionCount'], LEVELS.index(day['contributionLevel']))
    if len(days) != 365:
        raise ValueError('GitHub returned an incomplete calendar')
    return days


def snake_route(active, width):
    """Walk to the nearest uneaten square, with a margin to turn at the edges."""
    food = set(active)
    if not food:
        return []
    first = min(food)
    route = [(first[0]-1, first[1])]
    while food:
        head = route[-1]
        parents = {head: None}
        queue = deque([head])
        body = set(route[-3:-1])
        while queue:
            x, y = queue.popleft()
            if (x, y) in food:
                break
            for nxt in [(x+1,y), (x,y+1), (x,y-1), (x-1,y)]:
                col, row = nxt
                if -1 <= col <= width and -1 <= row <= 7 and nxt not in parents and nxt not in body:
                    parents[nxt] = (x, y)
                    queue.append(nxt)
        else:
            raise ValueError('No route to an active day')
        dest = (x, y)
        food.remove(dest)
        steps = []
        while dest != head:
            steps.append(dest)
            dest = parents[dest]
        route.extend(reversed(steps))
    return route


def render(days, subtitle, unit):
    first, last = min(days), max(days)
    sunday = first - timedelta(days=(first.weekday()+1) % 7)
    def slot(day):
        return divmod((day-sunday).days, 7)
    width = slot(last)[0]+1
    step = min(16.4, 860 / width)
    def xy(pos):
        return 55 + pos[0]*step, 99 + pos[1]*16.5
    active = {slot(d) for d,(count, _) in days.items() if count}
    route = snake_route(active, width)
    arrival = {}
    for i, p in enumerate(route):
        arrival.setdefault(p, i)
    frames = len(route)+11
    duration = max(11, min(70, frames*.15))
    def pct(i):
        return 100*(i+3)/frames
    streak = best = 0
    for day in sorted(days):
        streak = streak+1 if days[day][0] else 0
        best = max(streak, best)
    total = sum(c for c, _ in days.values())
    def label(x,y,text,size,color,anchor='start'):
        return f'<text x="{x:.2f}" y="{y}" text-anchor="{anchor}" font-family="DejaVu Sans Mono,monospace" font-size="{size}" fill="{color}">{escape(text)}</text>'
    css = []
    rules = []
    shapes = []
    snake = []
    for day, (count, level) in sorted(days.items()):
        pos = slot(day)
        x,y = xy(pos)
        def tile(color, extra=''):
            return f'<rect x="{x:.2f}" y="{y:.2f}" width="12" height="12" rx="3" fill="{color}"{extra}/>'
        shapes.append(tile(COLORS[0]))
        if count:
            idx = arrival[pos]
            t = pct(idx)
            css.append(f'@keyframes eat{idx} {{0%,{max(0,t-.18):.3f}% {{opacity:1}} {t:.3f}%,94% {{opacity:0}} 99%,100% {{opacity:1}}}}')
            rules.append(f'.d{idx} {{animation:eat{idx} {duration:.2f}s linear infinite}}')
            shapes.append(tile(COLORS[level],f' class="d{idx}"'))
    if route:
        for lag, color, size in [(3,'#9e7951',7),(2,'#c99556',9),(1,'#e3ab63',10),(0,'#ffcf85',12)]:
            x0,y0 = xy(route[0])
            points = []
            for i,pos in enumerate(route):
                x,y = xy(pos)
                points.append(f'{pct(i+lag):.3f}% {{transform:translate({x-x0:.2f}px,{y-y0:.2f}px)}}')
            css.append(f'@keyframes walk{lag} {{'+' '.join(points)+' 100% {transform:translate('+f'{x-x0:.2f}px,{y-y0:.2f}px)'+'}}')
            rules.append(f'.s{lag} {{animation:walk{lag} {duration:.2f}s linear infinite}}')
            inset=(12-size)/2
            snake.append(f'<rect class="s{lag}" x="{x0+inset:.2f}" y="{y0+inset:.2f}" width="{size}" height="{size}" rx="4" fill="{color}"/>')
        css.append('@keyframes showSnake {0%,1%,98%,100% {opacity:0} 4%,90% {opacity:1}}')
        rules.append(f'.snake {{animation:showSnake {duration:.2f}s linear infinite}}')
    months=[]
    for col in range(width):
        d=sunday+timedelta(weeks=col)
        if d.day<=7 and col<width-1:
            months.append(label(xy((col,0))[0],84,d.strftime('%b'),11,'#9ab6b1'))
    row_labels=[label(42,xy((0,i))[1]+10,day,10,'#9ab6b1','end') for i,day in [(1,'M'),(3,'W'),(5,'F')]]
    title='GitHub activity'
    desc=f'{subtitle}. {total} {unit}, {len(active)} active days, longest streak {best} days. A gold snake collects the active squares.'
    return '\n'.join([
        '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="249" viewBox="0 0 960 249" role="img" aria-labelledby="t d">',
        f'<title id="t">{title}</title><desc id="d">{escape(desc)}</desc>',
        '<style>',*css,'@media (prefers-reduced-motion: no-preference) {',*rules,'}', '</style>',
        '<rect width="960" height="249" rx="14" fill="#101f25"/>',
        f'<text x="30" y="38" font-family="Georgia,DejaVu Serif,serif" font-size="28" fill="#fff4df">{title}</text>',
        label(31,60,subtitle,12,'#a9c1be'),
        label(923,37,f'{total:,} {unit}',17,'#f1c282','end'),
        label(923,58,f'{len(active)} active days · longest streak {best}d',11,'#a9c1be','end'),
        *months,*row_labels,*shapes,'<g class="snake" opacity="0">',*snake,'</g>',
        label(31,231,f'{first:%d %b %Y} – {last:%d %b %Y}',11,'#a9c1be'),
        '</svg>',''])


if __name__ == '__main__':
    user = os.environ['GITHUB_REPOSITORY_OWNER']
    result = render(calendar(user), f'{user} · Contribution calendar', 'contributions')
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(result, encoding='utf-8')
