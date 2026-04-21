import numpy as np
import matplotlib.pyplot as plt
from scipy.stats import norm

# Generate data
np.random.seed(0)
data_d0 = np.random.normal(60, 5, 1000)
data_d1 = np.random.normal(100, 5, 1000)
data_d2 = np.random.normal(140, 5, 1000)

# Plot histograms and density curves
fig, ax = plt.subplots(figsize=(10, 7))

# Histogram and density for D0
ax.hist(data_d0, bins=30, density=True, alpha=0.5, color='pink', label='D0')
x_d0 = np.linspace(40, 80, 1000)
ax.plot(x_d0, norm.pdf(x_d0, 60, 5), 'r--', label='D0')

# Histogram and density for D1
ax.hist(data_d1, bins=30, density=True, alpha=0.5, color='orange', label='D1')
x_d1 = np.linspace(80, 120, 1000)
ax.plot(x_d1, norm.pdf(x_d1, 100, 5), 'orange', label='D1')

# Histogram and density for D2
ax.hist(data_d2, bins=30, density=True, alpha=0.5, color='lightblue', label='D2')
x_d2 = np.linspace(120, 160, 1000)
ax.plot(x_d2, norm.pdf(x_d2, 140, 5), 'b:', label='D2')

# Add annotations
ax.annotate('40', xy=(70, 0.07), xytext=(70, 0.08),
            arrowprops=dict(arrowstyle='<->', color='black'),
            ha='center', fontsize=10)
ax.annotate('40', xy=(130, 0.07), xytext=(130, 0.08),
            arrowprops=dict(arrowstyle='<->', color='black'),
            ha='center', fontsize=10)
ax.annotate('80', xy=(100, 0.07), xytext=(100, 0.08),
            arrowprops=dict(arrowstyle='<->', color='black'),
            ha='center', fontsize=10)

# Labels and legend
ax.set_xlabel('Execution Duration(clock)', fontsize=12)
ax.set_ylabel('Distribution', fontsize=12)
ax.legend(fontsize=10, loc='upper right')

# Adjust layout and show plot
plt.tight_layout()
plt.show()
