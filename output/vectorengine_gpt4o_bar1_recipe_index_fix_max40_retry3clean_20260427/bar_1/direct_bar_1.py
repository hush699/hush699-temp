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
colors = ['#4F5D75', '#A8DADC', '#F4A261', '#457B9D', '#1D3557']

# Plotting
fig, ax = plt.subplots(figsize=(8, 6))

for i, category in enumerate(categories):
    values = data[category]
    positions = [x + i * bar_width for x in x_positions]
    ax.bar(positions, values, width=bar_width, label=category, color=colors[i])

# Adjusting x-axis positions
x_ticks = [x + (bar_width * len(categories)) / 2 - bar_width / 2 for x in x_positions]
ax.set_xticks(x_ticks)
ax.set_xticklabels(['Group 1', 'Group 2', 'Group 3'])

# Labels and title
ax.set_ylabel('Scores')
ax.set_xlabel('Groups')
ax.legend(title='Categories')

# Grid
ax.grid(axis='y', linestyle='--', alpha=0.7)

# Display
plt.tight_layout()
plt.show()
