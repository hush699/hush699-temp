import matplotlib.pyplot as plt
import numpy as np

# Data
methods = ['Deep Ens.', 'Dropout', 'Laplace', 'SNGP', 'HET-XL', 'Baseline', 'GP', 'Shallow Ens.', 'DUQ', 'Corr. Pred.']
log_probabilities = [-0.500, -0.394, -0.443, -0.531, -0.539, -0.541, -0.543, -0.552, -0.590, -0.819]
errors = [0.05, 0.04, 0.03, 0.06, 0.05, 0.04, 0.05, 0.06, 0.07, 0.08]
colors = ['green'] * 8 + ['orange'] * 2
labels = ['Distributional'] * 8 + ['Deterministic'] * 2

# Plot
fig, ax = plt.subplots(figsize=(10, 6))  # Adjusted aspect ratio for wider layout
bar_width = 0.6
x = np.arange(len(methods))

for i in range(len(methods)):
    ax.bar(x[i], log_probabilities[i], yerr=errors[i], color=colors[i], width=bar_width, capsize=3, label=labels[i] if i in [0, 8] else "")

# Add text annotations
for i, (prob, err) in enumerate(zip(log_probabilities, errors)):
    ax.text(x[i], prob - 0.1, f'{prob:.3f}', ha='center', va='top', fontsize=8)

# Customize plot
ax.set_xticks(x)
ax.set_xticklabels(methods, rotation=0, ha='center')  # Set x-axis labels to horizontal
ax.set_ylabel('Log Probability ↑')
ax.set_ylim(-2.0, 0.0)
ax.grid(axis='y', linestyle='--', alpha=0.7)
ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.1), ncol=2, fontsize=8)  # Move legend outside plot area

plt.tight_layout()
plt.show()
