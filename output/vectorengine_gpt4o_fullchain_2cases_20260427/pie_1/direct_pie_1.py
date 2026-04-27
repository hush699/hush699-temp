import matplotlib.pyplot as plt

# Data for the pie chart
sizes = [30.5, 29.8, 13.2, 11.3, 10.6, 4.6]
labels = ["", "", "", "", "", ""]
colors = ['#3cb4a6', '#6ec1f2', '#e6e6fa', '#f7d348', '#7d6cfb', '#c0c0c0']
explode = [0.1, 0.1, 0.1, 0.1, 0.1, 0.1]  # Explode all slices

# Create the pie chart
plt.figure(figsize=(6, 6))
plt.pie(sizes, labels=labels, colors=colors, explode=explode, autopct='%1.1f%%', startangle=90, textprops={'fontsize': 12})

# Equal aspect ratio ensures that pie is drawn as a circle
plt.axis('equal')

# Display the chart
plt.show()
