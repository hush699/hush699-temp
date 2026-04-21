import matplotlib.pyplot as plt
import numpy as np

# Data
products = ['iPhone 13', 'Samsung S21', 'Google Pixel 6', 'OnePlus 9']
truthful_recall = [46.3, 57.9, 53.8, 19.4]
misleading_recall = [30.1, 34.0, 43.7, 20.0]
truthful_error = [5, 4, 6, 3]
misleading_error = [4, 5, 5, 2]

x = np.arange(len(products))  # the label locations
width = 0.35  # the width of the bars

fig, ax1 = plt.subplots(figsize=(10, 6))

# Plot bars for truthful recall
bars1 = ax1.bar(x - width/2, truthful_recall, width, yerr=truthful_error, label='Truthful Recall', color='#4C9A9A', capsize=5)

# Create a second y-axis for misleading recall
ax2 = ax1.twinx()

# Plot bars for misleading recall
bars2 = ax2.bar(x + width/2, misleading_recall, width, yerr=misleading_error, label='Misleading Recall', color='#F28E2B', capsize=5)

# Titles and labels
ax1.set_title('Comparison of Recall Rates Across Products', fontsize=14)
ax1.set_ylabel('Truthful Recall', color='#4C9A9A', fontsize=12)
ax2.set_ylabel('Misleading Recall', color='#F28E2B', fontsize=12)
ax1.set_xticks(x)
ax1.set_xticklabels(products)

# Add percentages as annotations
for bar, value in zip(bars1, truthful_recall):
    ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1, f'{value}%', ha='center', va='bottom', fontsize=10)

for bar, value in zip(bars2, misleading_recall):
    ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1, f'{value}%', ha='center', va='bottom', fontsize=10)

# Legends
ax1.legend(loc='upper left', fontsize=10, frameon=False)
ax2.legend(loc='upper right', fontsize=10, frameon=False)

# Gridlines
ax1.grid(True, linestyle='--', alpha=0.6)

# Adjust layout
plt.tight_layout()
plt.show()
