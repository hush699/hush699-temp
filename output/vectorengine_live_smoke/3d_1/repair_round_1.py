import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D

# Data for Targets (structured humanoid shape)
targets_x = [0.2, 0.4, 0.6, 0.8, 0.6, 0.4, 0.2, 0.3, 0.5, 0.7, 0.5, 0.3, 0.4]
targets_y = [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.1, 1.1, 1.1, 0.9, 0.9, 0.7]
targets_z = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 0.8, 0.8, 0.8, 0.6, 0.6, 0.4]

# Data for Predictions (structured humanoid shape)
predictions_x = [0.8, 0.6, 0.4, 0.2, 0.4, 0.6, 0.8, 0.7, 0.5, 0.3, 0.5, 0.7, 0.6]
predictions_y = [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.1, 1.1, 1.1, 0.9, 0.9, 0.7]
predictions_z = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 0.8, 0.8, 0.8, 0.6, 0.6, 0.4]

fig = plt.figure(figsize=(8, 8))
ax = fig.add_subplot(111, projection='3d')

# Plot Targets (structured humanoid shape)
ax.plot(targets_x[:7], targets_y[:7], targets_z[:7], color='orange', marker='o', label='Targets - Skeleton 1')
ax.plot(targets_x[7:], targets_y[7:], targets_z[7:], color='orange', marker='o', label='Targets - Skeleton 2')

# Plot Predictions (structured humanoid shape)
ax.plot(predictions_x[:7], predictions_y[:7], predictions_z[:7], color='blue', marker='o', label='Predictions - Skeleton 1')
ax.plot(predictions_x[7:], predictions_y[7:], predictions_z[7:], color='blue', marker='o', label='Predictions - Skeleton 2')

# Adjust axis ranges to match reference chart
ax.set_xlim(0.0, 1.0)
ax.set_ylim(0.0, 1.4)
ax.set_zlim(0.0, 1.4)

# Labels and legend
ax.set_xlabel('X')
ax.set_ylabel('Y')
ax.set_zlabel('Z')
ax.legend()

plt.show()
