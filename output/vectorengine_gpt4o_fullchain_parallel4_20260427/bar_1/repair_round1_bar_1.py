import matplotlib.pyplot as plt
import numpy as np

# Data
categories = ['Notre-Dame de Paris', 'Demi-Gods and Semi-Devils', 'The Count of Monte Cristo', 'Game of Thrones', 'Attack on Titan']
x_positions = [0, 20, 40]
data = {
    'Notre-Dame de Paris': [0.6, 0.3, 0.2],
    'Demi-Gods and Semi-Devils': [0.7, 0.4, 0.3],
    'The Count of Monte Cristo': [0.5, 0.2, 0.4],
    'Game of Thrones': [0.4, 0.6, 0.3],
    'Attack on Titan': [0.3, 0.5, 0.2]
}

# Colors
colors = {
    'Notre-Dame de Paris': 'darkblue',
    'Demi-Gods and Semi-Devils': 'lightblue',
    'The Count of Monte Cristo': 'beige',
    'Game of Thrones': 'teal',
    'Attack on Titan': 'darkslategray'
}

# Bar width and positions
bar_width = 3
bar_offsets = np.arange(len(categories)) * bar_width

# Plotting
fig, ax = plt.subplots(figsize=(8, 6))
for i, category in enumerate(categories):
    ax.bar(
        np.array(x_positions) + bar_offsets[i],
        data[category],
        width=bar_width,
        label=category,
        color=colors[category]
    )

# Labels, title, and legend
ax.set_xlabel('')
ax.set_ylabel('Scores')
ax.legend(loc='upper right')
plt.show()
