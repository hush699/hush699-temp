import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d import Axes3D

# Data for Phase 1 (Green)
# Approximated from visual inspection of the chart
time_1 = np.array([0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95])
horizontal_1 = np.array([0.2, 0.3, 0.2, 0.4, 0.6, 0.5, 0.7, 0.6, 0.8, 0.7, 0.9])
vertical_1 = np.array([0.05, 0.2, 0.95, 0.75, 0.75, 0.55, 0.2, 0.9, 1.0, 0.55, 0.65])

# Data for Phase 2 (Purple)
# Approximated from visual inspection of the chart
time_2 = np.array([0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0])
horizontal_2 = np.array([0.3, 0.4, 0.5, 0.4, 0.6, 0.5, 0.2, 0.3, 0.4, 0.05])
vertical_2 = np.array([0.2, 0.3, 0.5, 0.6, 0.4, 0.9, 1.4, 1.25, 1.3, 1.15])

# Create the figure
fig = plt.figure(figsize=(12, 10))
ax = fig.add_subplot(111, projection='3d')

# Plot Phase 1
ax.plot(time_1, horizontal_1, vertical_1, color='#2ecc71', linestyle='--', marker='o', markersize=8, alpha=0.7, label='Phase 1')
ax.scatter(time_1, horizontal_1, vertical_1, color='#2ecc71', alpha=0.7, s=50)

# Plot Phase 2
ax.plot(time_2, horizontal_2, vertical_2, color='#8e44ad', linestyle='--', marker='o', markersize=8, alpha=0.7, label='Phase 2')
ax.scatter(time_2, horizontal_2, vertical_2, color='#8e44ad', alpha=0.7, s=50)

# Set labels
ax.set_xlabel('Time (s)', labelpad=10, fontsize=12)
ax.set_ylabel('Horizontal Displacement (m)', labelpad=10, fontsize=12)
ax.set_zlabel('Vertical Displacement (m)', labelpad=10, fontsize=12)

# Set title
ax.set_title('3D Athlete Movement Analysis', fontsize=16, pad=20)

# Set limits to match the chart
ax.set_xlim(0, 1.0)
ax.set_ylim(0, 1.0)
ax.set_zlim(0, 1.4)

# Set ticks
ax.set_xticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
ax.set_yticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
ax.set_zticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4])

# Set grid
ax.grid(True, linestyle='-', linewidth=0.5, color='gray', alpha=0.3)

# Set pane colors to match the light gray/white look
ax.xaxis.set_pane_color((1.0, 1.0, 1.0, 1.0))
ax.yaxis.set_pane_color((1.0, 1.0, 1.0, 1.0))
ax.zaxis.set_pane_color((1.0, 1.0, 1.0, 1.0))

# Set legend
legend = ax.legend(loc='upper right', bbox_to_anchor=(1.1, 1.1), title='Phases', frameon=True, fontsize=12)
legend.get_frame().set_alpha(0.8)

# Adjust view angle to match the source image
# Elev is elevation, Azim is azimuth
ax.view_init(elev=25, azim=-60)

# Tight layout
plt.tight_layout()

# Show plot
plt.show()
