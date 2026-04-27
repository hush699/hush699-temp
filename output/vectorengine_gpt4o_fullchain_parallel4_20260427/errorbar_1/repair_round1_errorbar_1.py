import matplotlib.pyplot as plt
import numpy as np

# Data
methods = [
    "Deep Ens.", "Dropout", "Laplace", "SNGP", "HET-XL", "Baseline",
    "GP", "Shallow Ens.", "DUQ", "Corr. Pred."
]
values = [
    -0.500, -0.394, -0.443, -0.531, -0.539, -0.541, -0.543, -0.552, -0.590, -0.819
]
errors = [
    0.05, 0.04, 0.03, 0.02, 0.02, 0.02, 0.02, 0.02, 0.03, 0.05
]
colors = [
    "#008000", "#008000", "#008000", "#008000", "#008000", "#b3b3b3",
    "#008000", "#008000", "#FFFF00", "#FFFF00"  # Updated to green and yellow
]

# Plot
fig, ax = plt.subplots(figsize=(10, 4))  # Adjusted aspect ratio for a wider layout
x = np.arange(len(methods))

bars = ax.bar(x, values, yerr=errors, capsize=5, color=colors, edgecolor="black")

# Add text labels
for i, (value, bar) in enumerate(zip(values, bars)):
    ax.text(
        bar.get_x() + bar.get_width() / 2, value - 0.05, f"{value:.3f}",
        ha="center", va="top", fontsize=8
    )

# Customization
ax.set_xticks(x)
ax.set_xticklabels(methods, rotation=90, fontsize=10)
ax.set_ylabel("Log Probability ↑", fontsize=10)
ax.set_ylim(-2, 0)
ax.grid(axis="y", linestyle="--", alpha=0.7)

# Legend
legend_labels = ["Distributional", "Deterministic"]
legend_colors = ["#008000", "#FFFF00"]  # Updated to match green and yellow
for color, label in zip(legend_colors, legend_labels):
    ax.bar(0, 0, color=color, label=label)
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=2, fontsize=10)  # Moved legend below plot

plt.tight_layout()
plt.show()
