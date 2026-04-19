
import warnings
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=FutureWarning)

import os
import tempfile
os.environ.setdefault("MPLCONFIGDIR", "D:/Research/2-ChartAgent/mplconfig")
os.environ.setdefault("TMP", "D:/Research/2-ChartAgent/tempdir")
os.environ.setdefault("TEMP", "D:/Research/2-ChartAgent/tempdir")
tempfile.tempdir = os.environ["TMP"]

import sys
sys.path.insert(0, 'D:/Research/2-ChartAgent/metal_upstream/src/packages/ChartMimic')
# ===================
# Part 1: Importing Libraries
# ===================
import matplotlib.pyplot as plt
import numpy as np

np.random.seed(0)


# ===================
# Part 2: Data Preparation
# ===================
# Categories and values for different countries
categories = ["Germany", "China", "USA", "India", "Brazil"][::-1]
energy_consumption = [-4000, -6000, -5500, -3000, -2000][
    ::-1
]  # Total energy consumption in Petajoules
consumption_error = [400, 550, 400, 550, 400][
    ::-1
]  # Error values for energy consumption

renewable_energy = [20, 25, 18, 15, 10][
    ::-1
]  # Renewable energy usage as percentage of total
renewable_error = [3, 3.5, 4, 2.5, 3.8][::-1]  # Error values for renewable energy usage
xlabels = ["Energy Consumption (Petajoules)", "Renewable Energy Usage (%)"]
titles = ["Total Energy Consumption by Country", "Renewable Energy Usage by Country"]
xlims = [[-6500, 0], [0, 30]]


# ===================
# Part 3: Plot Configuration and Rendering
# ===================
# Create horizontal bar chart with subplots
fig, axes = plt.subplots(1, 2, figsize=(10, 6), sharey=True)  # Adjust figure size

# Setting colors for the bars
neg_colors = ["#c5b3d6"] * 5
pos_colors = ["#76d7c4"] * 5

# Plotting bars for negative values (Energy Consumption)
bars = axes[0].barh(
    categories,
    energy_consumption,
    color=neg_colors,
    edgecolor="white",
    height=0.5,
    xerr=consumption_error,
    capsize=0,
)
axes[0].set_xlabel(xlabels[0])
axes[0].set_title(titles[0])
axes[0].invert_yaxis()
axes[0].set_xlim(xlims[0])
axes[0].xaxis.grid(True)
axes[0].spines["top"].set_visible(False)
axes[0].spines["right"].set_visible(False)

# Plotting bars for positive values (Renewable Energy Usage)
bars2 = axes[1].barh(
    categories,
    renewable_energy,
    color=pos_colors,
    edgecolor="white",
    height=0.5,
    xerr=renewable_error,
    capsize=0,
)
axes[1].set_xlabel(xlabels[1])
axes[1].set_title(titles[1])
axes[1].invert_yaxis()
axes[1].set_xlim(xlims[1])
axes[1].xaxis.grid(True)
axes[1].spines["top"].set_visible(False)
axes[1].spines["right"].set_visible(False)

# ===================
# Part 4: Saving Output
# ===================
plt.tight_layout()
plt.savefig("errorbar_21.pdf", bbox_inches="tight")

def get_gridspec_layout_info(fig):
    layout_info = {}
    for ax in fig.axes:
        spec = ax.get_subplotspec()
        if spec is None:
            continue
        gs = spec.get_gridspec()
        nrows, ncols = gs.get_geometry()
        row_start, row_end = spec.rowspan.start, spec.rowspan.stop - 1
        col_start, col_end = spec.colspan.start, spec.colspan.stop - 1
        layout_info[ax] = dict(nrows=nrows, ncols=ncols, row_start=row_start, row_end=row_end, col_start=col_start, col_end=col_end)
    layout_info = list(layout_info.values())
    return layout_info

layout_info = get_gridspec_layout_info(fig=plt.gcf())
with open('D:/Research/2-ChartAgent/metal_upstream/dataset/direct_600/errorbar_21_log_layouts_2cf3f913adb3462f8fea42cd561f5bbe.txt', 'w', encoding='utf-8') as f:
    f.write(str(layout_info))
