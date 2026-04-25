import matplotlib.pyplot as plt
import numpy as np

# Data
categories = ['Notre-Dame de Paris', 'Demi-Gods and Semi-Devils', 'The Count of Monte Cristo', 'Game of Thrones', 'Attack on Titan']
x = np.array([0, 20, 40])
data = {
    'Notre-Dame de Paris': [0.6, 0.3, 0.2],
    'Demi-Gods and Semi-Devils': [0.7, 0.4, 0.3],
    'The Count of Monte Cristo': [0.5, 0.2, 0.4],
    'Game of Thrones': [0.4, 0.6, 0.3],
    'Attack on Titan': [0.3, 0.5, 0.2]
}

bar_width = 3
bar_spacing = 5
colors = ['#3B4CC0', '#6A8FD4', '#E8D9C3', '#5DA5C8', '#2A5A6E']

# Plot
fig, ax = plt.subplots(figsize=(8, 6))
for i, (label, values) in enumerate(data.items()):
    ax.bar(x + i * bar_width, values, width=bar_width, label=label, color=colors[i])

# Customization
ax.set_xlabel('')
ax.set_ylabel('Scores')
ax.set_xticks(x + (len(data) - 1) * bar_width / 2)
ax.set_xticklabels(['', '', ''])
ax.legend()
ax.grid(axis='y', linestyle='--', alpha=0.7)

plt.tight_layout()
plt.show()
