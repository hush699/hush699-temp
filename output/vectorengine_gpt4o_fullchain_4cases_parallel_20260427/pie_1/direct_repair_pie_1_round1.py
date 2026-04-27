import matplotlib.pyplot as plt

# Data for the pie chart
sizes = [30.5, 29.8, 13.2, 11.3, 10.6, 4.6]
labels = ["", "", "", "", "", ""]
colors = ['#29B2AA', '#6EC1FF', '#E6E6FF', '#FFD700', '#7D5EFF', '#C0C0C0']  # Updated colors to match reference chart
explode = [0.1, 0.1, 0.1, 0.1, 0.1, 0.1]  # Explode all slices

# Create the pie chart
plt.figure(figsize=(6, 6))  # Ensure a 1:1 aspect ratio by using equal width and height
plt.pie(sizes, labels=labels, colors=colors, explode=explode, autopct='%1.1f%%', startangle=90, textprops={'fontsize': 12})

# Equal aspect ratio ensures that pie is drawn as a circle
plt.axis('equal')

# Display the chart
plt.show()
