import sys, time
from playwright.sync_api import sync_playwright
url = sys.argv[1]; out = sys.argv[2]; scenes = [int(x) for x in sys.argv[3].split(',')]
w, h = (int(v) for v in (sys.argv[4] if len(sys.argv) > 4 else '1400x820').split('x'))
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
    pg = b.new_page(viewport={'width': w, 'height': h})
    logs = []
    pg.on('console', lambda m: logs.append(m.type + ': ' + m.text))
    pg.on('pageerror', lambda e: logs.append('PAGEERROR ' + str(e)))
    pg.goto(url)
    pg.wait_for_function('!document.getElementById("prog")', timeout=120000)
    for s in scenes:
        # jump straight to a scene without flying, then pause
        pg.evaluate(f'document.dispatchEvent(new KeyboardEvent("keydown",{{key:" "}}))') if False else None
        pg.evaluate(f'window.__go && window.__go({s})')
        time.sleep(14)
        pg.screenshot(path=f'{out}_{s}.png')
    print('\n'.join(logs[:30]))
    b.close()
