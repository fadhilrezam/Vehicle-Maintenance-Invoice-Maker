import random
from typing import Any, Dict, List, Optional, Tuple


def compute_termin_allocations(
    groups: List[Dict[str, Any]],
    items: List[Dict[str, Any]],
    vehicles: List[Dict[str, Any]],
    existing_allocations: List[Dict[str, Any]],
    target_termins: List[int],
    seed: Optional[int] = None,
) -> Dict[int, List[Dict[str, int]]]:
    """
    Computes fair, Rupiah-balanced integer allocations for each termin in `target_termins`.
    Respects allocations from all termins NOT in `target_termins` (e.g. locked earlier termins)
    and processes `target_termins` sequentially so Termin 2 knows what Termin 1 allocated.

    Returns: { termin_no: [ {"rab_item_id": ..., "vehicle_id": ..., "qty": ...}, ... ] }
    """
    rng = random.Random(seed) if seed is not None else None

    vehicles_by_norm: Dict[str, List[Dict[str, Any]]] = {}
    for v in vehicles:
        vehicles_by_norm.setdefault(v["norm_type"], []).append(v)

    items_by_group: Dict[int, List[Dict[str, Any]]] = {}
    item_price_map: Dict[int, float] = {}
    for it in items:
        items_by_group.setdefault(it["group_id"], []).append(it)
        item_price_map[it["id"]] = float(it["unit_price"])

    target_set = set(target_termins)

    # Track historical usage from fixed/locked termins outside target_set
    # prior_item_qty[(item_id, vehicle_id)] -> cumulative qty
    prior_item_qty: Dict[Tuple[int, int], int] = {}
    prior_vehicle_rupiah: Dict[int, float] = {}

    for al in existing_allocations:
        t_no = int(al["termin_no"])
        if t_no in target_set:
            continue
        q = int(al["qty"])
        if q <= 0:
            continue
        iid = int(al["rab_item_id"])
        vid = int(al["vehicle_id"])
        prior_item_qty[(iid, vid)] = prior_item_qty.get((iid, vid), 0) + q
        prior_vehicle_rupiah[vid] = prior_vehicle_rupiah.get(vid, 0.0) + q * item_price_map.get(iid, 0.0)

    result_by_termin: Dict[int, List[Dict[str, int]]] = {}

    for t_no in sorted(target_termins):
        tk = str(t_no)
        termin_records: List[Dict[str, int]] = []

        for g in groups:
            m_norms = [x.strip() for x in (g.get("mapped_vehicle_types") or []) if x and x.strip()]
            if not m_norms and (g.get("mapped_vehicle_type") or "").strip():
                m_norms = [g["mapped_vehicle_type"].strip()]
            g_vehicles = []
            for nv in m_norms:
                g_vehicles.extend(vehicles_by_norm.get(nv, []))
            g_vehicles.sort(key=lambda v: (v.get("sort_order", 0), v["id"]))
            if not g_vehicles:
                continue

            m_count = len(g_vehicles)
            g_items = list(items_by_group.get(g["id"], []))
            if not g_items:
                continue

            # Optional deterministic tie-break order per vehicle
            tie_order = {v["id"]: idx for idx, v in enumerate(g_vehicles)}
            if rng is not None:
                shuffled_ids = [v["id"] for v in g_vehicles]
                rng.shuffle(shuffled_ids)
                tie_order = {vid: idx for idx, vid in enumerate(shuffled_ids)}

            curr_rupiah: Dict[int, float] = {v["id"]: 0.0 for v in g_vehicles}
            curr_item_lines: Dict[int, int] = {v["id"]: 0 for v in g_vehicles}
            alloc_matrix: Dict[Tuple[int, int], int] = {}

            remainder_tasks: List[Tuple[float, int, Dict[str, Any], int]] = []

            # Pass 1: Allocate exact multiples (base_q = qty // m_count) to every vehicle
            for idx_it, it in enumerate(g_items):
                raw_q = float(it["termin_qtys"].get(tk, 0.0))
                q_int = max(0, int(round(raw_q)))
                if q_int == 0:
                    continue

                base_q = q_int // m_count
                rem_q = q_int % m_count
                price = float(it["unit_price"])

                if base_q > 0:
                    for v in g_vehicles:
                        vid = v["id"]
                        alloc_matrix[(it["id"], vid)] = base_q
                        curr_rupiah[vid] += base_q * price
                        curr_item_lines[vid] += 1

                if rem_q > 0:
                    remainder_tasks.append((price, idx_it, it, rem_q))

            # Pass 2: Distribute remainders from highest unit_price to lowest for optimal Rupiah balance
            remainder_tasks.sort(key=lambda x: (-x[0], x[1]))

            for price, _, it, rem_q in remainder_tasks:
                iid = it["id"]
                # Sort eligible vehicles:
                # 1. Lowest historical count of THIS item in prior termins (ensures different plates across termins)
                # 2. Lowest Rupiah in current termin (balances invoice totals)
                # 3. Lowest distinct item count in current termin
                # 4. Lowest historical Rupiah across prior termins
                # 5. Deterministic tie-breaker
                ranked_vehicles = sorted(
                    g_vehicles,
                    key=lambda v: (
                        prior_item_qty.get((iid, v["id"]), 0),
                        round(curr_rupiah[v["id"]], 2),
                        curr_item_lines[v["id"]],
                        round(prior_vehicle_rupiah.get(v["id"], 0.0), 2),
                        tie_order[v["id"]],
                    ),
                )

                chosen = ranked_vehicles[:rem_q]
                for v in chosen:
                    vid = v["id"]
                    prev_q = alloc_matrix.get((iid, vid), 0)
                    alloc_matrix[(iid, vid)] = prev_q + 1
                    curr_rupiah[vid] += price
                    if prev_q == 0:
                        curr_item_lines[vid] += 1

            # Commit group's termin allocations and roll into prior history for subsequent termins
            for it in g_items:
                iid = it["id"]
                price = float(it["unit_price"])
                for v in g_vehicles:
                    vid = v["id"]
                    q = alloc_matrix.get((iid, vid), 0)
                    if q > 0:
                        termin_records.append(
                            {
                                "rab_item_id": iid,
                                "vehicle_id": vid,
                                "qty": q,
                            }
                        )
                        prior_item_qty[(iid, vid)] = prior_item_qty.get((iid, vid), 0) + q
                        prior_vehicle_rupiah[vid] = prior_vehicle_rupiah.get(vid, 0.0) + q * price

        result_by_termin[t_no] = termin_records

    return result_by_termin
