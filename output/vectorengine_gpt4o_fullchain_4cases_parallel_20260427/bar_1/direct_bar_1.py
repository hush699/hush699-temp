import matplotlib.pyplot as plt
import numpy as np

# Data
categories = ['Notre-Dame de Paris', 'Demi-Gods and Semi-Devils', 'The Count of Monte Cristo', 'Game of Thrones', 'Attack on Titan']
x_positions = [10, 30, 50]
data = {
    'Notre-Dame de Paris': [0.6, 0.2, 0.1],
    'Demi-Gods and Semi-Devils': [0.7, 0.3, 0.2],
    'The Count of Monte Cristo': [0.4, 0.1, 0.3],
    'Game of Thrones': [0.3, 0.4, 0.2],
    'Attack on Titan': [0.2, 0.3, 0.1]
}

# Bar width
bar_width = 2

# Plotting
fig, ax = plt.subplots(figsize=(8, 6))

for i, category in enumerate(categories):
    offsets = np.array(x_positions) + i * bar_width
    ax.bar(offsets, data[category], width=bar_width, label=category)

# Labels and legend
ax.set_xlabel('Categories', fontsize=12)
ax.set_ylabel('Scores', fontsize=12)
ax.set_xticks([15, 35, 55])
ax.set_xticklabels(['Group 1', 'Group 2', 'Group 3'])
ax.legend(title="Books", loc="upper right", fontsize=10)

# Grid
ax.grid(True, linestyle='--', alpha=0.7)

# Show plot
plt.tight_layout()
plt.show()
