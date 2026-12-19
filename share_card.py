"""Pick Share Card Generator (1200x630 PNG) for QISO picks.

Generates a clean, high-contrast social/text-ready PNG card showing ONLY:
  - Game (matchup + league)
  - Peter's call (winner, spread, or total)
  - Confidence tag (Tier A, Tier B, or Tier C with color badge)
  - Date
  - Subtle small brand mark (QISO · Rock City Read — Research & entertainment only)
Zero raw data, tables, JSON, or spreadsheets.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
DEFAULT_CARDS_DIR = ROOT / 'outputs/share_cards'
PT = ZoneInfo('America/Los_Angeles')

TIER_COLORS = {
    'Tier A': ('#10b981', '#052e16'),  # emerald green
    'Tier B': ('#f59e0b', '#451a03'),  # amber
    'Tier C': ('#94a3b8', '#0f172a'),  # slate
}


def normalize_tier(confidence: str) -> str:
    c = (confidence or 'Tier B').strip().lower()
    if c in ('a', 'tier a', 'high'):
        return 'Tier A'
    if c in ('b', 'tier b', 'med', 'medium'):
        return 'Tier B'
    return 'Tier C'


def _load_font(size: int, bold: bool = False):
    candidates = [
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf' if bold else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf' if bold else '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _slugify(text: str) -> str:
    s = re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')
    return s[:60] or 'pick-card'


def generate_share_card(
    game: str,
    league: str,
    call: str,
    confidence: str = 'Tier A',
    date_label: Optional[str] = None,
    output_dir: Path = DEFAULT_CARDS_DIR,
    filename: Optional[str] = None,
) -> Dict[str, Any]:
    """Render a 1200x630 PNG share card and return metadata + path."""
    width, height = 1200, 630
    tier_tag = normalize_tier(confidence)
    badge_bg, badge_fg = TIER_COLORS[tier_tag]
    dt_str = date_label or datetime.now(PT).strftime('%A, %b %-d, %Y')

    img = Image.new('RGB', (width, height), '#0b1220')
    draw = ImageDraw.Draw(img)

    # Outer accent border & clean dark card panel
    draw.rounded_rectangle([(32, 32), (width - 32, height - 32)], radius=28, fill='#111c30', outline='#263854', width=3)
    draw.rectangle([(32, 32), (width - 32, 44)], fill=badge_bg)

    f_league = _load_font(28, bold=True)
    f_date = _load_font(26, bold=False)
    f_game = _load_font(54, bold=True)
    f_label = _load_font(26, bold=False)
    f_call = _load_font(64, bold=True)
    f_badge = _load_font(30, bold=True)
    f_brand = _load_font(22, bold=False)

    # Top row: League + Date
    draw.text((84, 84), str(league).upper(), fill='#93c5fd', font=f_league)
    draw.text((84, 124), dt_str, fill='#cbd5e1', font=f_date)

    # Confidence tier badge (top-right)
    draw.rounded_rectangle([(width - 280, 82), (width - 84, 146)], radius=18, fill=badge_bg)
    draw.text((width - 235, 96), tier_tag, fill=badge_fg, font=f_badge)

    # Game matchup
    draw.text((84, 210), str(game)[:42], fill='#f8fafc', font=f_game)

    # Peter's Call block
    draw.rounded_rectangle([(84, 315), (width - 84, 470)], radius=20, fill='#0c1626', outline=badge_bg, width=2)
    draw.text((116, 338), "PETER'S CALL", fill='#94a3b8', font=f_label)
    draw.text((116, 380), str(call)[:36], fill='#f8fafc', font=f_call)

    # Subtle brand mark
    draw.text((84, height - 92), 'QISO · Rock City Read — Research & entertainment only', fill='#64748b', font=f_brand)

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = filename or f"{_slugify(league + '-' + game + '-' + call)}.png"
    if not slug.endswith('.png'):
        slug += '.png'
    out_path = out_dir / slug
    img.save(out_path, format='PNG')

    return {
        'path': str(out_path),
        'width': width,
        'height': height,
        'game': game,
        'league': str(league).upper(),
        'call': call,
        'confidence_tag': tier_tag,
        'date': dt_str,
        'spoken_confirmation': f"Share card ready for {game}: {call}, tagged {tier_tag}.",
    }
