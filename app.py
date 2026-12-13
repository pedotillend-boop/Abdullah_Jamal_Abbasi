"""Charge calculator for alloy melting and casting. Run: python app.py"""
from flask import Flask, render_template_string, request

app = Flask(__name__)

ELEMENTS = {
    "Ag": "Silver", "Al": "Aluminium", "As": "Arsenic", "Au": "Gold", "B": "Boron",
    "Be": "Beryllium", "Bi": "Bismuth", "Ca": "Calcium", "Cd": "Cadmium", "Ce": "Cerium",
    "Co": "Cobalt", "Cr": "Chromium", "Cu": "Copper", "Fe": "Iron", "Ga": "Gallium",
    "Gd": "Gadolinium", "Ge": "Germanium", "Hf": "Hafnium", "In": "Indium",
    "La": "Lanthanum", "Li": "Lithium", "Mg": "Magnesium", "Mn": "Manganese",
    "Mo": "Molybdenum", "Na": "Sodium", "Nb": "Niobium", "Nd": "Neodymium",
    "Ni": "Nickel", "P": "Phosphorus", "Pb": "Lead", "Pd": "Palladium",
    "Pt": "Platinum", "Sb": "Antimony", "Sc": "Scandium", "Si": "Silicon",
    "Sn": "Tin", "Sr": "Strontium", "Ta": "Tantalum", "Ti": "Titanium",
    "V": "Vanadium", "W": "Tungsten", "Y": "Yttrium", "Zn": "Zinc", "Zr": "Zirconium",
}

# Typical grades (wt%). Anything not listed is suggested as a pure element.
LIBRARY = {
    "Al": {"Cu": ("Al-50Cu", 50), "Si": ("Al-20Si", 20), "Mn": ("Al-10Mn", 10),
           "Fe": ("Al-10Fe", 10), "Ti": ("Al-10Ti", 10), "B": ("Al-3B", 3),
           "Cr": ("Al-10Cr", 10), "Zr": ("Al-10Zr", 10), "Ni": ("Al-20Ni", 20),
           "Sr": ("Al-10Sr", 10)},
    "Cu": {"P": ("Cu-15P", 15), "Si": ("Cu-10Si", 10), "Cr": ("Cu-10Cr", 10),
           "Zr": ("Cu-33Zr", 33), "Mn": ("Cu-30Mn", 30)},
    "Mg": {"Zr": ("Mg-30Zr", 30), "Y": ("Mg-30Y", 30), "Gd": ("Mg-30Gd", 30),
           "Mn": ("Mg-5Mn", 5)},
}


def number(text, label, low, high):
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"{label}: enter a number.")
    if not low <= value <= high:
        raise ValueError(f"{label}: must be between {low} and {high}.")
    return value


def read_targets(form, base):
    targets = {}
    for el, pct, rec in zip(form.getlist("el"), form.getlist("pct"), form.getlist("rec")):
        el = el.strip().capitalize()
        if not el:
            continue
        if el == base or el in targets:
            raise ValueError(f"{el}: list each alloying element once, without the base metal.")
        targets[el] = (number(pct, f"{el} wt%", 0.0001, 99),
                       number(rec or "100", f"{el} recovery", 1, 100) / 100)
    if not targets:
        raise ValueError("Add at least one alloying element.")
    if sum(t for t, _ in targets.values()) >= 100:
        raise ValueError("Alloying elements must total less than 100%.")
    return targets


def suggest(base, targets):
    rows = []
    for el in targets:
        name, pct = LIBRARY.get(base, {}).get(el, (f"Pure {el}", 100))
        rows.append((name, f"{el}={pct}"))
    return rows


def read_masters(rows):
    masters = []
    for name, text in rows:
        if not text.strip():
            continue
        comp = {}
        for part in text.split(","):
            el, _, pct = part.partition("=")
            comp[el.strip().capitalize()] = number(pct, f"{name or text}", 0.001, 100) / 100
        if sum(comp.values()) > 1.000001:
            raise ValueError(f"{name or text}: composition is over 100%.")
        masters.append((name.strip() or text, comp))
    return masters


