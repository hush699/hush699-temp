import matplotlib.pyplot as plt
import numpy as np

# Data
x = [10000, 50000, 1000000, 5000000, 10000000]
activitynet_mIoU = [10, 15, 20, 25, 30]
breakfast_MoF = [8, 12, 18, 22, 28]
activitynet_CIDEr = [6, 10, 15, 20, 25]
qvhighlights_mAP = [4, 8, 12, 16, 20]

# Plot
plt.figure(figsize=(10, 8))
plt.fill_between(x, activitynet_mIoU, color="salmon", alpha=0.3, label="ActivityNet mIoU")
plt.fill_between(x, breakfast_MoF, color="peachpuff", alpha=0.3, label="Breakfast MoF")
plt.fill_between(x, activitynet_CIDEr, color="lightseagreen", alpha=0.3, label="ActivityNet CIDEr")
plt.fill_between(x, qvhighlights_mAP, color="lightsteelblue", alpha=0.3, label="QVHighlights mAP")

plt.plot(x, activitynet_mIoU, color="salmon", marker="o", label="ActivityNet mIoU")
plt.plot(x, breakfast_MoF, color="peachpuff", marker="o", label="Breakfast MoF")
plt.plot(x, activitynet_CIDEr, color="lightseagreen", marker="o", label="ActivityNet CIDEr")
plt.plot(x, qvhighlights_mAP, color="lightsteelblue", marker="o", label="QVHighlights mAP")

# Horizontal line at y=30
plt.axhline(y=30, color="black", linestyle="dotted", linewidth=1)

# Labels, legend, and grid
plt.xscale("log")
plt.xticks(x, ["10K", "50K", "1M", "5M", "10M"])
plt.yticks(np.arange(0, 35, 2))
plt.xlabel("Dataset Size")
plt.ylabel("Performance Metrics")
plt.legend(loc="lower center", bbox_to_anchor=(0.5, -0.1), ncol=4)
plt.grid(True, linestyle="--", alpha=0.5)

# Show plot
plt.tight_layout()
plt.show()
