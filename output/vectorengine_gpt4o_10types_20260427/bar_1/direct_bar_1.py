import matplotlib.pyplot as plt
import numpy as np

# Data
categories = ['Notre-Dame de Paris', 'Demi-Gods and Semi-Devils', 'The Count of Monte Cristo', 'Game of Thrones', 'Attack on Titan']
x = np.array([0, 20, 40])
data = [
    [0.6, 0.3, 0.2],  # Notre-Dame de Paris
    [0.7, 0.4, 0.3],  # Demi-Gods and Semi-Devils
    [0.5, 0.2, 0.4],  # The Count of Monte Cristo
    [0.4, 0.6, 0.3],  # Game of Thrones
    [0.3, 0.5, 0.2],  # Attack on Titan
]

# Bar width
bar_width = 3

# Colors
colors = ['#3B4CC0', '#6A8FD4', '#E8D9C3', '#5DA5A4', '#2F5A6E']

# Plot
fig, ax = plt.subplots(figsize=(8, 6))
for i, (category, color) in enumerate(zip(categories, colors)):
    ax.bar(x + i * bar_width, data[i], width=bar_width, label=category, color=color)

# Customization
ax.set_xlabel('')
ax.set_ylabel('Scores')
ax.set_xticks(x + (len(categories) - 1) * bar_width / 2)
ax.set_xticklabels(['', '', ''])
ax.legend(title='', loc='upper right')

plt.tight_layout()
plt.show()
