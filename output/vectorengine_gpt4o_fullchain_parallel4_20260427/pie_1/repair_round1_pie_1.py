import matplotlib.pyplot as plt

# Data for the pie chart
sizes = [30.5, 29.8, 13.2, 11.3, 10.6, 4.6]
labels = ["", "", "", "", "", ""]
colors = ['#008080', '#0000FF', '#D3D3F3', '#FFD700', '#9467BD', '#C0C0C0']  # Updated colors to match reference chart
explode = [0.1, 0.1, 0.1, 0.1, 0.1, 0.1]  # Explode all slices

# Create the pie chart
plt.figure(figsize=(6, 6))  # Ensure equal canvas dimensions for 1.0 aspect ratio
plt.pie(sizes, labels=labels, colors=colors, explode=explode, autopct='%1.1f%%', startangle=90, textprops={'fontsize': 12})

# Equal aspect ratio ensures that pie is drawn as a circle
plt.axis('equal')
plt.show()
