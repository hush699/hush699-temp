import matplotlib.pyplot as plt

# Data
snr = [5, 10, 15, 20]
jpeg_ldpc = [10, 30, 50, 70]
deepjscc_no_ofdm = [0, 20, 40, 60]
deepjscc_with_ofdm = [20, 40, 60, 80]
ours = [30, 50, 70, 90]

# Plot
plt.figure(figsize=(7.42, 9.86))  # Adjusted aspect ratio to match reference chart (710/942 = 0.754)
plt.plot(snr, jpeg_ldpc, 'o-', label='JPEG+LDPC', color='blue')
plt.plot(snr, deepjscc_no_ofdm, '^-', label='DEEPJSCC w/o ofdm', color='orange')
plt.plot(snr, deepjscc_with_ofdm, 'x-', label='DEEPJSCC w/ ofdm', color='green')
plt.plot(snr, ours, 'x-', label='OURS', color='red')

# Labels and Title
plt.xlabel('SNR', fontsize=12)
plt.ylabel('Classification Accuracy (%)', fontsize=12)
plt.title('Classification Accuracy vs SNR', fontsize=14)

# Adjust x-axis range
plt.xlim(5, 20)

# Grid and Legend
plt.grid(True)
plt.legend(fontsize=10)

# Show Plot
plt.tight_layout()
plt.show()
