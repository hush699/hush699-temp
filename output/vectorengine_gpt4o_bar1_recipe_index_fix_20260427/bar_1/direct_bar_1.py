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

# Bar width and positions
bar_width = 2
bar_offsets = np.arange(len(categories)) * bar_width

# Plotting
fig, ax = plt.subplots(figsize=(8, 6))
for i, category in enumerate(categories):
    ax.bar(
        [x + bar_offsets[i] for x in x_positions],
        data[category],
        width=bar_width,
        label=category
    )

# Labels and legend
ax.set_xlabel('X-axis', fontsize=12)
ax.set_ylabel('Scores', fontsize=12)
ax.set_xticks([x + bar_width for x in x_positions])
ax.set_xticklabels(['10', '30', '50'])
ax.legend(title="Legend", loc="upper right")

plt.tight_layout()
plt.show()
