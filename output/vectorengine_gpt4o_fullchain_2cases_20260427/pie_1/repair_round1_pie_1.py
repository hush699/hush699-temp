import matplotlib.pyplot as plt

# Data for the pie chart
sizes = [30.5, 29.8, 13.2, 11.3, 10.6, 4.6]
labels = ["", "", "", "", "", ""]
colors = ['#008080', '#0000FF', '#D8BFD8', '#FFD700', '#800080', '#808080']  # Adjusted colors: teal, blue, light purple, yellow, purple, gray
explode = [0.1, 0.1, 0.1, 0.1, 0.1, 0.1]  # Explode all slices

# Create the pie chart
plt.figure(figsize=(6, 6))  # Ensure square aspect ratio
plt.pie(sizes, labels=labels, colors=colors, explode=explode, autopct='%1.1f%%', startangle=90, textprops={'fontsize': 12})

# Equal aspect ratio ensures that pie is drawn as a circle
plt.axis('equal')

# Display the chart
plt.show()
