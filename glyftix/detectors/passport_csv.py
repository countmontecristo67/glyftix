"""Read cell spans without losing source offsets in single-line records."""


def cells(line, delimiter):
    # Keep offsets even when other cells contain quoted commas or escaped quotes.
    start = 0
    while True:
        if line.startswith('"', start):
            end = start + 1
            while True:
                end = line.find('"', end)
                if end < 0:
                    return
                if not line.startswith('""', end):
                    break
                end += 2
            yield start + 1, end
            start = end + 1
        else:
            end = line.find(delimiter, start)
            if end < 0:
                yield start, len(line)
                return
            yield start, end
            start = end
        if not line.startswith(delimiter, start):
            return
        start += 1
