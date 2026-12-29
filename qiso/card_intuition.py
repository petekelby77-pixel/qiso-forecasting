"""Save a bet logged from a pick card into the existing Human Intuition log."""
from __future__ import annotations

import json
import math
import re


def _number(v, name, required=False):
    if v is None or str(v).strip() == '':
        if required:
            raise ValueError(f'{name} is required')
        return None
    if isinstance(v, bool):
        raise ValueError(f'{name} must be a number')
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        raise ValueError(f'{name} must be a number')
    if not math.isfinite(x):
        raise ValueError(f'{name} must be a number')
    return x


def add(payload):
    from qiso import intuition as hi
    if not isinstance(payload, dict):
        return None, 'JSON object required'
    try:
        market = hi._clean(payload.get('market')).lower()
        if market not in hi.MARKETS:
            raise ValueError('Choose moneyline, spread, or total')
        side = hi._clean(payload.get('side'))
        if not side:
            raise ValueError('Side is required')
        line = _number(payload.get('line'), 'Line', required=market in ('spread', 'total'))
        stake = round(_number(payload.get('stake'), 'Stake', required=True), 2)
        if stake <= 0 or stake > 1000000:
            raise ValueError('Stake must be greater than $0')
        odds = _number(payload.get('odds'), 'Odds')
        if odds is not None:
            if odds != int(odds) or abs(odds) < 100:
                raise ValueError('Enter American odds such as -110 or +120, or leave odds blank')
            odds = int(odds)
        if market == 'total':
            side = side.capitalize()
            if side not in ('Over', 'Under'):
                raise ValueError('Total must be Over or Under')
            if line < 0:
                raise ValueError('Total cannot be negative')
            pick = f'{side} {line:g}'
        elif market == 'spread':
            pick = f'{side} {line:+g}' if line != 0 else f'{side} +0'
        else:
            pick = side
            line = None

        model_side = hi._clean(payload.get('model_side'))
        model_market = hi._clean(payload.get('model_market')).lower() or 'moneyline'
        agree = side == model_side and market == model_market
        game_date = hi._clean(payload.get('game_date'), 10)
        if game_date and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', game_date):
            raise ValueError('Invalid game date')

        details = ['Stake ' + '$' + f'{stake:.2f}']
        if odds is not None:
            details.append(f'Odds {odds:+d}')
        note = hi._clean(payload.get('note'), 400)
        full_note = ' · '.join(details) + (f' · {note}' if note else '')
        model_pick = hi._clean(payload.get('model_pick'))
        if market != 'moneyline':
            model_pick = hi._clean(payload.get('model_market_pick'))
        entry, err = hi.validate_entry({
            'matchup': payload.get('matchup'),
            'event_id': payload.get('event_id'),
            'sport': payload.get('sport'),
            'market': market,
            'model_pick': model_pick,
            'model_prob': payload.get('model_prob') if market == 'moneyline' else None,
            'intuition_pick': pick,
            'action': 'AGREE' if agree else 'OVERRIDE',
            'conviction': 3,
            'factor': 'Pure Gut',
            'note': full_note,
        })
        if err:
            return None, err
        entry.update({
            'game_date': game_date, 'line': line, 'odds': odds,
            'stake': stake, 'cost': stake, 'source': 'pick_card',
        })
        request_id = hi._clean(payload.get('request_id'), 80)
        if request_id:
            entry['request_id'] = request_id
        with hi._LOCK:
            path = hi.log_path()
            if path.is_file():
                # Never replace an unreadable existing log.
                try:
                    doc = json.loads(path.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    return None, 'Existing Human Intuition log could not be read; nothing was saved'
                existing = doc.get('entries') if isinstance(doc, dict) else doc
                if not isinstance(existing, list):
                    return None, 'Existing Human Intuition log has an unexpected format; nothing was saved'
            else:
                existing = []
            if request_id:
                for e in existing:
                    if isinstance(e, dict) and e.get('request_id') == request_id:
                        return e, None
            entries = list(existing)
            entries.append(entry)
            hi._save_entries(entries)
        return entry, None
    except ValueError as exc:
        return None, str(exc)
