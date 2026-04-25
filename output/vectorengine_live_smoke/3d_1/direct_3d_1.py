import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D

# Data for the "Targets" skeleton
targets_x = [0.6, 0.8, 0.8, 0.6, 0.4, 0.4, 0.6, 0.6, 0.5, 0.7, 0.6, 0.6]
targets_y = [0.4, 0.4, 0.6, 0.6, 0.6, 0.4, 0.4, 0.8, 0.7, 0.7, 0.6, 0.4]
targets_z = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.4, 0.8, 1.2, 1.2, 0.8, 0.4]

# Data for the "Predictions" skeleton
predictions_x = [1.0, 0.8, 0.8, 1.0, 1.2, 1.2, 1.0, 1.0, 0.9, 1.1, 1.0, 1.0]
predictions_y = [0.6, 0.6, 0.8, 0.8, 0.8, 0.6, 0.6, 1.0, 0.9, 0.9, 0.8, 0.6]
predictions_z = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.4, 0.8, 1.2, 1.2, 0.8, 0.4]

fig = plt.figure(figsize=(8, 8))
ax = fig.add_subplot(111, projection='3d')

# Plot "Targets" skeleton
ax.plot(targets_x, targets_y, targets_z, color='orange', marker='o', label='Targets')

# Plot "Predictions" skeleton
ax.plot(predictions_x, predictions_y, predictions_z, color='blue', marker='o', label='Predictions')

# Set labels
ax.set_xlabel('X')
ax.set_ylabel('Y')
ax.set_zlabel('Z')

# Add legend
ax.legend()

# Show the plot
plt.show()
