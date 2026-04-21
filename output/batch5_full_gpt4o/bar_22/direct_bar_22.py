import matplotlib.pyplot as plt
import numpy as np

# Data for the charts
brightness = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5]
ours_brightness = [-10, -15, -12, -18, -20, -25, -22, -18, -20, -15, -28]
saliency_brightness = [-12, -25, -15, -20, -18, -22, -20, -15, -18, -12, -30]

scale = [0.75, 0.8, 0.85, 0.9, 0.95, 1.0, 1.05, 1.1, 1.15, 1.2, 1.25]
ours_scale = [-10, -15, -20, -25, -30, -40, -35, -20, -15, -10, -25]
saliency_scale = [-15, -20, -25, -30, -35, -45, -30, -15, -10, -5, -20]

rotation = [-150, -120, -90, -60, -30, 0, 30, 60, 90, 120, 150]
ours_rotation = [10, 15, 20, 25, 30, 35, 30, 20, 15, 25, 10]
saliency_rotation = [5, 10, 15, 20, 25, 30, 25, 15, 10, 20, 5]

# Create the figure and subplots
fig, axes = plt.subplots(3, 1, figsize=(6, 12), sharex=False)

# Brightness subplot
axes[0].bar(brightness, ours_brightness, width=0.04, color='blue', label='Ours')
axes[0].bar(brightness, saliency_brightness, width=0.04, color='lightblue', label='Saliency-based Sampling', alpha=0.7)
axes[0].set_ylabel('Rate of Gain Change[%]')
axes[0].set_xlabel('Brightness')
axes[0].grid(True, linestyle='--', alpha=0.7)
axes[0].legend(loc='upper left')

# Scale subplot
axes[1].bar(scale, ours_scale, width=0.04, color='blue', label='Ours')
axes[1].bar(scale, saliency_scale, width=0.04, color='lightblue', label='Saliency-based Sampling', alpha=0.7)
axes[1].set_ylabel('Rate of Gain Change[%]')
axes[1].set_xlabel('Scale')
axes[1].grid(True, linestyle='--', alpha=0.7)

# Rotation subplot
axes[2].bar(rotation, ours_rotation, width=10, color='blue', label='Ours')
axes[2].bar(rotation, saliency_rotation, width=10, color='lightblue', label='Saliency-based Sampling', alpha=0.7)
axes[2].set_ylabel('Rate of Gain Change[%]')
axes[2].set_xlabel('Rotation Angle [°]')
axes[2].grid(True, linestyle='--', alpha=0.7)

# Adjust layout
plt.tight_layout()
plt.show()