def calculate(base, purity, targets, masters):
    """Non-negative least squares on element balances, for a 1000 g melt."""
    for el in targets:
        if not any(el in comp for _, comp in masters):
            raise ValueError(f"No master alloy supplies {el}.")
    # Each equation is divided by its target so trace elements count equally.
    A = [[comp.get(el, 0) * rec / (pct * 10) for _, comp in masters]
         for el, (pct, rec) in targets.items()]
    x = [0.0] * len(masters)
    residual = [-1.0] * len(targets)
    for _ in range(20000):
        for j in range(len(masters)):
            norm = sum(row[j] ** 2 for row in A)
            if norm:
                new = max(0, x[j] - sum(r * row[j] for r, row in zip(residual, A)) / norm)
                residual = [r + row[j] * (new - x[j]) for r, row in zip(residual, A)]
                x[j] = new
    base_g = 1000 - sum(x)
    if base_g < 0:
        raise ValueError("Not achievable: these master alloys are too dilute. Use richer ones.")

    found = {}
    for (_, comp), grams in zip(masters, x):
        for el, frac in comp.items():
            rec = targets[el][1] if el in targets else 1
            found[el] = found.get(el, 0) + grams * frac * rec
        found[base] = found.get(base, 0) + grams * (1 - sum(comp.values()))
    found[base] = found.get(base, 0) + base_g * purity
    found["Impurities from base"] = base_g * (1 - purity)
    total = sum(found.values())

    weights = [(f"{base} base metal", base_g)] + [(n, g) for (n, _), g in zip(masters, x)]
    final = [(el, g / total * 100, targets.get(el, (None,))[0]) for el, g in found.items()]
    off = [el for el, pct, t in final if t and abs(pct - t) > 0.02 * t]
    return weights, final, off


