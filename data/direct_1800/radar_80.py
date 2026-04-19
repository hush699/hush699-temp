
# ===================
# Part 1: Importing Libraries
# ===================
import matplotlib.pyplot as plt
from math import pi

# ===================
# Part 2: Data Preparation
# ===================
import numpy as np

np.random.seed(0)

# Define the data for the radar chart
categories = [
    "Creativity",
    "Craftsmanship",
    "Innovation",
    "Color Theory",
    "Form & Technique",
    "Originality",
    "Audience Impact",
    "Market Value",
]
values_a = [7, 8, 6, 7, 8, 8, 7, 6]  # Values for Classical Art
values_b = [8, 6, 9, 7, 6, 7, 8, 7]  # Values for Modern Art
values_c = [6, 7, 8, 9, 7, 6, 8, 8]  # Values for Digital Art
suptitle = "Art and Design Comparison"
yticks = [1, 3, 5, 7, 9]
ytickslabel = ["1", "3", "5", "7", "9"]
labels = ["Classical Art", "Modern Art", "Digital Art"]

# ===================
# Part 3: Plot Configuration and Rendering
# ===================
# Initialize figure
fig, axs = plt.subplots(1, 3, figsize=(18, 6), subplot_kw=dict(polar=True))
plt.suptitle(suptitle, fontsize=19)

# Number of variables and angle calculation
N = len(categories)
angles = [n / float(N) * 2 * pi for n in range(N)]
angles += angles[:1]


# Function to create radar chart
def create_radar_chart(ax, angles, values, color, brand_name, linestyle, marker):
    values += values[:1]
    ax.plot(angles, values, linewidth=2, linestyle=linestyle, label=brand_name, color=color)
    ax.fill(angles, values, color=color, alpha=0.25)

    # Add data point markers
    ax.scatter(angles[:-1], values[:-1], color=color, s=50, zorder=5, marker=marker)

    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(categories, color="navy")
    ax.tick_params(pad=15)  # Adjust the distance of the label from the axis
    ax.set_rlabel_position(30)
    ax.set_yticks(yticks)
    ax.set_yticklabels(ytickslabel, color="darkblue")
    ax.set_ylim(0, 10)


# Create radar charts for each art form
create_radar_chart(axs[0], angles, values_a, "#ff6347", labels[0], 'solid', 'o')  # Tomato color for Classical Art
create_radar_chart(axs[1], angles, values_b, "#4682b4", labels[1], 'dashed', 's')  # SteelBlue color for Modern Art
create_radar_chart(axs[2], angles, values_c, "#32cd32", labels[2], 'dotted', '^')  # LimeGreen color for Digital Art

# Set a common legend
fig.legend(loc="lower center", bbox_to_anchor=(0.5, 0), ncol=3)

# ===================
# Part 4: Saving Output
# ===================
# Adjust layout and save the figure
plt.tight_layout(
    rect=[0, 0.1, 1, 0.95]
)  # Adjust the padding to make room for the suptitle
plt.savefig("radar_80.pdf", bbox_inches="tight")
