import matplotlib.pyplot as plt
import numpy as np

# Data
methods = [
    "Deep Ens.", "Dropout", "Laplace", "SNGP", "HET-XL", "Baseline",
    "GP", "Shallow Ens.", "DUQ", "Corr. Pred."
]
values = [-0.5, -0.394, -0.443, -0.531, -0.539, -0.541, -0.543, -0.552, -0.59, -0.819]
errors = [0.05, 0.04, 0.03, 0.02, 0.02, 0.02, 0.02, 0.02, 0.05, 0.1]
colors = [
    "#4CAF50", "#4CAF50", "#4CAF50", "#4CAF50", "#4CAF50", "#B0B0B0",
    "#4CAF50", "#4CAF50", "#FFC107", "#FFC107"
]

# Plot
fig, ax = plt.subplots(figsize=(10, 4))  # Adjust aspect ratio to be wider
x = np.arange(len(methods))

bars = ax.bar(x, values, yerr=errors, capsize=5, color=colors, edgecolor="black")

# Add text labels
for i, (bar, value) in enumerate(zip(bars, values)):
    ax.text(
        bar.get_x() + bar.get_width() / 2, value - 0.05, f"{value:.3f}",
        ha="center", va="top", fontsize=8
    )

# Customization
ax.set_xticks(x)
ax.set_xticklabels(methods, rotation=45, fontsize=9)  # Rotate labels to avoid overlap
ax.set_ylabel("Log Probability ↑", fontsize=10)
ax.set_ylim(-2, 0)
ax.grid(axis="y", linestyle="--", alpha=0.5)  # Reduce grid line opacity

# Legend
legend_labels = ["Distributional", "Deterministic"]
legend_colors = ["#4CAF50", "#FFC107"]
legend_patches = [plt.Line2D([0], [0], color=color, lw=10) for color in legend_colors]
ax.legend(legend_patches, legend_labels, loc="lower center", bbox_to_anchor=(0.5, -0.25), fontsize=9)  # Move legend outside plot area

plt.tight_layout()
plt.show()
