import matplotlib.pyplot as plt
import networkx as nx

# Create a directed graph
G = nx.DiGraph()

# Add nodes with positions
positions = {
    0: (0, 1),
    1: (1, 2),
    2: (2, 1),
    3: (2, 0),
    4: (1, -1),
    5: (0, 0),
}
colors = ['purple', 'yellow', 'orange', 'teal', 'blue', 'pink']

# Add edges with labels
edges = [
    (0, 1, '0'),
    (1, 2, '1'),
    (2, 3, '0'),
    (3, 4, '0'),
    (4, 5, '0'),
    (5, 0, '1'),
]

G.add_weighted_edges_from([(u, v, float(w)) for u, v, w in edges])

# Draw the graph
plt.figure(figsize=(8, 8))
nx.draw(
    G,
    pos=positions,
    with_labels=False,
    node_color=colors,
    node_size=800,
    edge_color='black',
    arrowsize=20,
)

# Draw edge labels
edge_labels = {(u, v): w for u, v, w in edges}
nx.draw_networkx_edge_labels(G, pos=positions, edge_labels=edge_labels, font_size=10)

plt.axis('off')
plt.show()
