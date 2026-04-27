import matplotlib.pyplot as plt
import numpy as np

# Data
data = {
    "Model-Basedness": [1.2, 1.1, 1.3, 1.4, 1.0, 1.2, 1.5, 1.6, 1.7],
    "Meta-Cognition": [1.1, 1.0, 1.2, 1.3, 1.1, 1.3, 1.4, 1.5, 1.6],
    "Exploration": [1.3, 1.2, 1.4, 1.5, 1.2, 1.4, 1.6, 1.7, 1.8],
    "Risk Taking": [1.4, 1.3, 1.5, 1.6, 1.3, 1.5, 1.7, 1.8, 1.9],
    "Bayesian Reasoning": [1.5, 1.4, 1.6, 1.7, 1.4, 1.6, 1.8, 1.9, 2.0],
    "Simple Bandits": [1.6, 1.5, 1.7, 1.8, 1.5, 1.7, 1.9, 2.0, 2.1]
}

models = [
    "llama-2-70-chat",
    "llama-2-70",
    "hf_falcon-40b",
    "text-bison@002",
    "claude-2",
    "claude-1",
    "text-davinci-002",
    "text-davinci-003",
    "gpt-4"
]

colors = ['blue', 'orange', 'green', 'red', 'purple', 'brown']

# Plot
fig, axes = plt.subplots(1, 6, figsize=(15, 5), sharey=True)
fig.subplots_adjust(wspace=0.4)

for i, (key, values) in enumerate(data.items()):
    axes[i].scatter(values, models, color=colors[i])
    axes[i].axvline(x=1, color='black', linestyle='--', linewidth=0.8)
    axes[i].set_xlim(0, 2)
    axes[i].set_title(key)
    axes[i].set_xlabel("Value")
    if i == 0:
        axes[i].set_yticks(range(len(models)))
        axes[i].set_yticklabels(models)
    else:
        axes[i].set_yticks([])

plt.tight_layout()
plt.show()
