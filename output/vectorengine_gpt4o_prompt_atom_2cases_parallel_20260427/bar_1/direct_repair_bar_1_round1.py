import matplotlib.pyplot as plt
import numpy as np

# Data
categories = ["Notre-Dame de Paris", "Demi-Gods and Semi-Devils", "The Count of Monte Cristo", "Game of Thrones", "Attack on Titan"]
x = np.array([0, 20, 40])
data = {
    "Notre-Dame de Paris": [0.6, 0.3, 0.2],
    "Demi-Gods and Semi-Devils": [0.7, 0.4, 0.3],
    "The Count of Monte Cristo": [0.5, 0.2, 0.4],
    "Game of Thrones": [0.4, 0.6, 0.3],
    "Attack on Titan": [0.3, 0.5, 0.2]
}

# Bar width
bar_width = 3
bar_positions = np.arange(len(x)) * 20

# Plot
fig, ax = plt.subplots(figsize=(8, 5.67))  # Adjusted aspect ratio to approximately 1.41
colors = ["#4A90E2", "#6A8FD4", "#E8D9C3", "#5DA5A4", "#2B5C6E"]  # Updated colors for consistency

for i, (label, values) in enumerate(data.items()):
    ax.bar(bar_positions + i * bar_width, values, bar_width, label=label, color=colors[i])

# Labels and legend
ax.set_xlabel("", fontsize=12)
ax.set_ylabel("Scores", fontsize=12)
ax.set_xticks(bar_positions + (len(data) - 1) * bar_width / 2)
ax.set_xticklabels(["", "", ""])
ax.legend(title="", loc="upper right")

plt.show()
