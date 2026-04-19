
# ===================
# Part 1: Importing Libraries
# ===================
import matplotlib.pyplot as plt

# ===================
# Part 2: Data Preparation
# ===================
import numpy as np

np.random.seed(0)

# Time Periods
time_periods = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug"]

# Stock Prices Data (random example data)
stock_a_prices = np.array([120, 125, 123, 130, 140, 135, 138, 145])
stock_b_prices = np.array([95, 100, 110, 115, 118, 121, 117, 125])
stock_c_prices = np.array([80, 85, 83, 82, 88, 90, 92, 95])

# Calculate cumulative values for stacked area chart
cumulative_stock_a = stock_a_prices
cumulative_stock_b = cumulative_stock_a + stock_b_prices
cumulative_stock_c = cumulative_stock_b + stock_c_prices

# Positions for the bars on the x-axis
ind = np.arange(len(time_periods))

# Variables for plot configuration
stock_a_label = "Stock A Prices"
stock_b_label = "Stock B Prices"
stock_c_label = "Stock C Prices"
xlabel_text = "Months"
ylabel_text = "Stock Prices ($)"
title_text = "Cumulative Stock Prices Over Time"

# ===================
# Part 3: Plot Configuration and Rendering
# ===================
xlim_values = (0, 7)
ylim_values = (0, 400)
yticks_values = np.arange(0, 401, 50)
legend_location = "upper left"
legend_fontsize = 12
legend_frameon = False
legend_shadow = True
legend_facecolor = "#ffffff"
legend_ncol = 1
legend_bbox_to_anchor = (1.05, 1)

# Plot
fig, ax = plt.subplots(figsize=(10, 6))  # Adjusted for better aspect ratio

ax.fill_between(
    time_periods,
    0,
    cumulative_stock_a,
    label=stock_a_label,
    color="#66c2a5",
    alpha=0.7,
)
ax.fill_between(
    time_periods,
    cumulative_stock_a,
    cumulative_stock_b,
    label=stock_b_label,
    color="#fc8d62",
    alpha=0.7,
)
ax.fill_between(
    time_periods,
    cumulative_stock_b,
    cumulative_stock_c,
    label=stock_c_label,
    color="#8da0cb",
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

# Labels, Title, and Grid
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
plt.savefig("area_62.pdf", bbox_inches="tight")
