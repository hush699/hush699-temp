
# ===================
# Part 1: Importing Libraries
# ===================

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

# ===================
# Part 2: Data Preparation
# ===================
import numpy as np

np.random.seed(42)

# Define the increments and decrements for each step of the waterfall chart in the science research domain
increments = [1000, -300, -200, 500, -150, 300, -100, -250, 450, -350, 400]

# Define the labels for each step
labels = [
    "Initial Grant",
    "Equipment Purchase",
    "Staffing Costs",
    "Additional Funding",
    "Consumables",
    "Phase 1 Results",
    "Travel Expenses",
    "Infrastructure Maintenance",
    "Phase 2 Results",
    "Miscellaneous Costs",
    "Final Adjustments",
]

# Determine starting point and end point
start_value = 1500
end_value = start_value + sum(increments)

# Calculate the bottom of each bar (cumulative)
bottoms = np.hstack(([start_value], np.cumsum(increments)[:-1])) + start_value

# Axes Limits and Labels
ylabel_value = "Financial Value ($)"
title = "Science Research Project Financial Performance Waterfall Chart"

# ===================
# Part 3: Plot Configuration and Rendering
# ===================
# Set the colors based on increment or decrement
colors = ["#1f77b4" if x > 0 else "#ff7f0e" for x in increments]

fig, ax = plt.subplots(figsize=(10, 6))

# Plot bars
bars = ax.bar(labels, increments, bottom=bottoms, color=colors)

# Plot lines connecting the tops of each bar
for i in range(len(increments) - 1):  # Exclude the last increment
    start_top = bottoms[i] + increments[i]
    end_top = bottoms[i + 1] + increments[i + 1]
    ax.plot([i, i + 1], [start_top, end_top], color="k", linestyle="--", linewidth=1.5)

# Annotate bars with value labels
for i, bar in enumerate(bars):
    height = bar.get_height()
    ax.annotate(
        f"${height}",
        xy=(bar.get_x() + bar.get_width() / 2, bar.get_y() + height),
        xytext=(
            0,
            3 if height > 0 else -12,
        ),  # 3 points vertical offset or -12 if negative
        textcoords="offset points",
        ha="center",
        va="bottom",
        fontsize=9,
        fontweight='bold'
    )

# Set the y-axis label and title
ax.set_ylabel(ylabel_value, fontsize=12, fontweight='bold')
ax.set_title(title, fontsize=14, fontweight='bold')

# Format y-axis as currency
formatter = FuncFormatter(lambda y, _: f"${int(y):,}")
ax.yaxis.set_major_formatter(formatter)

# Remove x-axis line and ticks
ax.spines["bottom"].set_visible(False)
ax.xaxis.set_ticks([])

# Set grid
ax.grid(True, axis="y", linestyle="--", linewidth=0.7, alpha=0.7)

# ===================
# Part 4: Saving Output
# ===================
plt.tight_layout()
plt.savefig("HR_93.pdf", bbox_inches="tight")
