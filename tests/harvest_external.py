"""Test only the board format transition. No build, publishing or credentials."""
import ast, gzip, json, re, urllib.request, sys
from pathlib import Path
tree = ast.parse((Path(__file__).resolve().parents[1]/'build.py').read_text(encoding='utf8'))
exec(compile(ast.Module([f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name in ('get','extract')], []),'build.py','exec'))
assert extract('window.__ATW_DATA = d;', '__ATW_DATA') is None
assert extract('window.__ATW_DATA={"a":1};', '__ATW_DATA') == {'a':1}
for var, val in [('__ATW_DATA','{bad'),('__WD_RESEARCH','d;')]:
    try:
        extract('window.'+var+'='+val, var)
    except json.JSONDecodeError:
        continue
    raise AssertionError('malformed data was ignored')
if '--live' in sys.argv:
    base='https://trustmyrecord.com/around-the-web/'
    data=extract(get(base),'__ATW_DATA')
    if data is None:
        data=json.loads(get(base+'atw-board.json'))
    assert len(data['handicappers'])>=100
    print('live source rows',len(data['handicappers']))
print('board format checks passed')
