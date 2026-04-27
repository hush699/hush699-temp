import numpy as np
import matplotlib.pyplot as plt

# Generate data for the contours
x = np.linspace(-80, 80, 100)
y = np.linspace(-80, 80, 100)
x, y = np.meshgrid(x, y)

# Define two Gaussian distributions
z1 = np.exp(-((x + 40)**2 + y**2) / (2 * 20**2))
z2 = np.exp(-((x - 40)**2 + y**2) / (2 * 20**2))

# Create the plot
plt.figure(figsize=(8, 8))

# Plot the contours
plt.contourf(x, y, z1, levels=10, cmap='Reds', alpha=0.6)
plt.contourf(x, y, z2, levels=10, cmap='Blues', alpha=0.6)

# Add title and labels
plt.title('T-SNE plot for the output variable Y3', fontsize=12)

# Add legend
plt.legend(['Ground Truth', 'Generated'], loc='upper right', fontsize=10, frameon=True)

# Set axis limits
plt.xlim(-80, 80)
plt.ylim(-80, 80)

# Display the plot
plt.show()
