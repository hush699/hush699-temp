import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import norm

# Set random seed for reproducibility
np.random.seed(42)

# Parameters for the three distributions
# D0: Mean 60
# D1: Mean 100
# D2: Mean 140
# Standard deviation approx 5
mu0, sigma0 = 60, 5
mu1, sigma1 = 100, 5
mu2, sigma2 = 140, 5

# Generate synthetic data
n_samples = 5000
data0 = np.random.normal(mu0, sigma0, n_samples)
data1 = np.random.normal(mu1, sigma1, n_samples)
data2 = np.random.normal(mu2, sigma2, n_samples)

# Create the plot
fig, ax = plt.subplots(figsize=(10, 7))

# Define bin edges centered to capture peaks nicely
# Using offset to align bins such that means fall in the center of a bin
bins = np.arange(32.5, 167.5, 5)

# Plot Histograms
# D0: Red dashed line, Pink bars
ax.hist(data0, bins=bins, density=True, alpha=0.25, color='red', edgecolor='none', label='_nolegend_')
# D1: Orange solid line, Light Orange bars
ax.hist(data1, bins=bins, density=True, alpha=0.25, color='orange', edgecolor='none', label='_nolegend_')
# D2: Blue dotted line, Light Blue bars
ax.hist(data2, bins=bins, density=True, alpha=0.25, color='blue', edgecolor='none', label='_nolegend_')

# Plot PDF curves (KDE lines)
x = np.linspace(30, 170, 1000)
# D0 Line: Red, Dashed
ax.plot(x, norm.pdf(x, mu0, sigma0), 'r--', linewidth=2.5, label='D0')
# D1 Line: Orange, Solid
ax.plot(x, norm.pdf(x, mu1, sigma1), color='orange', linewidth=2.5, label='D1')
# D2 Line: Blue, Dotted
ax.plot(x, norm.pdf(x, mu2, sigma2), 'b:', linewidth=2.5, label='D2')

# Annotations
arrow_props = dict(arrowstyle='<->', color='black', lw=1.5)

# Top Arrow: D0 to D2 (60 to 140), Label 80
y_top = 0.085
ax.annotate('', xy=(140, y_top), xytext=(60, y_top), arrowprops=arrow_props)
ax.text(100, y_top + 0.002, '80', ha='center', va='bottom', fontsize=12, color='black')

# Middle Left Arrow: D0 to D1 (60 to 100), Label 40
y_mid1 = 0.06
ax.annotate('', xy=(100, y_mid1), xytext=(60, y_mid1), arrowprops=arrow_props)
ax.text(80, y_mid1 + 0.002, '40', ha='center', va='bottom', fontsize=12, color='black')

# Middle Right Arrow: D1 to D2 (100 to 140), Label 40
y_mid2 = 0.05
ax.annotate('', xy=(140, y_mid2), xytext=(100, y_mid2), arrowprops=arrow_props)
ax.text(120, y_mid2 + 0.002, '40', ha='center', va='bottom', fontsize=12, color='black')

# Axis Configuration
ax.set_xlim(35, 165)
ax.set_ylim(0, 0.10)

# Ticks
ax.set_xticks([40, 60, 80, 100, 120, 140, 160])
ax.set_yticks([0.00, 0.03, 0.06, 0.09])
ax.tick_params(axis='both', which='major', labelsize=10, direction='out', length=5)

# Labels
ax.set_xlabel('Execution Duration(clock)', fontsize=12)
ax.set_ylabel('Distribution', fontsize=12)

# Legend
legend = ax.legend(loc='upper right', bbox_to_anchor=(0.98, 0.98), ncol=3, frameon=True, fontsize=10)
legend.get_frame().set_edgecolor('black')
legend.get_frame().set_linewidth(0.5)

# Spines (Box around plot)
for spine in ax.spines.values():
    spine.set_visible(True)
    spine.set_color('black')
    spine.set_linewidth(1)

plt.tight_layout()
plt.show()
