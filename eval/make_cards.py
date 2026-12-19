"""Print the scenario cards as a page you can open in a browser, print, or share (eval/scenario_cards.html).

The phone page (/collect) shows these one by one; this sheet is for recording without the app or for review.
    backend\\venv\\Scripts\\python eval\\make_cards.py
"""
import html
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))
from app.scenarios import CARDS, LANG_LABEL  # noqa: E402

rows = []
for lang, name in LANG_LABEL.items():
    rows.append(f"<h2>{name} + English</h2><div class='grid'>")
    for c in (c for c in CARDS if c["lang"] == lang):
        rows.append(f"<div class='card'><span>{c['id']} · {c['intent'].replace('_', ' ').lower()}</span>"
                    f"<p>{html.escape(c['text'])}</p></div>")
    rows.append("</div>")
page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>VOXNOVA scenario cards</title>
<style>body{{font-family:system-ui,sans-serif;margin:24px;color:#111}}h1{{margin:0 0 4px}}h2{{margin:28px 0 10px;break-before:page}}
h2:first-of-type{{break-before:auto}}.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:10px}}
.card{{border:1px solid #bbb;border-radius:10px;padding:10px 12px;break-inside:avoid}}.card span{{font:11px monospace;color:#666}}
.card p{{margin:6px 0 0;font-size:15px;line-height:1.35}}.how{{background:#f3f6fa;border-radius:10px;padding:10px 14px;font-size:14px}}</style>
</head><body><h1>VOXNOVA test-set scenario cards</h1>
<div class="how">Read the card silently, then <b>say it your own way</b> in the card's language mixed with English, like talking to a
friend. Don't read it out. One request per recording. {len(CARDS)} cards.</div>{''.join(rows)}</body></html>"""
out = ROOT / "scenario_cards.html"
out.write_text(page, encoding="utf-8")
print("wrote", out)
