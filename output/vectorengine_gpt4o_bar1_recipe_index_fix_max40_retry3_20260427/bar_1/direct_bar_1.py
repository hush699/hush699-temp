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
colors = ['#4F5D75', '#6C7A9C', '#D9CBBE', '#5FA8D3', '#2E5A6E']

# Plotting
fig, ax = plt.subplots(figsize=(8, 6))
for i, category in enumerate(categories):
    offsets = np.array(x_positions) + i * bar_width
    ax.bar(offsets, data[category], width=bar_width, label=category, color=colors[i])

# Customizing the plot
ax.set_xlabel('Categories', fontsize=12)
ax.set_ylabel('Scores', fontsize=12)
ax.set_xticks(x_positions)
ax.set_xticklabels(['Group 1', 'Group 2', 'Group 3'])
ax.legend(title='Legend', fontsize=10)
ax.grid(True, linestyle='--', alpha=0.7)

# Display the plot
plt.tight_layout()
plt.show()
