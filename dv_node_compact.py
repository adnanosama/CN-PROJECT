"""Distance-vector router with compact, topology-wide integer ID encoding.

The compact format uses one deterministic mapping shared by every router in
this simulator instance. It therefore works with IDs such as R001 as well as
numeric IDs. Route calculations and the public routing-table format continue
to use the original string IDs.
"""
import math


class DVNode:
    def __init__(self, node_id, sim):
        self.id = node_id
        self.sim = sim
        self.neighbors = {}
        self.table = {}
        self.paths = {}
        self.vectors = {}
        self.id_to_code = {}
        self.code_to_id = {}

    def _build_id_map(self):
        # Called from on_start, when sim.nodes has been fully constructed.
        node_ids = sorted(self.sim.nodes)
        self.id_to_code = {node_id: code for code, node_id in enumerate(node_ids)}
        self.code_to_id = {code: node_id for node_id, code in self.id_to_code.items()}

    def _encode_id(self, node_id):
        try:
            return self.id_to_code[node_id]
        except KeyError as exc:
            raise ValueError(f"unknown router ID in compact DV message: {node_id!r}") from exc

    def _decode_id(self, code):
        # bool is an int subclass, but is not a valid encoded router ID.
        if type(code) is not int:
            return code if code in self.id_to_code else None
        return self.code_to_id.get(code)

    def _encode_path(self, path):
        try:
            return [self._encode_id(node_id) for node_id in path]
        except (TypeError, ValueError):
            return None

    def _decode_path(self, path):
        if not isinstance(path, list):
            return None
        decoded = [self._decode_id(code) for code in path]
        if any(node_id is None for node_id in decoded):
            return None
        return decoded

    def on_start(self):
        self._build_id_map()
        self.neighbors = dict(self.sim.neighbors(self.id))
        self.table = {nbr: (nbr, cost) for nbr, cost in self.neighbors.items()}
        self.paths = {nbr: [self.id, nbr] for nbr in self.neighbors}
        self.sim.report_table(self.id, self.table)
        self._send_vector()

    def _send_vector(self):
        vector = {}
        for dest, (_next_hop, cost) in self.table.items():
            path = self.paths.get(dest)
            if path is None:
                continue
            encoded_path = self._encode_path(path)
            if encoded_path is None:
                continue
            vector[self._encode_id(dest)] = {
                "cost": cost,
                "path": encoded_path,
            }

        for nbr in self.neighbors:
            self.sim.send(self.id, nbr, {"type": "DV", "vector": vector})

    def on_message(self, from_id, msg):
        if msg.get("type") != "DV" or from_id not in self.neighbors:
            return
        vector = msg.get("vector")
        if not isinstance(vector, dict):
            return

        decoded_vector = {}
        for encoded_dest, info in vector.items():
            dest = self._decode_id(encoded_dest)
            if dest is None or not isinstance(info, dict):
                continue
            path = self._decode_path(info.get("path"))
            cost = info.get("cost")
            if path is None or not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
                continue
            decoded_vector[dest] = {"cost": cost, "path": path}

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
                if not isinstance(neighbor_cost, (int, float)) or not math.isfinite(neighbor_cost) or neighbor_cost < 0:
                    continue
                if not isinstance(path, list) or self.id in path or nbr not in path:
                    continue

                candidate_path = [self.id] + path
                total_cost = link_cost + neighbor_cost
                current = new_table.get(dest)
                if (
                    current is None
                    or total_cost < current[1]
                    or (total_cost == current[1] and nbr < current[0])
                ):
                    new_table[dest] = (nbr, total_cost)
                    new_paths[dest] = candidate_path

        # Path changes still trigger advertisements for loop safety. The
        # simulator's report_table hook independently suppresses duplicate
        # routing-table snapshots in its metrics.
        if new_table != self.table or new_paths != self.paths:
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
