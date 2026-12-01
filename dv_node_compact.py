
"""Experimental DV router with compact numeric path encoding."""

class DVNode:
    def __init__(self, node_id, sim):
        self.id = node_id
        self.sim = sim
        self.neighbors = {}
        self.table = {}
        self.paths = {}
        self.vectors = {}

    def _encode_path(self, path):
        try:
            return [int(node) for node in path]
        except (ValueError, TypeError):
            return list(path)

    def _decode_path(self, path):
        if not isinstance(path, list):
            return None

        # Numeric IDs are represented as integers in messages.
        return [str(node) if isinstance(node, int) else node
                for node in path]

    def on_start(self):
        self.neighbors = dict(self.sim.neighbors(self.id))

        self.table = {
            nbr: (nbr, cost)
            for nbr, cost in self.neighbors.items()
        }

        self.paths = {
            nbr: [self.id, nbr]
            for nbr in self.neighbors
        }

        self.sim.report_table(self.id, self.table)
        self._send_vector()

    def _send_vector(self):
        vector = {}

        for dest, (next_hop, cost) in self.table.items():
            path = self.paths.get(dest)

            if path is not None:
                vector[dest] = {
                    "cost": cost,
                    "path": self._encode_path(path)
                }

        for nbr in self.neighbors:
            self.sim.send(
                self.id,
                nbr,
                {"type": "DV", "vector": vector}
            )

    def on_message(self, from_id, msg):
        if msg.get("type") != "DV":
            return

        if from_id not in self.neighbors:
            return

        vector = msg.get("vector")

        if not isinstance(vector, dict):
            return

        decoded_vector = {}

        for dest, info in vector.items():
            if not isinstance(info, dict):
                continue

            decoded_info = dict(info)
            decoded_info["path"] = self._decode_path(
                info.get("path")
            )
            decoded_vector[dest] = decoded_info

        self.vectors[from_id] = decoded_vector
        self._recompute()

    def _recompute(self):
        new_table = {}
        new_paths = {}

        for nbr, cost in self.neighbors.items():
            new_table[nbr] = (nbr, cost)
            new_paths[nbr] = [self.id, nbr]

        for nbr, vector in self.vectors.items():
            if nbr not in self.neighbors:
                continue

            link_cost = self.neighbors[nbr]

            for dest, info in vector.items():
                if dest == self.id or dest == nbr:
                    continue

                neighbor_cost = info.get("cost")
                path = info.get("path")

                if not isinstance(neighbor_cost, (int, float)):
                    continue

                if neighbor_cost < 0 or neighbor_cost == float("inf"):
                    continue

                if not isinstance(path, list):
                    continue

                if self.id in path or nbr not in path:
                    continue

                candidate_path = [self.id] + path
                total_cost = link_cost + neighbor_cost

                current = new_table.get(dest)

                if (
                    current is None
                    or total_cost < current[1]
                    or (
                        total_cost == current[1]
                        and nbr < current[0]
                    )
                ):
                    new_table[dest] = (nbr, total_cost)
                    new_paths[dest] = candidate_path

        table_changed = new_table != self.table
        paths_changed = new_paths != self.paths

        if table_changed or paths_changed:
            self.table = new_table
            self.paths = new_paths
            self.sim.report_table(self.id, self.table)
            self._send_vector()

    def on_link_change(self, neighbor_id, cost):
        if cost is None:
            self.neighbors.pop(neighbor_id, None)
            self.vectors.pop(neighbor_id, None)
        else:
            self.neighbors[neighbor_id] = cost
            self.vectors.pop(neighbor_id, None)

        self._recompute()
        self._send_vector()
