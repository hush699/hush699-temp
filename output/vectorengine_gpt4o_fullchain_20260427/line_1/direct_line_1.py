import matplotlib.pyplot as plt

# Data
snr = [5, 10, 15, 20]
jpeg_ldpc = [10, 30, 50, 70]
deepjscc_no_ofdm = [0, 10, 30, 50]
deepjscc_with_ofdm = [20, 40, 60, 80]
ours = [40, 60, 80, 100]

# Plot
plt.figure(figsize=(8, 6))
plt.plot(snr, jpeg_ldpc, marker='o', color='blue', label='JPEG+LDPC')
plt.plot(snr, deepjscc_no_ofdm, marker='^', color='orange', label='DEEPJSCC w/o ofdm')
plt.plot(snr, deepjscc_with_ofdm, marker='x', color='green', label='DEEPJSCC w/ ofdm')
plt.plot(snr, ours, marker='x', color='red', label='OURS')

# Labels and Title
plt.xlabel('SNR', fontsize=12)
plt.ylabel('Classification Accuracy (%)', fontsize=12)
plt.title('Classification Accuracy vs SNR', fontsize=14)

# Grid and Legend
plt.grid(True, linestyle='--', alpha=0.7)
plt.legend(fontsize=10)

# Show plot
plt.tight_layout()
plt.show()
