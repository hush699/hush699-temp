import matplotlib.pyplot as plt
import numpy as np

# Data
hours = list(range(25))

# Pressure data (approximated from visual inspection)
pressure = [
    1011, 1012.5, 1016.5, 1021, 1027.5, 1029.5, 1028.5, 1030.5, 
    1027, 1025.5, 1022, 1018.5, 1016, 1014, 1008.5, 1001.5, 
    1006, 1001.5, 1007.5, 1000.5, 1003, 1005.5, 1007, 1009.5, 1012.5
]

# Wind Speed data (approximated from visual inspection)
wind_speed = [
    8.0, 7.9, 7.8, 7.6, 7.3, 7.0, 6.6, 6.0, 
    5.2, 4.5, 4.0, 3.2, 2.6, 2.6, 2.7, 3.2, 
    4.2, 4.8, 5.5, 6.2, 7.0, 7.5, 8.0, 8.5, 9.2
]

# Create figure and axes
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 10), sharex=True)

# Top Plot: Pressure
ax1.plot(hours, pressure, color='#d62728', marker='o', linewidth=2, label='Pressure')
ax1.fill_between(hours, pressure, color='#d62728', alpha=0.15)
ax1.set_ylabel('Pressure (hPa)', fontsize=12)
ax1.set_ylim(980, 1040)
ax1.set_xlim(0, 24)
ax1.grid(True, linestyle='-', linewidth=0.5, color='gray')
ax1.set_xticks([0, 4, 8, 12, 16, 20, 24])

# Bottom Plot: Wind Speed
ax2.plot(hours, wind_speed, color='#2ca02c', marker='s', linewidth=2, label='Wind Speed')
ax2.fill_between(hours, wind_speed, color='#2ca02c', alpha=0.15)
ax2.set_ylabel('Wind Speed (km/h)', fontsize=12)
ax2.set_xlabel('Time (hours)', fontsize=12)
ax2.set_ylim(0, 12)
ax2.set_xlim(0, 24)
ax2.grid(True, linestyle='-', linewidth=0.5, color='gray')
ax2.set_xticks([0, 4, 8, 12, 16, 20, 24])

# Legend
# Create custom legend handles to match the style
from matplotlib.lines import Line2D
legend_elements = [
    Line2D([0], [0], color='#d62728', marker='o', linewidth=2, label='Pressure'),
    Line2D([0], [0], color='#2ca02c', marker='s', linewidth=2, label='Wind Speed')
]
fig.legend(handles=legend_elements, loc='lower center', ncol=2, bbox_to_anchor=(0.5, -0.02), frameon=False, fontsize=12)

# Adjust layout to prevent overlap with legend
plt.tight_layout(rect=[0, 0.05, 1, 1])

plt.show()
