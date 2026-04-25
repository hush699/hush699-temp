import matplotlib.pyplot as plt
import numpy as np

# Data
x = [10000, 50000, 1000000, 5000000, 10000000]
activitynet_mIoU = [10, 15, 20, 25, 30]
breakfast_MoF = [8, 12, 18, 22, 28]
activitynet_CIDEr = [6, 10, 15, 20, 25]
qvhighlights_mAP = [4, 8, 12, 16, 20]

# Plot
plt.figure(figsize=(12, 6))  # Adjusted aspect ratio to be wider
plt.fill_between(x, activitynet_mIoU, color="red", alpha=0.3, label="ActivityNet mIoU")  # Adjusted color
plt.fill_between(x, breakfast_MoF, color="orange", alpha=0.3, label="Breakfast MoF")  # Adjusted color
plt.fill_between(x, activitynet_CIDEr, color="green", alpha=0.3, label="ActivityNet CIDEr")  # Adjusted color
plt.fill_between(x, qvhighlights_mAP, color="blue", alpha=0.3, label="QVHighlights mAP")  # Adjusted color

plt.plot(x, activitynet_mIoU, color="red", marker="o", label="ActivityNet mIoU")  # Adjusted color
plt.plot(x, breakfast_MoF, color="orange", marker="o", label="Breakfast MoF")  # Adjusted color
plt.plot(x, activitynet_CIDEr, color="green", marker="o", label="ActivityNet CIDEr")  # Adjusted color
plt.plot(x, qvhighlights_mAP, color="blue", marker="o", label="QVHighlights mAP")  # Adjusted color

# Horizontal line at y=30
plt.axhline(y=30, color="black", linestyle="dotted", linewidth=1)

# Labels, legend, and grid
plt.xscale("log")
plt.xticks(x, ["10K", "50K", "1M", "5M", "10M"])
plt.yticks(np.arange(0, 35, 2))
plt.xlabel("Dataset Size")
plt.ylabel("Performance Metrics")
plt.legend(loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=4)  # Moved legend outside plot area
plt.grid(True, linestyle="--", alpha=0.5)

# Show plot
plt.tight_layout()
plt.show()
