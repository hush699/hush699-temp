import matplotlib.pyplot as plt

# Define the statistics for each boxplot based on visual inspection
# Structure: [whislo (min), q1, med, q3, whishi (max)]
# Data inferred from the chart image
stats_data = [
    {'whislo': 0.775, 'q1': 0.812, 'med': 0.827, 'q3': 0.840, 'whishi': 0.870, 'fliers': []}, # SQL-Only
    {'whislo': 0.783, 'q1': 0.828, 'med': 0.850, 'q3': 0.875, 'whishi': 0.910, 'fliers': []}, # PoT
    {'whislo': 0.788, 'q1': 0.825, 'med': 0.837, 'q3': 0.854, 'whishi': 0.890, 'fliers': []}, # IC-LP
    {'whislo': 0.820, 'q1': 0.849, 'med': 0.857, 'q3': 0.867, 'whishi': 0.892, 'fliers': []}, # DAIL
    {'whislo': 0.801, 'q1': 0.842, 'med': 0.855, 'q3': 0.870, 'whishi': 0.910, 'fliers': []}  # IC-LP+PoT
]

labels = ["SQL-Only", "PoT", "IC-LP", "DAIL", "IC-LP+PoT"]
positions = [1, 2, 3, 4, 5]

fig, ax = plt.subplots(figsize=(8, 6))

# Create the boxplot using pre-calculated statistics (bxp)
# This allows exact reproduction of the box positions without needing raw data
bp = ax.bxp(stats_data, positions=positions, widths=0.6, patch_artist=True)

# Customize colors to match the image
# The boxes are filled with a teal/cadet blue color
box_color = '#5da0a0' 
line_color = 'black'

# Set colors for all boxplot elements
for element in ['boxes', 'whiskers', 'caps', 'medians']:
    for artist in bp[element]:
        artist.set_color(line_color)
        artist.set_linewidth(1.5)

# Set fill color for boxes
for patch in bp['boxes']:
    patch.set_facecolor(box_color)
    patch.set_edgecolor(line_color)

# Set X-axis properties
ax.set_xticks(positions)
ax.set_xticklabels(labels, rotation=45, ha='right', fontsize=12)
ax.set_xlim(0.5, 5.5)

# Set Y-axis properties
ax.set_ylabel("Execution Accuracy", fontsize=12)
ax.set_ylim(0.74, 0.92)
ax.set_yticks([0.750, 0.775, 0.800, 0.825, 0.850, 0.875, 0.900])
ax.set_yticklabels([f"{x:.3f}" for x in [0.750, 0.775, 0.800, 0.825, 0.850, 0.875, 0.900]], fontsize=12)

# Ensure borders are visible and black (matching the image frame)
for spine in ax.spines.values():
    spine.set_visible(True)
    spine.set_color('black')
    spine.set_linewidth(1.0)

plt.tight_layout()
plt.show()
