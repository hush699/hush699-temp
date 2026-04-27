import matplotlib.pyplot as plt
import numpy as np

# Data
categories = [0, 20, 40]
width = 3  # Width of each bar

notre_dame = [0.6, 0.2, 0.1]
demi_gods = [0.7, 0.3, 0.2]
monte_cristo = [0.5, 0.1, 0.4]
game_of_thrones = [0.4, 0.6, 0.3]
attack_on_titan = [0.3, 0.4, 0.2]

x = np.array(categories)

# Plot
plt.figure(figsize=(8, 6))

plt.bar(x - 2 * width / 5, notre_dame, width=width / 5, label='Notre-Dame de Paris', color='#3B4CC0')
plt.bar(x - width / 5, demi_gods, width=width / 5, label='Demi-Gods and Semi-Devils', color='#6A8FD4')
plt.bar(x, monte_cristo, width=width / 5, label='The Count of Monte Cristo', color='#E8D9C4')
plt.bar(x + width / 5, game_of_thrones, width=width / 5, label='Game of Thrones', color='#5AA9C9')
plt.bar(x + 2 * width / 5, attack_on_titan, width=width / 5, label='Attack on Titan', color='#2A5A6E')

# Labels and legend
plt.ylabel('Scores')
plt.xticks(categories)
plt.legend()
plt.grid(axis='y', linestyle='--', alpha=0.7)

# Show plot
plt.tight_layout()
plt.show()
