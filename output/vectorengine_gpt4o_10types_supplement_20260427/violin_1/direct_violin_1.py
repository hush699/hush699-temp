import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np

# Data for the plot
np.random.seed(42)
data_llama2 = [
    np.random.normal(loc=2, scale=0.5, size=100),
    np.random.normal(loc=3, scale=0.5, size=100),
    np.random.normal(loc=4, scale=0.5, size=100),
    np.random.normal(loc=5, scale=0.5, size=100),
    np.random.normal(loc=6, scale=0.5, size=100),
]
data_llama2_in_chat = [
    np.random.normal(loc=2.2, scale=0.5, size=100),
    np.random.normal(loc=3.2, scale=0.5, size=100),
    np.random.normal(loc=4.2, scale=0.5, size=100),
    np.random.normal(loc=5.2, scale=0.5, size=100),
    np.random.normal(loc=6.2, scale=0.5, size=100),
]

# Create the figure and axis
fig, ax = plt.subplots(figsize=(8, 6))

# Plot the violin plots
positions = np.arange(1, 6)
sns.violinplot(data=data_llama2, positions=positions - 0.2, width=0.4, color="blue", inner="box", linewidth=1, ax=ax)
sns.violinplot(data=data_llama2_in_chat, positions=positions + 0.2, width=0.4, color="sandybrown", inner="box", linewidth=1, ax=ax)

# Customize the plot
ax.set_xticks(positions)
ax.set_xticklabels(["1", "2", "3", "4", "5"])
ax.set_xlabel("Number of examples", fontsize=12)
ax.set_ylabel("logP_CL - logP_noCL", fontsize=12)
ax.set_ylim(0, 7.5)
ax.grid(axis="y", linestyle="--", alpha=0.7)

# Add legend
ax.legend(["Llama2", "Llama2 (In-Chat)"], loc="upper center", bbox_to_anchor=(0.5, 1.05), ncol=2, frameon=True)

# Show the plot
plt.tight_layout()
plt.show()
