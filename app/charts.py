"""Gráficos em SVG gerados no servidor.

Sem biblioteca de gráficos no navegador: carregam instantâneo no celular, funcionam
com a política de segurança (CSP) restrita e herdam fontes e cores do CSS.
"""

from decimal import Decimal
from html import escape

from markupsafe import Markup

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def compact_brl(value) -> str:
    v = float(value)
    if abs(v) >= 1_000_000:
        return f"R$ {v / 1_000_000:.1f} mi".replace(".", ",")
    if abs(v) >= 1_000:
        txt = f"{v / 1_000:.1f}".replace(".", ",").replace(",0", "")
        return f"R$ {txt} mil"
    return f"R$ {v:.0f}"


def _nice_max(value: float) -> float:
    if value <= 0:
        return 100.0
    magnitude = 10 ** (len(str(int(value))) - 1)
    for step in (1, 2, 2.5, 5, 10):
        if value <= step * magnitude:
            return step * magnitude
    return 10 * magnitude


def monthly_bars(series: list[dict]) -> Markup:
    """Entradas x saídas por mês. Barras finas lado a lado."""
    w, h, left, bottom, top = 360, 190, 44, 22, 10
    plot_w, plot_h = w - left - 4, h - bottom - top
    peak = _nice_max(max([float(m["income"]) for m in series] + [float(m["spending"]) for m in series] + [0]))
    n = len(series) or 1
    slot = plot_w / n
    bar = max(min(slot * 0.32, 12), 3)

    parts = [f'<svg class="grafico" viewBox="0 0 {w} {h}" role="img" aria-labelledby="gm-t gm-d">',
             '<title id="gm-t">Entradas e saídas por mês</title>']
    desc = "; ".join(
        f"{MESES[int(m['month'][5:]) - 1]}/{m['month'][2:4]}: entradas {compact_brl(m['income'])}, "
        f"saídas {compact_brl(m['spending'])}" for m in series)
    parts.append(f'<desc id="gm-d">{escape(desc)}</desc>')
    for frac in (0, 0.5, 1):
        y = top + plot_h * (1 - frac)
        parts.append(f'<line class="grade" x1="{left}" x2="{w - 4}" y1="{y:.1f}" y2="{y:.1f}"/>')
        parts.append(f'<text class="eixo" x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">'
                     f'{escape(compact_brl(peak * frac)) if frac else "0"}</text>')
    for i, m in enumerate(series):
        cx = left + slot * i + slot / 2
        for j, (key, cls) in enumerate((("income", "entrada"), ("spending", "saida"))):
            value = float(m[key])
            bh = plot_h * value / peak if peak else 0
            x = cx - bar - 1 if j == 0 else cx + 1
            parts.append(f'<rect class="barra-{cls}" x="{x:.1f}" y="{top + plot_h - bh:.1f}" '
                         f'width="{bar:.1f}" height="{max(bh, 0):.1f}" rx="1.5"/>')
        if n <= 6 or i % 2 == (n - 1) % 2:
            label = MESES[int(m["month"][5:]) - 1]
            parts.append(f'<text class="eixo" x="{cx:.1f}" y="{h - 6}" text-anchor="middle">{label}</text>')
    parts.append("</svg>")
    return Markup("".join(parts))


def pace_line(pace: dict) -> Markup:
    """Gasto acumulado no mês contra o mês anterior."""
    cur, prev = pace["current"], pace["previous"]
    w, h, left, bottom, top = 360, 170, 44, 22, 14
    plot_w, plot_h = w - left - 8, h - bottom - top
    days = max(pace["days"], len(prev), 2)
    peak = _nice_max(float(max([Decimal(0)] + cur + prev)))

    def points(values):
        return " ".join(
            f"{left + plot_w * (i / (days - 1)):.1f},{top + plot_h * (1 - float(v) / peak):.1f}"
            for i, v in enumerate(values))

    parts = [f'<svg class="grafico" viewBox="0 0 {w} {h}" role="img" aria-labelledby="gr-t gr-d">',
             '<title id="gr-t">Ritmo de gastos no mês</title>']
    desc = (f"Até agora: {compact_brl(cur[-1]) if cur else 'R$ 0'}. "
            f"Mês anterior inteiro: {compact_brl(prev[-1]) if prev else 'R$ 0'}.")
    parts.append(f'<desc id="gr-d">{escape(desc)}</desc>')
    for frac in (0, 0.5, 1):
        y = top + plot_h * (1 - frac)
        parts.append(f'<line class="grade" x1="{left}" x2="{w - 8}" y1="{y:.1f}" y2="{y:.1f}"/>')
        parts.append(f'<text class="eixo" x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">'
                     f'{escape(compact_brl(peak * frac)) if frac else "0"}</text>')
    for day in (1, 10, 20, days):
        x = left + plot_w * ((day - 1) / (days - 1))
        parts.append(f'<text class="eixo" x="{x:.1f}" y="{h - 6}" text-anchor="middle">{day}</text>')
    if prev:
        parts.append(f'<polyline class="linha-anterior" points="{points(prev)}"/>')
    if cur:
        parts.append(f'<polyline class="linha-atual" points="{points(cur)}"/>')
        last_x = left + plot_w * ((len(cur) - 1) / (days - 1))
        last_y = top + plot_h * (1 - float(cur[-1]) / peak)
        parts.append(f'<circle class="ponto-atual" cx="{last_x:.1f}" cy="{last_y:.1f}" r="3.5"/>')
    parts.append("</svg>")
    return Markup("".join(parts))


def share_bar(pct: float, color: str) -> Markup:
    """Barrinha horizontal de participação (cor via atributo, compatível com a CSP)."""
    width = max(min(pct, 100), 0.8)
    return Markup(
        '<svg class="fatia" viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true">'
        '<rect class="fatia-fundo" width="100" height="6" rx="3"/>'
        f'<rect width="{width:.2f}" height="6" rx="3" fill="{escape(color)}"/></svg>'
    )


def swatch(color: str) -> Markup:
    return Markup(f'<svg class="amostra" viewBox="0 0 10 10" aria-hidden="true">'
                  f'<rect width="10" height="10" rx="2" fill="{escape(color)}"/></svg>')
