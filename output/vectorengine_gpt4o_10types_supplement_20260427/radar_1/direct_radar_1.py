import matplotlib.pyplot as plt
import numpy as np

# Data for the radar chart
categories = ['GQA', 'SQA-I', 'TextVQA', 'MM-Vet', 'LLAVA-W', 'MME', 'MMB', 'VQAv2']
values1 = [62.0, 86.8, 78.2, 60.5, 86.4, 75.8, 66.9, 79.9]
values2 = [59.1, 69.1, 59.1, 52.0, 72.9, 63.4, 54.3, 58.5]

# Number of variables
num_vars = len(categories)

# Compute angle for each category
angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
angles += angles[:1]  # Close the circle

# Append the first value to close the circle
values1 += values1[:1]
values2 += values2[:1]

# Initialize the radar chart
fig, ax = plt.subplots(figsize=(6, 6), subplot_kw=dict(polar=True))

# Plot the first dataset
ax.fill(angles, values1, color='blue', alpha=0.25, label='Text(0.7747361451096296, 100.06427876096865, \"SQA-I\")')
ax.plot(angles, values1, color='blue', linewidth=1.5)

# Plot the second dataset
ax.fill(angles, values2, color='red', alpha=0.25, label='Text(0.1, 100.0, \"TextVQA\")')
ax.plot(angles, values2, color='red', linewidth=1.5)

# Add labels for each category
ax.set_yticks([])  # Remove radial grid labels
ax.set_xticks(angles[:-1])
ax.set_xticklabels(categories)

# Add data point labels
for i, (angle, value) in enumerate(zip(angles[:-1], values1[:-1])):
    ax.text(angle, value + 2, f'{value:.1f}', ha='center', va='center', fontsize=8)
for i, (angle, value) in enumerate(zip(angles[:-1], values2[:-1])):
    ax.text(angle, value + 2, f'{value:.1f}', ha='center', va='center', fontsize=8)

# Add legend
ax.legend(loc='lower center', bbox_to_anchor=(0.5, -0.1), fontsize=8)

# Display the chart
plt.show()
