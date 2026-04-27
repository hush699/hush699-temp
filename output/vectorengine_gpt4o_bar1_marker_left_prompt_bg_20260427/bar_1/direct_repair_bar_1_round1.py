import matplotlib.pyplot as plt
import numpy as np

# Data
categories = ['Notre-Dame de Paris', 'Demi-Gods and Semi-Devils', 'The Count of Monte Cristo', 'Game of Thrones', 'Attack on Titan']
x_positions = [10, 30, 50]
data = {
    'Notre-Dame de Paris': [0.6, 0.3, 0.2],
    'Demi-Gods and Semi-Devils': [0.7, 0.4, 0.3],
    'The Count of Monte Cristo': [0.5, 0.2, 0.4],
    'Game of Thrones': [0.4, 0.6, 0.3],
    'Attack on Titan': [0.3, 0.5, 0.2]
}

# Bar width
bar_width = 2

# Colors
colors = ['#495C80', '#6D8ABB', '#EADCD1', '#5899B8', '#2B5A75']

# Plotting
fig, ax = plt.subplots(figsize=(8, 6))
for i, category in enumerate(categories):
    values = data[category]
    positions = [x + i * bar_width for x in x_positions]
    ax.bar(positions, values, width=bar_width, label=category, color=colors[i])

# Adjusting x-axis positions
x_ticks = [x + (bar_width * len(categories)) / 2 - bar_width / 2 for x in x_positions]
ax.set_xticks(x_ticks)
ax.set_xticklabels(['10', '30', '50'])

# Labels and title
ax.set_ylabel('Scores')
ax.set_xlabel('')
ax.legend(title='', loc='upper right')
ax.grid(axis='y', linestyle='--', alpha=0.7)

# Set x-axis limits to match the reference chart
ax.set_xlim(0, 60)  # Updated x-axis range

# Save
plt.tight_layout()
plt.savefig('direct_repair_bar_1_round1.png')
