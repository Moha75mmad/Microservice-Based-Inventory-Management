import io

from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

THEMES = {
    "light": {"surface": "#ffffff", "ink": "#18181b", "muted": "#5b5b64", "line": "#dddde2", "mark": "#059669", "low": "#d97706"},
    "dark": {"surface": "#18181b", "ink": "#f4f4f5", "muted": "#a1a1aa", "line": "#2b2b30", "mark": "#10b981", "low": "#d97706"},
}
MAX_CATEGORIES = 12


def short(n, _=None):
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= size:
            return f"{n / size:.1f}".rstrip("0").rstrip(".") + unit
    return f"{n:,.0f}"


def draw_report(df, threshold, theme="light"):
    """Chart of the stock value and the number of low products in each category, as a PNG"""
    c = THEMES[theme]
    top = df.head(MAX_CATEGORIES).iloc[::-1]
    rows = max(len(top), 1)
    # Figure instead of pyplot, because pyplot is not safe with simultaneous requests
    fig = Figure(figsize=(11, 1.3 + 0.42 * rows), dpi=150, facecolor=c["surface"], layout="constrained")
    axes = fig.subplots(1, 2, sharey=True)
    for ax, column, title in (
        (axes[0], "value", "Stock value"),
        (axes[1], "low_stock", f"Products with fewer than {threshold} units"),
    ):
        ax.set_facecolor(c["surface"])
        ax.set_title(title, loc="left", color=c["ink"], fontsize=12, fontweight="bold", pad=12)
        ax.spines[["top", "right", "bottom"]].set_visible(False)
        ax.spines["left"].set_color(c["line"])
        ax.tick_params(left=False, bottom=False, labelbottom=False, labelcolor=c["ink"], labelsize=10)
        if top.empty:
            ax.text(0.5, 0.5, "No inventory yet", transform=ax.transAxes, ha="center", va="center", color=c["muted"])
            continue
        bars = ax.barh(top["category"].astype(str).str.slice(0, 28), top[column], height=0.55, color=c["low" if column == "low_stock" else "mark"])
        ax.bar_label(bars, labels=[short(v) for v in top[column]], padding=6, color=c["ink"], fontsize=10)
        ax.margins(x=0.18)
        ax.xaxis.set_major_formatter(FuncFormatter(short))
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png")
    return buffer.getvalue()
