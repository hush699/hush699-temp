import matplotlib.pyplot as plt
import numpy as np

# Data for the histogram
bins = np.linspace(0, 1, 21)
data = {
    'XSUM': np.random.normal(0.2, 0.1, 100),
    'CNN/DailyMail': np.random.normal(0.3, 0.1, 100),
    'NarrativeQA': np.random.normal(0.4, 0.1, 100),
    'NaturalQuestions - Closed-book': np.random.normal(0.5, 0.1, 100),
    'NaturalQuestions - Open-book': np.random.normal(0.6, 0.1, 100),
    'QuAC': np.random.normal(0.7, 0.1, 100),
}

# Colors for each dataset
colors = ["lightblue", "lightgreen", "pink", "purple", "yellow", "cyan"]

# Plot the histogram
plt.figure(figsize=(10, 8))
for i, (label, values) in enumerate(data.items()):
    plt.hist(values, bins=bins, label=label, color=colors[i], alpha=0.7, histtype='stepfilled', stacked=True)

# Add labels, legend, and grid
plt.xlabel("Test Winning Distance")
plt.ylabel("Number of Pairs")
plt.legend(loc="upper right")
plt.grid(axis='y', linestyle='--', alpha=0.7)

# Show the plot
plt.tight_layout()
plt.show()
