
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
import eval_configs.global_config as global_config
global_config.reset_texts()
from matplotlib.backends.backend_pdf import RendererPdf

drawed_texts = []

def log_function(func):
    def wrapper(*args, **kwargs):
        global drawed_texts

        object = args[0]
        x = args[2]
        y = args[3]
        x_rel = ( x / object.width / 72 ) * 100
        y_rel = ( y / object.height / 72 ) * 100
        s = args[4]

        drawed_texts.append( (x, y, x_rel, y_rel, s) )
        return func(*args, **kwargs)

    return wrapper

RendererPdf.draw_text = log_function(RendererPdf.draw_text)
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

# print("drawed_texts", drawed_texts)
with open('D:/Research/2-ChartAgent/metal_upstream/dataset/direct_600/errorbar_21_log_texts_7b2df091d088435894732bc4f34a1c1e.txt', 'w', encoding='utf-8') as f:
    f.write(str(drawed_texts))
