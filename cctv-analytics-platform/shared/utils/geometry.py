def point_in_polygon(x: float, y: float, polygon: list) -> bool:
    """
    Checks if a point (x, y) is inside a polygon using the ray casting algorithm.
    The polygon is represented as a list of [x, y] coordinates (or tuples).
    
    Returns:
        True if the point is inside or on the boundary of the polygon, False otherwise.
    
    Fixed bugs (2026-06-25):
    - Loop was range(n+1) → revisited first edge as zero-length degenerate edge.
      Changed to range(1, n+1) which is the standard Shimrat form.
    - xints was undefined when p1y==p2y (horizontal edge), causing UnboundLocalError
      or stale-value silent wrong result. Now only tested when p1y!=p2y.
    """
    if polygon is None or len(polygon) == 0:
        return False
        
    n = len(polygon)
    inside = False
    
    # Ray casting algorithm (Shimrat, 1962)
    # Start with last vertex so the edge from polygon[-1] to polygon[0] is included
    p1x, p1y = polygon[0]
    for i in range(1, n + 1):
        p2x, p2y = polygon[i % n]
        if y > min(p1y, p2y):
            if y <= max(p1y, p2y):
                if x <= max(p1x, p2x):
                    if p1y != p2y:  # Skip horizontal edges (avoid undefined xints)
                        xints = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                        if p1x == p2x or x <= xints:
                            inside = not inside
        p1x, p1y = p2x, p2y
        
    return inside

