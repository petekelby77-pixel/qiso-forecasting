"""NWS Weather Adjustment for Outdoor NFL Totals (integrated into Totals Model v3).

Includes all 32 NFL stadiums with (lat, lon, roof_type: outdoor | dome | retractable).
Dome stadiums automatically receive 0.0 adjustment. Pulls free National Weather Service
forecasts (https://api.weather.gov/points/{lat},{lon}) with graceful offline fallback,
computes deterministic total-point shifts for rain, snow, wind, and extreme cold, and
logs every adjustment to logs/weather_adjustments.jsonl.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
DEFAULT_WEATHER_LOG = ROOT / 'logs/weather_adjustments.jsonl'
MAX_WEATHER_DROP = -8.5

# All 32 NFL teams -> stadium metadata (lat, lon, roof_type)
NFL_STADIUMS: Dict[str, Dict[str, Any]] = {
    'ARI': {'stadium': 'State Farm Stadium', 'lat': 33.5276, 'lon': -112.2626, 'roof_type': 'retractable'},
    'ATL': {'stadium': 'Mercedes-Benz Stadium', 'lat': 33.7554, 'lon': -84.4008, 'roof_type': 'dome'},
    'BAL': {'stadium': 'M&T Bank Stadium', 'lat': 39.2780, 'lon': -76.6227, 'roof_type': 'outdoor'},
    'BUF': {'stadium': 'Highmark Stadium', 'lat': 42.7738, 'lon': -78.7870, 'roof_type': 'outdoor'},
    'CAR': {'stadium': 'Bank of America Stadium', 'lat': 35.2258, 'lon': -80.8528, 'roof_type': 'outdoor'},
    'CHI': {'stadium': 'Soldier Field', 'lat': 41.8623, 'lon': -87.6167, 'roof_type': 'outdoor'},
    'CIN': {'stadium': 'Paycor Stadium', 'lat': 39.0955, 'lon': -84.5161, 'roof_type': 'outdoor'},
    'CLE': {'stadium': 'Huntington Bank Field', 'lat': 41.5061, 'lon': -81.6995, 'roof_type': 'outdoor'},
    'DAL': {'stadium': 'AT&T Stadium', 'lat': 32.7473, 'lon': -97.0945, 'roof_type': 'dome'},
    'DEN': {'stadium': 'Empower Field at Mile High', 'lat': 39.7439, 'lon': -105.0201, 'roof_type': 'outdoor'},
    'DET': {'stadium': 'Ford Field', 'lat': 42.3400, 'lon': -83.0456, 'roof_type': 'dome'},
    'GB':  {'stadium': 'Lambeau Field', 'lat': 44.5013, 'lon': -88.0622, 'roof_type': 'outdoor'},
    'HOU': {'stadium': 'NRG Stadium', 'lat': 29.6847, 'lon': -95.4107, 'roof_type': 'retractable'},
    'IND': {'stadium': 'Lucas Oil Stadium', 'lat': 39.7601, 'lon': -86.1639, 'roof_type': 'dome'},
    'JAX': {'stadium': 'EverBank Stadium', 'lat': 30.3240, 'lon': -81.6373, 'roof_type': 'outdoor'},
    'KC':  {'stadium': 'GEHA Field at Arrowhead Stadium', 'lat': 39.0489, 'lon': -94.4839, 'roof_type': 'outdoor'},
    'LV':  {'stadium': 'Allegiant Stadium', 'lat': 36.0909, 'lon': -115.1833, 'roof_type': 'dome'},
    'LAC': {'stadium': 'SoFi Stadium', 'lat': 33.9535, 'lon': -118.3392, 'roof_type': 'dome'},
    'LAR': {'stadium': 'SoFi Stadium', 'lat': 33.9535, 'lon': -118.3392, 'roof_type': 'dome'},
    'MIA': {'stadium': 'Hard Rock Stadium', 'lat': 25.9580, 'lon': -80.2389, 'roof_type': 'outdoor'},
    'MIN': {'stadium': 'U.S. Bank Stadium', 'lat': 44.9736, 'lon': -93.2575, 'roof_type': 'dome'},
    'NE':  {'stadium': 'Gillette Stadium', 'lat': 42.0909, 'lon': -71.2643, 'roof_type': 'outdoor'},
    'NO':  {'stadium': 'Caesars Superdome', 'lat': 29.9511, 'lon': -90.0812, 'roof_type': 'dome'},
    'NYG': {'stadium': 'MetLife Stadium', 'lat': 40.8128, 'lon': -74.0742, 'roof_type': 'outdoor'},
    'NYJ': {'stadium': 'MetLife Stadium', 'lat': 40.8128, 'lon': -74.0742, 'roof_type': 'outdoor'},
    'PHI': {'stadium': 'Lincoln Financial Field', 'lat': 39.9008, 'lon': -75.1675, 'roof_type': 'outdoor'},
    'PIT': {'stadium': 'Acrisure Stadium', 'lat': 40.4468, 'lon': -80.0158, 'roof_type': 'outdoor'},
    'SF':  {'stadium': 'Levi Stadium', 'lat': 37.4033, 'lon': -121.9694, 'roof_type': 'outdoor'},
    'SEA': {'stadium': 'Lumen Field', 'lat': 47.5952, 'lon': -122.3316, 'roof_type': 'outdoor'},
    'TB':  {'stadium': 'Raymond James Stadium', 'lat': 27.9759, 'lon': -82.5033, 'roof_type': 'outdoor'},
    'TEN': {'stadium': 'Nissan Stadium', 'lat': 36.1665, 'lon': -86.7713, 'roof_type': 'outdoor'},
    'WAS': {'stadium': 'Northwest Stadium', 'lat': 38.9076, 'lon': -76.8645, 'roof_type': 'outdoor'},
}

TEAM_NAME_TO_ABBR = {
    'bengals': 'CIN', 'cincinnati': 'CIN', 'browns': 'CLE', 'cleveland': 'CLE',
    'packers': 'GB', 'green bay': 'GB', 'bills': 'BUF', 'buffalo': 'BUF',
    'bears': 'CHI', 'chicago': 'CHI', 'chiefs': 'KC', 'kansas city': 'KC',
    'ravens': 'BAL', 'baltimore': 'BAL', 'steelers': 'PIT', 'pittsburgh': 'PIT',
    'lions': 'DET', 'detroit': 'DET', 'vikings': 'MIN', 'minnesota': 'MIN',
    'cowboys': 'DAL', 'dallas': 'DAL', 'saints': 'NO', 'new orleans': 'NO',
    'falcons': 'ATL', 'atlanta': 'ATL', 'colts': 'IND', 'indianapolis': 'IND',
    'raiders': 'LV', 'las vegas': 'LV', 'rams': 'LAR', 'chargers': 'LAC',
    'dolphins': 'MIA', 'miami': 'MIA', 'patriots': 'NE', 'new england': 'NE',
    'giants': 'NYG', 'jets': 'NYJ', 'eagles': 'PHI', 'philadelphia': 'PHI',
    'seahawks': 'SEA', 'seattle': 'SEA', '49ers': 'SF', 'san francisco': 'SF',
    'buccaneers': 'TB', 'tampa bay': 'TB', 'titans': 'TEN', 'tennessee': 'TEN',
    'commanders': 'WAS', 'washington': 'WAS', 'jaguars': 'JAX', 'jacksonville': 'JAX',
    'panthers': 'CAR', 'carolina': 'CAR', 'broncos': 'DEN', 'denver': 'DEN',
    'cardinals': 'ARI', 'arizona': 'ARI', 'texans': 'HOU', 'houston': 'HOU',
}


def resolve_stadium(home_team: str) -> Optional[Dict[str, Any]]:
    k = (home_team or '').strip().upper()
    if k in NFL_STADIUMS:
        return dict(NFL_STADIUMS[k], team=k)
    low = (home_team or '').strip().lower()
    for name, abbr in TEAM_NAME_TO_ABBR.items():
        if name in low:
            return dict(NFL_STADIUMS[abbr], team=abbr)
    return None


def _parse_wind_mph(wind_str: Any) -> float:
    if isinstance(wind_str, (int, float)):
        return float(wind_str)
    nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', str(wind_str or ''))]
    return max(nums) if nums else 0.0


def fetch_nws_conditions(lat: float, lon: float, fetch_json: Optional[Callable[[str], Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """Pull free NWS forecast conditions for (lat, lon); returns None on timeout/error."""
    def _get(url: str) -> Dict[str, Any]:
        if fetch_json is not None:
            return fetch_json(url)
        req = Request(url, headers={'User-Agent': 'QISO-Weather-Research/1.0 (contact@rockcityread.local)'})
        with urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode('utf-8'))

    try:
        pt = _get(f'https://api.weather.gov/points/{lat:.4f},{lon:.4f}')
        fc_url = pt['properties']['forecast']
        fc = _get(fc_url)
        period = fc['properties']['periods'][0]
        short = str(period.get('shortForecast', '')).lower()
        precip_type = 'snow' if ('snow' in short or 'blizzard' in short) else ('heavy_rain' if 'heavy rain' in short else ('rain' in short or 'shower' in short or 'storm' in short) and 'rain' or 'none')
        prob = (period.get('probabilityOfPrecipitation') or {}).get('value')
        return {
            'temp_f': float(period.get('temperature', 60)),
            'wind_mph': _parse_wind_mph(period.get('windSpeed', 0)),
            'precip_type': precip_type,
            'precip_prob': float(prob) if prob is not None else (80.0 if precip_type != 'none' else 0.0),
            'short_forecast': period.get('shortForecast', ''),
        }
    except Exception:
        return None


def compute_weather_adjustment(
    home_team: str,
    raw_total: float,
    conditions: Optional[Dict[str, Any]] = None,
    game: str = '',
    log_path: Optional[Path] = DEFAULT_WEATHER_LOG,
    log: bool = False,
) -> Dict[str, Any]:
    """Compute transparent NFL total adjustment for outdoor stadiums (dome = 0.0)."""
    stad = resolve_stadium(home_team)
    roof = stad['roof_type'] if stad else 'outdoor'
    stadium_name = stad['stadium'] if stad else 'Unknown Stadium'

    if roof == 'dome' or not conditions:
        delta = 0.0
    else:
        delta = 0.0
        precip = str(conditions.get('precip_type', 'none')).lower()
        p_prob = float(conditions.get('precip_prob', 100.0))
        wind = float(conditions.get('wind_mph', 0.0))
        temp = float(conditions.get('temp_f', 60.0))

        # Precipitation impact (requires >= 40% probability)
        if p_prob >= 40.0:
            if precip in ('heavy_rain', 'heavy rain', 'downpour'):
                delta -= 5.0
            elif precip == 'rain':
                delta -= 3.5 if p_prob < 75.0 else 4.5
            elif precip in ('blizzard', 'heavy_snow'):
                delta -= 6.5
            elif precip == 'snow':
                delta -= 4.5

        # Sustained wind impact
        if wind >= 25.0:
            delta -= 4.5
        elif wind >= 20.0:
            delta -= 3.0
        elif wind >= 15.0:
            delta -= 1.5

        # Extreme cold impact
        if temp < 15.0:
            delta -= 2.5
        elif temp < 25.0:
            delta -= 1.5

        # Retractable roofs typically close in severe weather (halve outdoor impact unless explicitly open)
        if roof == 'retractable' and not conditions.get('roof_open', False):
            delta = 0.0

        delta = round(max(MAX_WEATHER_DROP, delta), 2)

    adjusted = round(float(raw_total) + delta, 2)
    record = {
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'game': game or f'vs {home_team}',
        'stadium': stadium_name,
        'roof_type': roof,
        'conditions': conditions or {},
        'raw_total': round(float(raw_total), 2),
        'adjusted_total': adjusted,
        'points_changed': delta,
    }
    if log and log_path is not None:
        p = Path(log_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open('a', encoding='utf-8') as f:
            f.write(json.dumps(record) + '\n')
    return record
