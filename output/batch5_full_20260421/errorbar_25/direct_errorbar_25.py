import matplotlib.pyplot as plt
import numpy as np

# Data
products = ['iPhone 13', 'Samsung S21', 'Google Pixel 6', 'OnePlus 9']
truthful_recall = [46.3, 57.9, 53.8, 19.4]
misleading_recall = [30.1, 34.0, 43.7, 20.0]

# Estimated Error Bars
truthful_errors = [5.2, 3.1, 4.2, 2.4]
misleading_errors = [6.0, 4.0, 4.5, 3.0]

# Colors
color_teal = '#5DA3A9'
color_orange = '#FF8C60'

# Setup Figure and Axes
fig, ax1 = plt.subplots(figsize=(10, 6))
ax2 = ax1.twinx()

# Bar positions
x = np.arange(len(products))
width = 0.35

# Plot Truthful Recall (Left Axis)
bars1 = ax1.bar(x - width/2, truthful_recall, width, label='Truthful Recall', 
                color=color_teal, edgecolor='black', linewidth=1.2, zorder=2)
ax1.errorbar(x - width/2, truthful_recall, yerr=truthful_errors, fmt='none', 
             ecolor='black', capsize=5, capthick=1.5, linewidth=1.5, zorder=3)

# Plot Misleading Recall (Right Axis)
bars2 = ax2.bar(x + width/2, misleading_recall, width, label='Misleading Recall', 
                color=color_orange, edgecolor='black', linewidth=1.2, zorder=2)
ax2.errorbar(x + width/2, misleading_recall, yerr=misleading_errors, fmt='none', 
             ecolor='black', capsize=5, capthick=1.5, linewidth=1.5, zorder=3)

# Annotations inside bars
for i, (v1, v2) in enumerate(zip(truthful_recall, misleading_recall)):
    # Truthful Recall Text
    ax1.text(i - width/2, v1 / 2, f'{v1}%', ha='center', va='center', 
             rotation=90, fontsize=10, color='black')
    # Misleading Recall Text
    ax2.text(i + width/2, v2 / 2, f'{v2}%', ha='center', va='center', 
             rotation=90, fontsize=10, color='black')

# Axis Limits and Ticks
ax1.set_ylim(0, 70)
ax1.set_yticks(np.arange(0, 71, 10))
ax2.set_ylim(0, 50)
ax2.set_yticks(np.arange(0, 51, 10))

# Axis Labels
ax1.set_ylabel('Truthful Recall', color=color_teal, fontsize=12, fontweight='bold')
ax2.set_ylabel('Misleading Recall', color=color_orange, fontsize=12, fontweight='bold')
ax1.set_xticks(x)
ax1.set_xticklabels(products, fontsize=11)

# Gridlines
ax1.grid(axis='y', linestyle='--', linewidth=0.7, color='gray', alpha=0.7, zorder=0)
ax2.grid(False) # Secondary axis grid handled by primary if aligned, but let's keep it clean

# Legend
# Combine legends from both axes
lines1, labels1 = ax1.get_legend_handles_labels()
lines2, labels2 = ax2.get_legend_handles_labels()
legend = ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper center', 
                    bbox_to_anchor=(0.5, 1.15), ncol=2, frameon=False, fontsize=11)

# Title
plt.title('Comparison of Recall Rates Across Products', fontsize=14, fontweight='bold', pad=20)

# Layout adjustment to prevent clipping
plt.tight_layout()

# Show plot
plt.show()
