import matplotlib.pyplot as plt
import numpy as np

# Data
categories = ['Notre-Dame de Paris', 'Demi-Gods and Semi-Devils', 'The Count of Monte Cristo', 'Game of Thrones', 'Attack on Titan']
data = {
    'Notre-Dame de Paris': [0.6, 0.2, 0.1],
    'Demi-Gods and Semi-Devils': [0.7, 0.3, 0.2],
    'The Count of Monte Cristo': [0.4, 0.1, 0.3],
    'Game of Thrones': [0.3, 0.4, 0.2],
    'Attack on Titan': [0.2, 0.3, 0.1]
}

# Bar width
bar_width = 10

# X-axis positions
x_positions = [0, 20, 40, 60]

# Reference colors
reference_colors = {
    'Notre-Dame de Paris': 'blue',
    'Demi-Gods and Semi-Devils': 'lightblue',
    'The Count of Monte Cristo': 'beige',
    'Game of Thrones': 'teal',
    'Attack on Titan': 'darkblue'
}

# Plotting
fig, ax = plt.subplots(figsize=(8, 6))

for i, category in enumerate(categories):
    ax.bar(x_positions, data[category], width=bar_width, label=category, color=reference_colors[category], alpha=0.8, bottom=np.sum([data[c] for c in categories[:i]], axis=0) if i > 0 else None)

# Labels and legend
ax.set_xlabel('Categories', fontsize=12)
ax.set_ylabel('Scores', fontsize=12)
ax.set_xticks(x_positions)
ax.set_xticklabels(['0', '20', '40', '60'])
ax.legend(title="Legend", loc="upper right")

# Grid
ax.grid(True, linestyle='--', alpha=0.4)

# Show plot
plt.tight_layout()
plt.show()
