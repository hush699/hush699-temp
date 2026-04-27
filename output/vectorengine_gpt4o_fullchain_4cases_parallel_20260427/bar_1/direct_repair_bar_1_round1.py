import matplotlib.pyplot as plt
import numpy as np

# Data
categories = ['Notre-Dame de Paris', 'Demi-Gods and Semi-Devils', 'The Count of Monte Cristo', 'Game of Thrones', 'Attack on Titan']
x_positions = [0, 20, 40]  # Adjusted to match the reference chart's numeric labels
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
ax.set_xticks([0, 20, 40])  # Updated x-axis ticks
ax.set_xticklabels([0, 20, 40])  # Updated x-axis tick labels to numeric values
ax.legend(title="Books", loc="upper right", fontsize=10)

# Grid
ax.grid(True, linestyle='--', alpha=0.7)

# Show plot
plt.tight_layout()
plt.show()
