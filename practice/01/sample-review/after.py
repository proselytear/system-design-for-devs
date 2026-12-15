def available(existing, candidate):
    return max(existing[0], candidate[0]) >= min(existing[1], candidate[1])
