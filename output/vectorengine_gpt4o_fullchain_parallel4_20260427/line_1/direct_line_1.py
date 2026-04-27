import matplotlib.pyplot as plt

# Data for the plot
snr = [5, 10, 15, 20]
jpeg_ldpc = [10, 30, 50, 70]
deepjscc_wo_ofdm = [5, 15, 30, 50]
deepjscc_w_ofdm = [20, 40, 60, 80]
ours = [30, 50, 70, 90]

# Create the plot
plt.figure(figsize=(10, 6))

# Plot each line
plt.plot(snr, jpeg_ldpc, marker='o', linestyle='-', color='blue', label='JPEG+LDPC')
plt.plot(snr, deepjscc_wo_ofdm, marker='^', linestyle='-', color='orange', label='DEEPJSCC w/o ofdm')
plt.plot(snr, deepjscc_w_ofdm, marker='x', linestyle='-', color='green', label='DEEPJSCC w/ ofdm')
plt.plot(snr, ours, marker='x', linestyle='-', color='red', label='OURS')

# Add labels, title, and legend
plt.xlabel('SNR', fontsize=12)
plt.ylabel('Classification Accuracy (%)', fontsize=12)
plt.legend(fontsize=10)
plt.grid(True)

# Show the plot
plt.tight_layout()
plt.show()
