
# ===================
# Part 1: Importing Libraries
# ===================
import matplotlib.pyplot as plt

# ===================
# Part 2: Data Preparation
# ===================
import numpy as np

# Major world religions for the outer ring
outer_labels = ["Christianity", "Islam", "Hinduism", "Buddhism"]
outer_sizes = [31, 24, 15, 7]  # Approximate global adherence percentages

# Sects/branches within Christianity for the inner ring
inner_labels = ["Catholicism", "Protestantism", "Orthodoxy", "Anglicanism"]
inner_sizes = [50, 37, 10, 3]  # Approximate distribution within Christianity

# Chart labels
title = "Major World Religions and Christian Sects"
suptitle = "Distribution of Major Religions and Sects within Christianity"
legendlabels = outer_labels

# ===================
# Part 3: Plot Configuration and Rendering
# ===================
fig, ax = plt.subplots(figsize=(8, 8))
# Appropriate religious color palette
outer_colors = ["#d9bf77", "#e79962", "#9c755f", "#4b8d8f"]
inner_colors = ["#f0e4d7", "#e0bb95", "#b8a892", "#8f6c5d"]

# Outer ring
wedges, texts, autotexts = ax.pie(
    outer_sizes,
    labels=outer_labels,
    radius=1.2,
    colors=outer_colors,
    autopct="%1.1f%%",
    pctdistance=0.85,
    startangle=140,
)

# Inner ring
wedges2, texts2, autotexts2 = ax.pie(
    inner_sizes,
    radius=0.8,
    colors=inner_colors,
    autopct="%1.1f%%",
    pctdistance=0.75,
    startangle=140,
)

# Equal aspect ratio ensures that pie chart is drawn as a circle
ax.axis("equal")

# Adding a title and supertitle
plt.title(title, fontsize=16)
plt.suptitle(suptitle, fontsize=12)

# Adding a legend with outer labels
ax.legend(wedges, legendlabels, loc="center left", bbox_to_anchor=(1, 0.5))

# ===================
# Part 4: Saving Output
# ===================
# Show the plot with tight layout to minimize white space
plt.tight_layout()
plt.savefig("pie_24.pdf", bbox_inches="tight")
