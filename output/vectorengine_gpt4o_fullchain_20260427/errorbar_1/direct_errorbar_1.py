import matplotlib.pyplot as plt
import numpy as np

# Data
methods = ['Deep Ens.', 'Dropout', 'Laplace', 'SNGP', 'HET-XL', 'Baseline', 'GP', 'Shallow Ens.', 'DUQ', 'Corr. Pred.']
log_probabilities = [-0.500, -0.394, -0.443, -0.531, -0.539, -0.541, -0.543, -0.552, -0.590, -0.819]
errors = [0.05, 0.04, 0.03, 0.06, 0.05, 0.04, 0.05, 0.04, 0.07, 0.08]
colors = ['green'] * 8 + ['orange'] * 2

# Bar positions
x = np.arange(len(methods))

# Plot
fig, ax = plt.subplots(figsize=(8, 5))
ax.bar(x, log_probabilities, yerr=errors, color=colors, capsize=5, edgecolor='black', alpha=0.8)

# Add text labels
for i, (prob, err) in enumerate(zip(log_probabilities, errors)):
    ax.text(i, prob - err - 0.05, f'{prob:.3f}', ha='center', va='top', fontsize=8)

# Customize axes
ax.set_xticks(x)
ax.set_xticklabels(methods, rotation=45, ha='right', fontsize=9)
ax.set_ylabel('Log Probability ↑', fontsize=10)
ax.set_ylim(-2.0, 0.0)
ax.grid(axis='y', linestyle='--', alpha=0.7)

# Legend
ax.legend(['Distributional', 'Deterministic'], loc='lower left', fontsize=9, frameon=False)

# Tight layout
plt.tight_layout()
plt.show()
