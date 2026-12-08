"""Every average price in the built profiles must be a possible American price: nothing exists between -100 and +100."""
import glob, json, sys

bad, total = [], 0


def walk(x, path):
    global total
    if isinstance(x, dict):
        for k, y in x.items():
            if k.startswith('avg_odds') and isinstance(y, (int, float)):
                total += 1
                if abs(y) < 100:
                    bad.append((path, k, y))
            else:
                walk(y, path + '/' + str(k))
    elif isinstance(x, list):
        for i, y in enumerate(x):
            walk(y, f'{path}/{i}')


files = glob.glob(sys.argv[1] + '/p/*.json')
for f in files:
    with open(f, encoding='utf-8') as h:
        walk(json.load(h), f[-15:-5])
print(f'{len(files)} profiles, {total} average prices, {len(bad)} impossible', bad[:5])
sys.exit(1 if bad or not total else 0)
