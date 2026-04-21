import matplotlib.pyplot as plt
import numpy as np

# Data
time = np.arange(0, 25, 1)
pressure = [1015, 1018, 1020, 1023, 1028, 1030, 1032, 1031, 1029, 1026, 1023, 1018, 1015, 1012, 1008, 1005, 1002, 1000, 998, 995, 993, 995, 998, 1002, 1005]
wind_speed = [8, 7.5, 7, 6.5, 6, 5.5, 5, 4.5, 4, 3.5, 3, 2.5, 2, 2.5, 3, 3.5, 4, 4.5, 5, 5.5, 6, 6.5, 7, 7.5, 8]

# Create figure and subplots
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 10), sharex=True)

# Top subplot: Pressure
ax1.fill_between(time, pressure, color='pink', alpha=0.5)
ax1.plot(time, pressure, color='red', marker='o', label='Pressure')
ax1.set_ylabel('Pressure (hPa)')
ax1.set_ylim(980, 1040)
ax1.legend(loc='upper left')
ax1.grid(True)

# Bottom subplot: Wind Speed
ax2.fill_between(time, wind_speed, color='lightgreen', alpha=0.5)
ax2.plot(time, wind_speed, color='green', marker='s', label='Wind Speed')
ax2.set_xlabel('Time (hours)')
ax2.set_ylabel('Wind Speed (km/h)')
ax2.set_ylim(0, 12)
ax2.legend(loc='upper left')
ax2.grid(True)

# Adjust layout and show plot
plt.tight_layout()
plt.show()
