#!/usr/bin/env python3
"""Optional publication figure from exact cell data (matplotlib required)."""

import _paths  # noqa: F401
import argparse, json
from fractions import Fraction
from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Patch
from matplotlib.lines import Line2D


def plot(data, out):
    fig, axes = plt.subplots(1, 3, figsize=(10.2, 3.8), sharex=True, sharey=True)
    goal = "known_origin_when_common_age_rejection_possible"
    colors = {"meets": "#157a70", "violates": "#e5e7eb", "unknown": "#f9c74f"}
    names = [
        ("fixed", "Fixed limits", r"$0<d\leq f<d+1$"),
        ("linked", "Shared limits", r"$\varnothing$"),
        ("mixed", "Mixed limits", r"$1<d\leq f<2d-1$"),
    ]
    for ax, (case, title, formula) in zip(axes, names):
        s = data["suites"][case]
        cells = s["cells"]
        box = s["request"]["box"]
        # Draw open strata from highest dimension to lowest: each boundary is
        # overlaid according to its OWN classification, not the polygon color.
        for c in sorted(cells, key=lambda x: -x["dimension"]):
            v = [tuple(float(Fraction(x)) for x in p) for p in c["closure_vertices"]]
            status = c["goals"][goal]
            color = colors[status]
            if c["dimension"] == 2:
                ax.add_patch(
                    Polygon(v, facecolor=color, edgecolor="none", alpha=0.8, zorder=1)
                )
            elif c["dimension"] == 1:
                ax.plot(
                    *zip(*v),
                    color=color if status != "violates" else "#828991",
                    linewidth=1.35,
                    zorder=2,
                    solid_capstyle="butt",
                )
            else:
                ax.scatter(
                    *v[0],
                    s=15,
                    c=color if status != "violates" else "#717780",
                    edgecolor="white",
                    linewidth=0.3,
                    zorder=3,
                )
        ax.set_xlim(-0.12, box["d"] + 0.12)
        ax.set_ylim(-0.12, box["f"] + 0.12)
        ax.set_aspect("equal")
        ax.set_xticks(range(box["d"] + 1))
        ax.set_yticks(range(box["f"] + 1))
        ax.set_title(title + "\n" + formula, fontsize=11)
        ax.set_xlabel("Deadline d")
        ax.tick_params(labelsize=9)
        ax.grid(False)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Maximum age f")
    fig.legend(
        handles=[
            Patch(facecolor=colors["meets"], label="Goal met"),
            Patch(
                facecolor=colors["violates"], edgecolor="#828991", label="Goal not met"
            ),
            Line2D(
                [0],
                [0],
                color="#828991",
                marker="o",
                markersize=4,
                label="Boundary strata (classified separately)",
            ),
        ],
        loc="lower center",
        ncol=3,
        frameon=False,
        fontsize=9,
        bbox_to_anchor=(0.5, 0.015),
    )
    fig.suptitle(
        "Exact synthesis: joint age rejection and no ignorance of second-session origin",
        fontsize=12,
        fontweight="semibold",
        y=0.99,
    )
    fig.subplots_adjust(left=0.075, right=0.99, top=0.81, bottom=0.22, wspace=0.17)
    fig.savefig(out.with_suffix(".svg"), bbox_inches="tight")
    fig.savefig(out.with_suffix(".png"), dpi=200, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("results", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    plot(json.loads(a.results.read_text()), a.output)
