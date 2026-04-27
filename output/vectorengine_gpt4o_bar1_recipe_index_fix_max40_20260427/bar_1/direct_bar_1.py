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
bar_width = 1.5
bar_spacing = 2

# Colors
colors = ['#4F5D75', '#5E81AC', '#D8DEE9', '#88C0D0', '#4C566A']

# Plotting
fig, ax = plt.subplots(figsize=(8, 6))

for i, category in enumerate(categories):
    offsets = np.array(x_positions) + i * bar_width
    ax.bar(offsets, data[category], width=bar_width, label=category, color=colors[i])

# Adjusting x-axis positions
ax.set_xticks([np.mean(x_positions) + i * bar_width for i in range(len(categories))])
ax.set_xticklabels(["10", "30", "50"])

# Legend
ax.legend(loc="upper right")

# Labels and title
ax.set_xlabel("Scores")
ax.set_ylabel("Scores")

plt.show()
