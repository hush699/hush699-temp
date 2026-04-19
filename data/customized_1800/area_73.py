

# ===================
# Part 1: Importing Libraries
# ===================
import matplotlib.pyplot as plt

# ===================
# Part 2: Data Preparation
# ===================
import numpy as np

np.random.seed(0)
year = [2010, 2012, 2014, 2016, 2018, 2020, 2022, 2024]
media_attention = {
    "Healthcare": [1.0, 1.2, 1.5, 1.7, 1.9, 2.1, 2.4, 2.6],
    "Economy": [2.0, 2.1, 2.0, 1.9, 1.7, 1.6, 1.5, 1.4],
    "Education": [1.5, 1.6, 1.7, 1.8, 1.9, 2.0, 2.1, 2.2],
    "Environment": [0.8, 1.0, 1.1, 1.3, 1.5, 1.7, 1.9, 2.1],
    "Foreign Policy": [1.0, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8]
}

# Extracted variables
legend_labels = list(media_attention.keys())
xlabel_value = "Year"
ylabel_value = "Media Attention (Hours per Day)"
title_value = "Political Issue Media Attention Trends Over Time"

# ===================
# Part 3: Plot Configuration and Rendering
# ===================
xlim_values = (2010, 2024)
ylim_values = (0, 12)
legend_loc = "upper left"
legend_reverse = False
legend_frameon = False
legend_ncol = 1
legend_bbox_to_anchor = (1, 1)
title_y_position = 1.05
colors = ["#8EC0E4", "#FFDA79", "#76E394", "#FF8C94", "#BAE1FF"]

fig, ax = plt.subplots(figsize=(10, 7))
ax.stackplot(
    year,
    media_attention.values(),
    labels=legend_labels,
    alpha=0.8,
    colors=colors,
)
ax.legend(
    loc=legend_loc,
    reverse=legend_reverse,
    frameon=legend_frameon,
    ncol=legend_ncol,
    bbox_to_anchor=legend_bbox_to_anchor,
)
ax.set_xlim(*xlim_values)
ax.set_ylim(*ylim_values)
ax.set_title(title_value, y=title_y_position)
ax.set_xlabel(xlabel_value)
ax.set_ylabel(ylabel_value)
ax.tick_params(axis="both", which="both", length=0)

# ===================
# Part 4: Saving Output
# ===================
plt.tight_layout()
plt.savefig("area_73.pdf", bbox_inches="tight")
