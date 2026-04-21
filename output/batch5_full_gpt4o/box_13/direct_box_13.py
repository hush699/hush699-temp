import matplotlib.pyplot as plt

# Data for the boxplot
categories = ['SQL-Only', 'PoT', 'IC-LP', 'DAIL', 'IC-LP+PoT']
data = [
    [0.78, 0.80, 0.82, 0.83, 0.84, 0.85],  # SQL-Only
    [0.83, 0.85, 0.86, 0.87, 0.88, 0.90],  # PoT
    [0.80, 0.82, 0.83, 0.84, 0.85, 0.86],  # IC-LP
    [0.81, 0.83, 0.84, 0.85, 0.86, 0.87],  # DAIL
    [0.82, 0.84, 0.85, 0.86, 0.87, 0.89]   # IC-LP+PoT
]

# Create the boxplot
plt.figure(figsize=(8, 6))
plt.boxplot(data, patch_artist=True, boxprops=dict(facecolor='#4C837A', color='black'))

# Customize the plot
plt.xticks(range(1, len(categories) + 1), categories, rotation=45)
plt.ylabel('Execution Accuracy')
plt.ylim(0.75, 0.90)

# Display the plot
plt.tight_layout()
plt.show()
