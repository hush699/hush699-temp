import matplotlib.pyplot as plt

# Data
snr = [5, 10, 15, 20]
jpeg_ldpc = [20, 40, 60, 80]
deepjscc_wo_ofdm = [10, 20, 30, 40]
deepjscc_w_ofdm = [30, 50, 70, 90]
ours = [40, 60, 80, 100]

# Plot
plt.figure(figsize=(10, 6))
plt.plot(snr, jpeg_ldpc, marker='o', linestyle='-', color='blue', label='JPEG+LDPC')
plt.plot(snr, deepjscc_wo_ofdm, marker='^', linestyle='-', color='orange', label='DEEPJSCC w/o ofdm')
plt.plot(snr, deepjscc_w_ofdm, marker='x', linestyle='-', color='green', label='DEEPJSCC w/ ofdm')
plt.plot(snr, ours, marker='x', linestyle='-', color='red', label='OURS')

# Labels and Title
plt.xlabel('SNR', fontsize=12)
plt.ylabel('Classification Accuracy (%)', fontsize=12)
plt.title('Classification Accuracy vs SNR', fontsize=14)

# Grid, Legend, and Layout
plt.grid(True)
plt.legend(fontsize=10)
plt.tight_layout()

# Show Plot
plt.show()
