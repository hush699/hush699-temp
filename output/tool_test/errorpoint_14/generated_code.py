# -*- coding: utf-8 -*-
import matplotlib.pyplot as plt
import numpy as np

# Data setup
categories = ['Artificial Intelligence', 'Cybersecurity', 'Blockchain', 
              'Quantum Computing', 'Cloud Computing', 'Internet of Things']
x_positions = np.arange(len(categories))

# Data for Unique Speaker Count Mean (Blue Triangles)
speaker_means = [50, 45, 40, 38, 48, 42]
speaker_errors = [5.5, 4, 3, 4.5, 4, 3.5] # Approximated visual error bars

# Data for Unique Shouter Count Mean (Green Stars)
shouter_means = [20, 18, 15, 17, 22, 19]
shouter_errors = [2, 2.5, 2, 2.5, 2.5, 3] # Approximated visual error bars

# Calculate average unique shouter count for the horizontal line
avg_shouter_count = np.mean(shouter_means)

# Create the plot
fig, ax = plt.subplots(figsize=(12, 8))

# Plot Unique Speaker Count Mean (Blue)
ax.errorbar(x_positions, speaker_means, yerr=speaker_errors, 
            fmt='^', color='darkblue', ecolor='darkblue', 
            capsize=6, markersize=10, linewidth=2, elinewidth=2,
            label='Unique speaker count mean')

# Plot Unique Shouter Count Mean (Green)
ax.errorbar(x_positions, shouter_means, yerr=shouter_errors, 
            fmt='*', color='#6B8E23', ecolor='#6B8E23', 
            capsize=6, markersize=12, linewidth=2, elinewidth=2,
            label='Unique shouter count mean')

# Plot Average Unique Shouter Count (Grey Dashed Line)
ax.axhline(y=avg_shouter_count, color='grey', linestyle='--', linewidth=2, 
           label='Average Unique Shouter Count')

# Customize the plot
ax.set_xticks(x_positions)
ax.set_xticklabels(categories, rotation=45, ha='right', fontsize=12)
ax.set_ylabel('Number of Unique Speakers', fontsize=12)
ax.set_title('Average Number of Unique Speakers and Shouters in Different Tech Fields', fontsize=14)
ax.set_ylim(12, 56)
ax.set_yticks([20, 30, 40, 50])
ax.grid(False) # The original image doesn't have a grid

# Handle Legend Order to match image (Grey, Blue, Green)
handles, labels = ax.get_legend_handles_labels()
# Original order based on plotting: Blue (0), Green (1), Grey Line (2 - handled separately usually or last)
# Since axhline doesn't always return a handle in the main list easily depending on version, 
# let's just create custom handles or reorder carefully.
# Actually, axhline with label adds to the legend.
# Let's just reorder the existing handles.
# The order in 'handles' will correspond to plot order: Blue errorbar, Green errorbar, Horizontal line.
# We want: Horizontal line, Blue errorbar, Green errorbar.
if len(handles) >= 3:
    ax.legend([handles[2], handles[0], handles[1]], 
              [labels[2], labels[0], labels[1]], 
              loc='lower right', fontsize=11)
else:
    ax.legend(loc='lower right')

plt.tight_layout()

plt.savefig('D:/Research/2-ChartAgent/metal_upstream/judge_case/judge_only_rand20_qwen35plus/errorpoint_14/tool_trace_qwen35_v3/refined_errorpoint_14_v3.png')
plt.savefig('D:/Research/2-ChartAgent/metal_upstream/judge_case/judge_only_rand20_qwen35plus/errorpoint_14/tool_trace_qwen35_v3/refined_errorpoint_14_v3.pdf')