PAGE = """
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Melt charge calculator</title>
<style>
 :root{--bg:#f4f1ec;--card:#fff;--ink:#1d1b19;--mute:#6b645c;--line:#ddd6cc;--hot:#c2410c;--cool:#0f766e}
 @media(prefers-color-scheme:dark){:root{--bg:#161412;--card:#211e1b;--ink:#f1ece6;--mute:#a39a8f;--line:#3a352f;--hot:#fb923c;--cool:#2dd4bf}}
 *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
 header{padding:2rem 1rem 1.2rem;border-bottom:4px solid var(--hot);max-width:62rem;margin:auto}
 header h1{margin:0;font-size:clamp(1.6rem,4vw,2.3rem)} header p{margin:.3rem 0 0;color:var(--mute)}
 main{max-width:62rem;margin:auto;padding:1rem;display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(20rem,1fr))}
 section{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1rem 1.2rem}
 section.wide{grid-column:1/-1} h2{margin:0 0 .6rem;font-size:1.05rem}
 h2 b{display:inline-grid;place-items:center;width:1.7rem;height:1.7rem;margin-right:.5rem;border-radius:50%;background:var(--hot);color:#fff;font-size:.9rem}
 .hint{color:var(--mute);font-size:.9rem;margin:0 0 .6rem}
 input,select,button{font:inherit;padding:.45rem .55rem;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink);max-width:100%}
 .row{display:flex;gap:.4rem;margin:.3rem 0} .row select{flex:2;min-width:0} .row input{flex:1;min-width:0}
 button{cursor:pointer} .go{background:var(--hot);color:#fff;border:0;font-weight:600;padding:.7rem 1.6rem}
 .ghost{background:none} label{display:block;margin:.4rem 0 .15rem;font-size:.9rem;color:var(--mute)}
 .warn{border-left:4px solid #d33;padding-left:.8rem} table{border-collapse:collapse;width:100%}
 td,th{padding:.35rem .5rem;text-align:left;border-bottom:1px solid var(--line)} td.n,th.n{text-align:right}
 .bar{height:.7rem;border-radius:4px;background:var(--hot)} .bar.t{background:var(--cool);height:.4rem;margin-top:2px}
 .chart div.l{display:flex;justify-content:space-between;font-size:.9rem;margin-top:.5rem}
 .key{font-size:.85rem;color:var(--mute)}
</style></head><body>
{% macro pick(name, cur) %}<select name="{{ name }}" aria-label="Element">
 {% if name != 'base' %}<option value="">Choose element…</option>{% endif %}
 {% for s, n in elements.items() %}<option value="{{ s }}" {{ 'selected' if s == cur }}>{{ s }} · {{ n }}</option>{% endfor %}</select>{% endmacro %}
<header><h1>Melt charge calculator</h1><p>Master alloy and base metal weights for alloy melting and casting.</p></header>
<form method="post"><main>
 <section><h2><b>1</b>Base metal</h2>
  <label>Metal</label>{{ pick('base', f.get('base', 'Al')) }}
  <label>Purity %</label><input name="purity" value="{{ f.get('purity', '99.99') }}" required>
  <label>Casting weight (g)</label><input name="weight" value="{{ f.get('weight', '1000') }}"></section>
 <section><h2><b>2</b>Required composition</h2>
  <p class="hint">Element, wt%, recovery % (lower it for losses such as Mg burn-off).</p>
  <div id="targets">{% for el, pct, rec in targets %}
   <div class="row">{{ pick('el', el) }}<input name="pct" value="{{ pct }}" placeholder="wt%" aria-label="wt%">
   <input name="rec" value="{{ rec }}" placeholder="rec %" aria-label="Recovery %"></div>{% endfor %}</div>
  <button type="button" class="ghost" onclick="add('targets')">+ Add element</button></section>
 <section class="wide"><h2><b>3</b>Master alloys</h2>
  <p class="hint">Name and composition, e.g. <b>Cu=50</b> or <b>Ti=5, B=1</b>. The balance is taken as base metal.</p>
  <div id="masters">{% for name, comp in masters %}
   <div class="row"><input name="mname" value="{{ name }}" placeholder="Al-50Cu" aria-label="Name">
   <input name="mcomp" value="{{ comp }}" placeholder="Cu=50" aria-label="Composition"></div>{% endfor %}</div>
  <button type="button" class="ghost" onclick="add('masters')">+ Add master alloy</button>
  <button name="action" value="suggest" class="ghost">Suggest master alloys</button>
  <p><button name="action" value="calc" class="go">Calculate charge</button></p></section>
</main></form>
<main>
{% if error %}<section class="wide warn" role="alert">{{ error }}</section>{% endif %}
{% if result %}
 <section><h2>Charge weights</h2>
  <table><tr><th>Material</th><th class="n">1000 g melt</th>{% if weight != 1000 %}<th class="n">{{ weight }} g melt</th>{% endif %}</tr>
  {% for name, g in result[0] %}<tr><td>{{ name }}</td><td class="n">{{ '%.2f'|format(g) }} g</td>
  {% if weight != 1000 %}<td class="n">{{ '%.2f'|format(g * weight / 1000) }} g</td>{% endif %}</tr>{% endfor %}</table></section>
 <section class="chart"><h2>Charge chart</h2>
  {% for name, g in result[0] %}<div class="l"><span>{{ name }}</span><span>{{ '%.1f'|format(g / 10) }}%</span></div>
  <div class="bar" style="width:{{ g / 10 }}%"></div>{% endfor %}</section>
 <section class="wide chart"><h2>Expected vs required composition</h2>
  <p class="key">Orange: expected in the casting. Green: required.</p>
  {% for el, pct, t in result[1] if t %}{% set top = [pct, t]|max %}
  <div class="l"><span>{{ el }}</span><span>{{ '%.3f'|format(pct) }} expected / {{ t }} required</span></div>
  <div class="bar" style="width:{{ pct / top * 100 }}%"></div><div class="bar t" style="width:{{ t / top * 100 }}%"></div>{% endfor %}
  {% if result[2] %}<p class="warn">Off target by more than 2%: {{ result[2]|join(', ') }}. Change the master alloys.</p>{% endif %}
  <details><summary>Full composition</summary><table>
  {% for el, pct, t in result[1] %}<tr><td>{{ el }}</td><td class="n">{{ '%.3f'|format(pct) }}%</td></tr>{% endfor %}</table></details></section>
{% endif %}
</main>
<script>
function add(id){const b=document.getElementById(id),r=b.lastElementChild.cloneNode(true);
 r.querySelectorAll('input').forEach(i=>i.value='');r.querySelectorAll('select').forEach(s=>s.selectedIndex=0);b.appendChild(r)}
</script></body></html>
"""


@app.route("/", methods=["GET", "POST"])
def home():
    f = request.form
    targets = list(zip(f.getlist("el"), f.getlist("pct"), f.getlist("rec"))) or [("", "", "100")]
    masters = list(zip(f.getlist("mname"), f.getlist("mcomp"))) or [("", "")]
    result = error = None
    weight = 1000
    if request.method == "POST":
        try:
            base = f["base"].strip().capitalize()
            wanted = read_targets(f, base)
            if f.get("action") == "suggest":
                masters = suggest(base, wanted)
            else:
                purity = number(f["purity"], "Purity", 50, 100) / 100
                weight = number(f["weight"], "Casting weight", 1, 1e9)
                result = calculate(base, purity, wanted, read_masters(masters))
        except ValueError as e:
            error = str(e)
    return render_template_string(PAGE, elements=ELEMENTS, f=f, targets=targets, masters=masters,
                                  result=result, error=error, weight=weight)


if __name__ == "__main__":
    app.run()
