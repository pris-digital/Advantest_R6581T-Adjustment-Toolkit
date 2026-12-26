"""INL plots. Rerun for a finished run with:  python3 Code/plot.py runs/<date-time>"""
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import inl

BAND_UV = 1.0      # shaded target band: 1 uV is 0.1 ppm of the 10 V range
BEFORE, AFTER, REF = "#d55e00", "#0072b2", "#777777"


def make_figure(before, after=None):
    """Build the figure from one or two inl.analyse() results."""
    worst = f"{before['Diff'].abs().max() * 1e6:.2f} µV"
    if after is not None:
        worst += f" before → {after['Diff'].abs().max() * 1e6:.2f} µV after"

    fig = make_subplots(
        rows=3, cols=1, row_heights=[0.45, 0.3, 0.25], vertical_spacing=0.09,
        subplot_titles=(
            "Error against the reference DMM (closer to zero is better)",
            "Zoom: −0.1 V to 0 V",
            "Each meter against the source setting (context)"))

    for result, label, colour, symbol in ((before, "Before", BEFORE, "circle"),
                                          (after, "After", AFTER, "diamond")):
        if result is None:
            continue
        x = result.index
        for row in (1, 2):
            fig.add_trace(go.Scatter(
                x=x, y=result["Diff"] * 1e6, name=f"{label}: R6581T − reference",
                legendgroup=label, showlegend=row == 1, mode="lines+markers",
                line=dict(color=colour, width=2.5),
                marker=dict(size=8, symbol=symbol),
                hovertemplate="%{x} V: %{y:.2f} µV"), row=row, col=1)
        for column, meter, dash, c in (("DutINL", "R6581T", "solid", colour),
                                       ("RefINL", "reference", "dash" if label == "Before" else "dot", REF)):
            fig.add_trace(go.Scatter(
                x=x, y=result[column] * 1e6, mode="lines",
                name=f"{label}: {meter} − source", legendgroup=label,
                line=dict(color=c, dash=dash, width=1.5),
                hovertemplate="%{x} V: %{y:.2f} µV"), row=3, col=1)

    for row in (1, 2):
        fig.add_hrect(y0=-BAND_UV, y1=BAND_UV, fillcolor="#009e73",
                      opacity=0.12, line_width=0, row=row, col=1)
    fig.add_annotation(x=10, y=BAND_UV, text=f"±{BAND_UV:g} µV", showarrow=False,
                       xanchor="right", yanchor="bottom",
                       font=dict(color="#00785a"), row=1, col=1)

    fig.update_xaxes(range=[-10.6, 10.6], dtick=2, ticksuffix=" V")
    fig.update_xaxes(range=[-0.106, 0.006], dtick=0.02, row=2, col=1)
    fig.update_yaxes(title_text="µV", zerolinecolor="#444", zerolinewidth=1)
    fig.update_layout(
        template="plotly_white", hovermode="closest",
        title=dict(text=f"R6581T linearity, 10 V range<br>"
                        f"<sup>Largest difference from reference: {worst}</sup>"),
        legend=dict(orientation="h", y=-0.06, x=0),
        margin=dict(l=70, r=30, t=110, b=100))
    return fig


def save_plot(run_dir, before, after=None):
    """A plotting problem must never stop the adjustment."""
    try:
        fig = make_figure(before, after)
        fig.write_html(run_dir / "inl_evaluation_plots.html")
        fig.write_image(run_dir / "inl_evaluation_plots.png",
                        width=1000, height=1200, scale=1.5)
    except Exception as error:
        print(f"Could not save plot: {error}")


if __name__ == "__main__":
    run = Path(sys.argv[1])
    results = [inl.analyse(pd.read_csv(run / name))
               for name in ("data.csv", "data_post.csv")
               if (run / name).exists()]
    save_plot(run, *results)
