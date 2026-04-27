import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from matplotlib.colors import Normalize
from matplotlib.cm import ScalarMappable

# Generate data for the density plots
np.random.seed(42)
x = np.linspace(8, 15, 500)
iterations = np.arange(0, 26, 5)
colors = plt.cm.coolwarm(np.linspace(0, 1, len(iterations)))

# Create the figure and axis
fig, ax = plt.subplots(figsize=(10, 4))

# Plot the density curves
for i, iteration in enumerate(iterations):
    mean = 10 + i * 0.5
    std_dev = 0.5 + i * 0.1
    y = (1 / (std_dev * np.sqrt(2 * np.pi))) * np.exp(-0.5 * ((x - mean) / std_dev) ** 2)
    ax.fill_between(x, y, color=colors[i], alpha=0.6, label=f"Iteration {iteration}")

# Add colorbar
norm = Normalize(vmin=iterations[0], vmax=iterations[-1])
sm = ScalarMappable(cmap="coolwarm", norm=norm)
sm.set_array([])
cbar = plt.colorbar(sm, ax=ax, pad=0.01)
cbar.set_label("Iteration")

# Customize the plot
ax.set_xlim(8, 15)
ax.set_ylim(0, 0.25)
ax.set_xlabel("X")
ax.set_ylabel("Density")
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)

plt.tight_layout()
plt.show()
