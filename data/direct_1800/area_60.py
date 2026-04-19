
# ===================
# Part 1: Importing Libraries
# ===================
import matplotlib.pyplot as plt

# ===================
# Part 2: Data Preparation
# ===================
import numpy as np

np.random.seed(0)
# Data
device_density_levels = ["Low", "Medium", "High", "Very High"]
data_transfer_rate = np.array([1, 2, 3, 4])
battery_usage = np.array([4, 3.5, 3, 2.5])
response_time = np.array([2, 2.5, 3, 3.5])

# Calculate cumulative values for stacked area chart
cumulative_data_transfer_rate = data_transfer_rate
cumulative_battery_usage = cumulative_data_transfer_rate + battery_usage
cumulative_response_time = cumulative_battery_usage + response_time

# Positions for the bars on the x-axis
ind = np.arange(len(device_density_levels))

# Variables for plot configuration
data_transfer_rate_label = "Data Transfer Rate"
battery_usage_label = "Battery Usage"
response_time_label = "Response Time"
xlabel_text = "Device Density Level"
ylabel_text = "Performance Metrics"
title_text = "Cumulative Performance Metrics by Device Density Level (IoT)"

# ===================
# Part 3: Plot Configuration and Rendering
# ===================
xlim_values = (0, len(device_density_levels)-1)
ylim_values = (0, 12)
yticks_values = np.arange(0, 13, 1)
legend_location = "upper left"
legend_fontsize = 12
legend_frameon = True
legend_shadow = False
legend_facecolor = "#e8f4f8"
legend_ncol = 1
legend_bbox_to_anchor = (1.05, 1)
# Plot
fig, ax = plt.subplots(figsize=(10, 6))  # Adjusted for better aspect ratio

ax.fill_between(
    ind,
    0,
    cumulative_data_transfer_rate,
    label=data_transfer_rate_label,
    color="#1b9e77",
    alpha=0.7,
)
ax.fill_between(
    ind,
    cumulative_data_transfer_rate,
    cumulative_battery_usage,
    label=battery_usage_label,
    color="#d95f02",
    alpha=0.7,
)
ax.fill_between(
    ind,
    cumulative_battery_usage,
    cumulative_response_time,
    label=response_time_label,
    color="#7570b3",
    alpha=0.7,
)

# Enhancing the plot with additional visuals
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.spines["left"].set_visible(False)
ax.spines["bottom"].set_visible(False)

# Setting the x-axis and y-axis limits dynamically
ax.set_ylim(*ylim_values)  # Ensure all data fits well
ax.set_xlim(*xlim_values)

# Labels, Title and Grid
ax.set_xticks(ind)
ax.set_xticklabels(device_density_levels)
ax.set_xlabel(xlabel_text, fontsize=14)
ax.set_ylabel(ylabel_text, fontsize=14)
ax.set_title(title_text, fontsize=16, y=1.05)
ax.tick_params(axis="both", which="both", color="gray")

# Custom legend
ax.legend(
    loc=legend_location,
    fontsize=legend_fontsize,
    frameon=legend_frameon,
    shadow=legend_shadow,
    facecolor=legend_facecolor,
    ncol=legend_ncol,
    bbox_to_anchor=legend_bbox_to_anchor,
)

# Grid
ax.grid(True, linestyle="--", alpha=0.5, which="both")

# ===================
# Part 4: Saving Output
# ===================
# Adjusting layout to reduce white space
plt.tight_layout()
plt.savefig("area_60.pdf", bbox_inches="tight")
