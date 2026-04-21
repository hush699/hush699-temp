import matplotlib.pyplot as plt
import numpy as np

# Data for Brightness (Top Plot)
brightness_x = np.array([0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5])
brightness_ours = np.array([-14, -8, -12, -14, -17, -10, -17, -4, -1, -19, -6])
brightness_saliency = np.array([-13, -30, -11, -11, -11, -2, -9, -19, -17, -9, -28])

# Data for Scale (Middle Plot)
scale_x = np.array([0.75, 0.8, 0.85, 0.9, 0.95, 1.0, 1.05, 1.1, 1.15, 1.2, 1.25])
scale_ours = np.array([-18, -15, 5, -45, -44, -49, 0, -2, 2, 9, -1])
scale_saliency = np.array([-10, -10, -38, -42, -31, -28, -15, -24, 9, -44, -38])

# Data for Rotation Angle (Bottom Plot)
rotation_x = np.array([-150, -120, -90, -60, -30, 0, 30, 60, 90, 120, 150])
rotation_ours = np.array([8, 27, -13, 18, -11, 37, 11, 5, -4, 26, 7])
rotation_saliency = np.array([-10, 19, -4, 8, -5, -10, -13, 19, -11, -8, 2])

# Colors
color_ours = '#5555FF'  # Medium blue-purple
color_saliency = '#AAAAFF'  # Light lavender

# Setup Figure
fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(10, 14))
fig.subplots_adjust(hspace=0.1, top=0.92)

# Bar width
bar_width = 0.035  # Adjusted for x-axis scale
bar_width_rot = 12 # Adjusted for rotation scale

# --- Top Plot: Brightness ---
# Shift bars slightly
x1 = brightness_x - bar_width/2
x2 = brightness_x + bar_width/2

ax1.bar(x1, brightness_ours, width=bar_width, color=color_ours, label='Ours')
ax1.bar(x2, brightness_saliency, width=bar_width, color=color_saliency, label='Saliency-based Sampling')

ax1.set_ylabel('Rate of Gain Change[%]', fontsize=12)
ax1.set_xticks(brightness_x)
ax1.set_xticklabels([f'{x}' for x in brightness_x])
ax1.set_ylim(-30, 2)
ax1.grid(True, axis='both', linestyle='-', linewidth=0.8, color='gray', alpha=0.6)
ax1.set_axisbelow(True)

# --- Middle Plot: Scale ---
bar_width_scale = 0.025
x1_s = scale_x - bar_width_scale/2
x2_s = scale_x + bar_width_scale/2

ax2.bar(x1_s, scale_ours, width=bar_width_scale, color=color_ours)
ax2.bar(x2_s, scale_saliency, width=bar_width_scale, color=color_saliency)

ax2.set_ylabel('Rate of Gain Change[%]', fontsize=12)
ax2.set_xticks(scale_x)
ax2.set_xticklabels([f'{x}' for x in scale_x])
ax2.set_ylim(-50, 10)
ax2.grid(True, axis='both', linestyle='-', linewidth=0.8, color='gray', alpha=0.6)
ax2.set_axisbelow(True)

# --- Bottom Plot: Rotation ---
bar_width_rot = 10
x1_r = rotation_x - bar_width_rot/2
x2_r = rotation_x + bar_width_rot/2

ax3.bar(x1_r, rotation_ours, width=bar_width_rot, color=color_ours)
ax3.bar(x2_r, rotation_saliency, width=bar_width_rot, color=color_saliency)

ax3.set_ylabel('Rate of Gain Change[%]', fontsize=12)
ax3.set_xlabel('Rotation Angle [°]', fontsize=12)
ax3.set_xticks(rotation_x)
ax3.set_xticklabels([f'{x}' for x in rotation_x])
ax3.set_ylim(-20, 40)
ax3.grid(True, axis='both', linestyle='-', linewidth=0.8, color='gray', alpha=0.6)
ax3.set_axisbelow(True)

# Legend
handles1, labels1 = ax1.get_legend_handles_labels()
fig.legend(handles1, labels1, loc='upper center', bbox_to_anchor=(0.5, 0.98), ncol=2, fontsize=14, frameon=False)

plt.show()
