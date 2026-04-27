import matplotlib.pyplot as plt

# Data for the pie chart
sizes = [30.5, 29.8, 13.2, 11.3, 10.6, 4.6]
labels = ["", "", "", "", "", ""]
colors = ["#3CB4AC", "#6EC1F5", "#E6E6FA", "#FDD835", "#7B61FF", "#B0B0B0"]
explode = [0.1, 0.1, 0.1, 0.1, 0.1, 0.1]  # To separate all slices

# Create the pie chart
plt.figure(figsize=(6, 6))
plt.pie(sizes, labels=labels, autopct='%1.1f%%', startangle=90, colors=colors, explode=explode, textprops={'fontsize': 12})

# Equal aspect ratio ensures the pie chart is drawn as a circle
plt.axis('equal')

# Display the chart
plt.show()
