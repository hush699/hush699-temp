

# ===================
# Part 1: Importing Libraries
# ===================
import matplotlib.pyplot as plt

# ===================
# Part 2: Data Preparation
# ===================
import numpy as np

np.random.seed(0)

# Define the vector field function for philosophical influence
def philosophical_influence_field(X, Y):
    # Simulated influence pattern
    U = np.cos(np.pi * X / 3) * np.sin(np.pi * Y / 4)
    V = -np.sin(np.pi * X / 4) * np.cos(np.pi * Y / 3)
    return U, V

# Create a finer grid of points
x = np.linspace(-5.0, 5.0, 20)
y = np.linspace(-5.0, 5.0, 20)
X, Y = np.meshgrid(x, y)

# Compute the vector field
U, V = philosophical_influence_field(X, Y)
xlabel = "Philosophical Domain (X)"
ylabel = "Philosophical Domain (Y)"
title = "Philosophical Influence Flow Patterns"
colorbar_title = "Influence Magnitude"

# ===================
# Part 3: Plot Configuration and Rendering
# ===================
# Create the plot
fig, ax = plt.subplots(figsize=(8, 6))

# Use a philosophical-themed color scheme
colors = np.sqrt(U**2 + V**2)
quiver = ax.quiver(X, Y, U, V, colors, cmap="coolwarm")

# Add several streamlines to the vector field plot
strm = ax.streamplot(X, Y, U, V, color="darkblue", linewidth=0.5, density=1.2)

# Set labels and title
ax.set_xlabel(xlabel)
ax.set_ylabel(ylabel)
ax.set_title(title)

# Show grid, set grid style
ax.grid(True, linestyle="--", alpha=0.7)

# Adjust the aspect ratio
ax.set_aspect("equal")

# Add color bar to indicate the magnitude of the vectors
cbar = plt.colorbar(quiver, ax=ax)
cbar.set_label(colorbar_title)

# ===================
# Part 4: Saving Output
# ===================
# Adjust layout
plt.tight_layout()

# Display the plot
plt.savefig("quiver_77.pdf", bbox_inches="tight")

